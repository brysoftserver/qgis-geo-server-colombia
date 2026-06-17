# ============================================================
# Geo API — Georreferenciación
# ============================================================
# Endpoints para georreferenciar puntos, obtener información
# del terreno, elevación, y datos asociados a coordenadas.
# ============================================================

import os
import math
from typing import Optional
from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel
import sqlalchemy
from sqlalchemy import text

router = APIRouter()


# --- Modelos ---

class GeoPuntoInput(BaseModel):
    latitud: float
    longitud: float
    altitud: Optional[float] = None
    nombre: Optional[str] = None
    descripcion: Optional[str] = None


class GeoPuntoOutput(BaseModel):
    id: str
    latitud: float
    longitud: float
    altitud: Optional[float]
    nombre: Optional[str]
    huso_utm: int
    banda_utm: str
    codigo_mgrs: str
    zona_horaria: str
    pais: str
    mensaje: str


# --- Utilidades ---

def get_db_connection():
    """Obtener conexión a PostGIS."""
    pg_host = os.getenv("POSTGRES_HOST", "postgis")
    pg_port = os.getenv("POSTGRES_PORT", "5432")
    pg_db = os.getenv("POSTGRES_DB", "qgis_geo")
    pg_user = os.getenv("POSTGRES_USER", "qgis_user")
    pg_pass = os.getenv("POSTGRES_PASSWORD", "")

    db_url = f"postgresql://{pg_user}:{pg_pass}@{pg_host}:{pg_port}/{pg_db}"
    engine = sqlalchemy.create_engine(db_url)
    return engine


def latlon_a_utm(lat: float, lon: float) -> tuple:
    """Calcular huso UTM y banda a partir de latitud/longitud."""
    huso = math.floor((lon + 180) / 6) + 1

    # Bandas UTM (letras)
    bandas = "CDEFGHJKLMNPQRSTUVWXX"
    idx = min(max(int((lat + 80) / 8), 0), len(bandas) - 1)
    banda = bandas[idx]

    return huso, banda


def latlon_a_mgrs(lat: float, lon: float) -> str:
    """Calcular código MGRS simplificado (cuadrícula 100km)."""
    huso, banda = latlon_a_utm(lat, lon)

    # Cuadrícula de 100km (simplificada)
    letras_easting = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    letras_northing = "ABCDEFGHJKLMNPQRSTUVWXYZ"

    col = int((lon + 180) / 6) % 20
    row = int((lat + 80) / 8) % 20

    este = letras_easting[col % len(letras_easting)]
    norte = letras_northing[row % len(letras_northing)]

    return f"{huso}{banda}{este}{norte}"


def obtener_zona_horaria(lat: float, lon: float) -> str:
    """Estimar zona horaria desde longitud."""
    utc_offset = round(lon / 15)
    signo = "+" if utc_offset >= 0 else ""
    return f"UTC{signo}{utc_offset}"


# --- Endpoints ---

@router.get("/")
async def georeference_info(
    lat: float = Query(..., ge=-90, le=90, description="Latitud (-90 a 90)"),
    lon: float = Query(..., ge=-180, le=180, description="Longitud (-180 a 180)"),
    alt: Optional[float] = Query(None, description="Altitud en metros"),
):
    """
    Obtener información de georreferenciación para un punto.
    
    Devuelve coordenadas, huso UTM, código MGRS, zona horaria,
    país (deducido), y altitud si se proporciona o se puede estimar.
    """
    huso, banda = latlon_a_utm(lat, lon)
    mgrs = latlon_a_mgrs(lat, lon)
    zona_horaria = obtener_zona_horaria(lat, lon)

    # Determinar país (Colombia check básico)
    if -79.0 <= lon <= -67.0 and -4.0 <= lat <= 13.0:
        pais = "Colombia"
    else:
        pais = "Desconocido / Fuera del área configurada"

    return GeoPuntoOutput(
        id=f"{lat:.6f}_{lon:.6f}",
        latitud=round(lat, 6),
        longitud=round(lon, 6),
        altitud=alt,
        nombre=None,
        huso_utm=huso,
        banda_utm=banda,
        codigo_mgrs=mgrs,
        zona_horaria=zona_horaria,
        pais=pais,
        mensaje=f"Punto georreferenciado: {lat:.6f}, {lon:.6f} | UTM: {huso}{banda} | MGRS: {mgrs}",
    )


@router.post("/guardar")
async def guardar_punto(punto: GeoPuntoInput):
    """
    Guardar un punto georreferenciado en la base de datos PostGIS.
    """
    try:
        engine = get_db_connection()
        with engine.connect() as conn:
            query = text("""
                INSERT INTO geo.puntos (nombre, descripcion, ubicacion, altitud)
                VALUES (
                    :nombre,
                    :descripcion,
                    ST_SetSRID(ST_MakePoint(:longitud, :latitud), 4326),
                    :altitud
                )
                RETURNING id, 
                         ST_Y(ubicacion::geometry) as lat,
                         ST_X(ubicacion::geometry) as lon
            """)
            result = conn.execute(query, {
                "nombre": punto.nombre,
                "descripcion": punto.descripcion,
                "latitud": punto.latitud,
                "longitud": punto.longitud,
                "altitud": punto.altitud,
            })
            conn.commit()
            row = result.fetchone()

            return {
                "estado": "guardado",
                "id": str(row.id),
                "latitud": float(row.lat),
                "longitud": float(row.lon),
                "mensaje": f"Punto guardado con ID {row.id}",
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al guardar: {str(e)}")


@router.get("/cercanos")
async def puntos_cercanos(
    lat: float = Query(..., description="Latitud"),
    lon: float = Query(..., description="Longitud"),
    radio_km: float = Query(5.0, description="Radio de búsqueda en kilómetros"),
):
    """
    Buscar puntos georreferenciados cercanos a una ubicación.
    """
    try:
        engine = get_db_connection()
        with engine.connect() as conn:
            query = text("""
                SELECT id, nombre, descripcion,
                       ST_Y(ubicacion::geometry) as lat,
                       ST_X(ubicacion::geometry) as lon,
                       altitud,
                       ST_DistanceSphere(ubicacion, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)) as distancia_m,
                       timestamp_captura
                FROM geo.puntos
                WHERE ST_DWithinSphere(
                    ubicacion,
                    ST_SetSRID(ST_MakePoint(:lon, :lat), 4326),
                    :radio_m
                )
                AND activo = TRUE
                ORDER BY distancia_m ASC
                LIMIT 50
            """)
            result = conn.execute(query, {
                "lat": lat, "lon": lon,
                "radio_m": radio_km * 1000,
            })
            puntos = []
            for row in result:
                puntos.append({
                    "id": str(row.id),
                    "nombre": row.nombre,
                    "descripcion": row.descripcion,
                    "latitud": float(row.lat),
                    "longitud": float(row.lon),
                    "altitud": float(row.altitud) if row.altitud else None,
                    "distancia_m": round(float(row.distancia_m), 2),
                    "timestamp": str(row.timestamp_captura),
                })

            return {
                "centro": {"latitud": lat, "longitud": lon},
                "radio_km": radio_km,
                "total": len(puntos),
                "puntos": puntos,
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al buscar: {str(e)}")
