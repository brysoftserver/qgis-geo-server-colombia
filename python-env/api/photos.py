# ============================================================
# Geo API — Fotos
# ============================================================
# Endpoints para procesar fotos, leer metadatos EXIF,
# georreferenciar imágenes, y asociar datos climáticos.
# ============================================================

import os
import io
import json
from typing import Optional
from datetime import datetime
from fastapi import APIRouter, UploadFile, File, Form, HTTPException
from pydantic import BaseModel
import sqlalchemy
from sqlalchemy import text

router = APIRouter()

# Directorio para almacenar fotos subidas
UPLOAD_DIR = "/data/photos"
os.makedirs(UPLOAD_DIR, exist_ok=True)

# Extensiones de imagen permitidas
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tiff", ".tif", ".webp", ".heic"}


def get_db_connection():
    pg_host = os.getenv("POSTGRES_HOST", "postgis")
    pg_port = os.getenv("POSTGRES_PORT", "5432")
    pg_db = os.getenv("POSTGRES_DB", "qgis_geo")
    pg_user = os.getenv("POSTGRES_USER", "qgis_user")
    pg_pass = os.getenv("POSTGRES_PASSWORD", "")
    db_url = f"postgresql://{pg_user}:{pg_pass}@{pg_host}:{pg_port}/{pg_db}"
    return sqlalchemy.create_engine(db_url)


@router.post("/subir")
async def subir_foto(
    archivo: UploadFile = File(..., description="Archivo de imagen"),
    latitud: Optional[float] = Form(None, description="Latitud (si no está en EXIF)"),
    longitud: Optional[float] = Form(None, description="Longitud (si no está en EXIF)"),
    altitud: Optional[float] = Form(None, description="Altitud en metros"),
    nombre: Optional[str] = Form(None, description="Nombre del punto"),
    descripcion: Optional[str] = Form(None, description="Descripción"),
):
    """
    Subir una foto y georreferenciarla.
    
    La función intenta leer los metadatos GPS del EXIF de la imagen.
    Si no encuentra coordenadas, usa las proporcionadas manualmente.
    """
    # Validar extensión
    ext = os.path.splitext(archivo.filename)[1].lower() if archivo.filename else ".jpg"
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Formato no soportado: {ext}. Permitidos: {ALLOWED_EXTENSIONS}",
        )

    # Leer contenido del archivo
    content = await archivo.read()

    # Intentar extraer EXIF
    exif_data = _leer_exif(content)
    coordenadas_exif = _extraer_gps_desde_exif(exif_data)

    # Usar coordenadas de EXIF o las proporcionadas
    lat = coordenadas_exif.get("latitud") if coordenadas_exif else None
    lon = coordenadas_exif.get("longitud") if coordenadas_exif else None
    alt = coordenadas_exif.get("altitud") if coordenadas_exif else None

    lat = lat or latitud
    lon = lon or longitud
    alt = alt or altitud

    if not lat or not lon:
        raise HTTPException(
            status_code=400,
            detail="No se encontraron coordenadas GPS en el EXIF. Proporciona latitud y longitud manualmente.",
        )

    # Guardar archivo
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    safe_filename = f"{timestamp}_{lat:.4f}_{lon:.4f}{ext}"
    filepath = os.path.join(UPLOAD_DIR, safe_filename)

    with open(filepath, "wb") as f:
        f.write(content)

    # Guardar en base de datos
    try:
        engine = get_db_connection()
        with engine.connect() as conn:
            query = text("""
                INSERT INTO geo.puntos (
                    nombre, descripcion, ubicacion, altitud,
                    foto_path, foto_metadata, timestamp_captura
                ) VALUES (
                    :nombre, :descripcion,
                    ST_SetSRID(ST_MakePoint(:lon, :lat), 4326),
                    :altitud, :foto_path, :foto_metadata, :timestamp
                )
                RETURNING id
            """)
            result = conn.execute(query, {
                "nombre": nombre or safe_filename,
                "descripcion": descripcion,
                "lat": lat, "lon": lon,
                "altitud": alt,
                "foto_path": filepath,
                "foto_metadata": json.dumps({
                    "filename": archivo.filename,
                    "exif": exif_data,
                    "gps": coordenadas_exif,
                }),
                "timestamp": datetime.utcnow(),
            })
            conn.commit()
            punto_id = str(result.fetchone().id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al guardar en BD: {str(e)}")

    return {
        "estado": "guardado",
        "id": punto_id,
        "archivo": safe_filename,
        "latitud": round(float(lat), 6),
        "longitud": round(float(lon), 6),
        "altitud": float(alt) if alt else None,
        "exif_gps_encontrado": coordenadas_exif is not None,
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "mensaje": f"Foto georreferenciada guardada con ID {punto_id}",
    }


@router.get("/{punto_id}")
async def obtener_foto_info(punto_id: str):
    """
    Obtener información de una foto georreferenciada por su ID.
    """
    try:
        engine = get_db_connection()
        with engine.connect() as conn:
            query = text("""
                SELECT id, nombre, descripcion,
                       ST_Y(ubicacion::geometry) as lat,
                       ST_X(ubicacion::geometry) as lon,
                       altitud, foto_path, foto_metadata,
                       timestamp_captura
                FROM geo.puntos
                WHERE id = :id AND activo = TRUE
            """)
            result = conn.execute(query, {"id": punto_id})
            row = result.fetchone()

            if not row:
                raise HTTPException(status_code=404, detail="Punto no encontrado")

            return {
                "id": str(row.id),
                "nombre": row.nombre,
                "descripcion": row.descripcion,
                "latitud": float(row.lat),
                "longitud": float(row.lon),
                "altitud": float(row.altitud) if row.altitud else None,
                "foto_path": row.foto_path,
                "foto_metadata": json.loads(row.foto_metadata) if row.foto_metadata else {},
                "timestamp": str(row.timestamp_captura),
            }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")


# --- Funciones auxiliares ---

def _leer_exif(content: bytes) -> dict:
    """Leer metadatos EXIF de una imagen."""
    try:
        from PIL import Image
        from PIL.ExifTags import TAGS

        img = Image.open(io.BytesIO(content))
        exif_raw = img._getexif()

        if not exif_raw:
            return {}

        exif = {}
        for tag_id, value in exif_raw.items():
            tag_name = TAGS.get(tag_id, tag_id)
            # Convertir bytes a string si es necesario
            if isinstance(value, bytes):
                try:
                    value = value.decode("utf-8", errors="replace")
                except Exception:
                    value = str(value)
            exif[tag_name] = value

        return exif

    except ImportError:
        return {"error": "Pillow no instalado"}
    except Exception as e:
        return {"error": str(e)}


def _extraer_gps_desde_exif(exif: dict) -> Optional[dict]:
    """Extraer coordenadas GPS de datos EXIF."""
    try:
        gps_info = exif.get("GPSInfo")
        if not gps_info:
            return None

        from PIL.ExifTags import GPSTAGS

        gps = {}
        for tag_id, value in gps_info.items():
            tag_name = GPSTAGS.get(tag_id, tag_id)
            gps[tag_name] = value

        def _to_decimal(gps_coord, ref):
            """Convertir GPS coord a decimal."""
            if not gps_coord:
                return None
            degrees = float(gps_coord[0])
            minutes = float(gps_coord[1])
            seconds = float(gps_coord[2])
            decimal = degrees + minutes / 60.0 + seconds / 3600.0
            if ref in ("S", "W"):
                decimal = -decimal
            return decimal

        lat = _to_decimal(gps.get("GPSLatitude"), gps.get("GPSLatitudeRef", "N"))
        lon = _to_decimal(gps.get("GPSLongitude"), gps.get("GPSLongitudeRef", "E"))
        alt = float(gps.get("GPSAltitude", 0)) if gps.get("GPSAltitude") else None

        if lat is not None and lon is not None:
            return {"latitud": lat, "longitud": lon, "altitud": alt}
        return None

    except Exception:
        return None
