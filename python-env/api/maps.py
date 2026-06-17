# ============================================================
# Geo API — Mapas Offline
# ============================================================
# Endpoints para servir teselas de mapas offline (MBTiles)
# y metadatos de capas disponibles.
# ============================================================

import os
import math
import sqlite3
from typing import Optional
from fastapi import APIRouter, Query, Path, HTTPException
from fastapi.responses import Response

router = APIRouter()

# Directorio de teselas
TILES_DIR = "/data/maptiles/osm"

# Tipos MIME para teselas
MIME_TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "pbf": "application/x-protobuf",
    "webp": "image/webp",
}


@router.get("/capas")
async def listar_capas():
    """
    Listar todas las capas de mapas offline disponibles (archivos MBTiles).
    """
    capas = []

    if not os.path.isdir(TILES_DIR):
        return {"capas": [], "mensaje": "No hay datos de teselas. Ejecuta download-osm-tiles.sh"}

    for f in os.listdir(TILES_DIR):
        if f.endswith(".mbtiles"):
            filepath = os.path.join(TILES_DIR, f)
            size_mb = round(os.path.getsize(filepath) / (1024 * 1024), 2)

            # Leer metadata del MBTiles
            metadata = _leer_metadata_mbtiles(filepath)

            capas.append({
                "archivo": f,
                "tamaño_mb": size_mb,
                "metadata": metadata,
            })

    return {
        "total": len(capas),
        "capas": capas,
    }


@router.get("/tesela/{z}/{x}/{y}")
async def obtener_tesela(
    z: int = Path(..., ge=0, le=22, description="Nivel de zoom"),
    x: int = Path(..., ge=0, description="Columna de tesela (X)"),
    y: int = Path(..., ge=0, description="Fila de tesela (Y)"),
    formato: str = Query("png", description="Formato: png, jpg, pbf"),
    capa: str = Query("colombia", description="Nombre de la capa (sin .mbtiles)"),
):
    """
    Obtener una tesela de mapa desde archivos MBTiles locales.
    Funciona SIN internet.
    
    Parámetros:
    - z: nivel de zoom (0-22)
    - x: columna de tesela
    - y: fila de tesela (TMS: Y invertido)
    - formato: png, jpg, pbf
    - capa: nombre del archivo .mbtiles (sin extensión)
    """
    # Buscar archivo MBTiles
    mbtiles_path = os.path.join(TILES_DIR, f"{capa}.mbtiles")
    if not os.path.exists(mbtiles_path):
        # Buscar cualquier .mbtiles disponible
        mbtiles_files = [f for f in os.listdir(TILES_DIR) if f.endswith(".mbtiles")]
        if not mbtiles_files:
            raise HTTPException(
                status_code=404,
                detail="No hay archivos MBTiles. Ejecuta download-osm-tiles.sh primero.",
            )
        mbtiles_path = os.path.join(TILES_DIR, mbtiles_files[0])

    # Leer tesela del MBTiles
    tile_data = _leer_tesela_mbtiles(mbtiles_path, z, x, y)

    if tile_data is None:
        # Tesela vacía (océano o fuera de rango)
        mime = MIME_TYPES.get(formato, "image/png")
        return Response(
            content=_tesela_vacia(),
            media_type=mime,
            headers={"Cache-Control": "public, max-age=3600"},
        )

    # Determinar MIME type
    if tile_data[:2] == b"\x1f\x8b":  # gzip = PBF comprimido
        mime = "application/x-protobuf"
    elif tile_data[:3] == b"\x89PNG":
        mime = "image/png"
    elif tile_data[:2] == b"\xff\xd8":
        mime = "image/jpeg"
    else:
        mime = MIME_TYPES.get(formato, "image/png")

    return Response(
        content=tile_data,
        media_type=mime,
        headers={
            "Cache-Control": "public, max-age=86400, immutable",
            "Access-Control-Allow-Origin": "*",
        },
    )


# --- Funciones auxiliares ---

def _leer_tesela_mbtiles(mbtiles_path: str, z: int, x: int, y: int) -> Optional[bytes]:
    """
    Leer una tesela de un archivo MBTiles (formato TMS: Y invertido).
    """
    # MBTiles usa TMS donde Y = 2^z - 1 - y (invertido)
    tms_y = (2**z - 1) - y

    try:
        conn = sqlite3.connect(f"file:{mbtiles_path}?mode=ro", uri=True)
        cursor = conn.cursor()

        cursor.execute(
            "SELECT tile_data FROM tiles WHERE zoom_level = ? AND tile_column = ? AND tile_row = ?",
            (z, x, tms_y),
        )
        row = cursor.fetchone()
        conn.close()

        if row and row[0]:
            return row[0]
        return None

    except (sqlite3.Error, FileNotFoundError):
        return None


def _leer_metadata_mbtiles(mbtiles_path: str) -> dict:
    """Leer metadata de un archivo MBTiles."""
    metadata = {}
    try:
        conn = sqlite3.connect(f"file:{mbtiles_path}?mode=ro", uri=True)
        cursor = conn.cursor()

        cursor.execute("SELECT name, value FROM metadata")
        for name, value in cursor.fetchall():
            metadata[name] = value

        conn.close()
    except (sqlite3.Error, FileNotFoundError):
        metadata = {"error": "No se pudo leer metadata"}

    return metadata


def _tesela_vacia() -> bytes:
    """Generar una tesela PNG transparente (1x1 píxel)."""
    # Minimal PNG: 1x1 píxel transparente
    return bytes([
        0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A,  # PNG header
        0x00, 0x00, 0x00, 0x0D, 0x49, 0x48, 0x44, 0x52,  # IHDR chunk
        0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,  # 1x1 pixel
        0x08, 0x06, 0x00, 0x00, 0x00, 0x1F, 0x15, 0xC4,  # RGBA, 8-bit
        0x89, 0x00, 0x00, 0x00, 0x0A, 0x49, 0x44, 0x41,  # IDAT chunk
        0x54, 0x78, 0x9C, 0x62, 0x00, 0x00, 0x00, 0x02,  # compressed data
        0x00, 0x01, 0xE5, 0x27, 0xDE, 0xFC, 0x00, 0x00,  # ...
        0x00, 0x00, 0x49, 0x45, 0x4E, 0x44, 0xAE, 0x42,  # IEND chunk
        0x60, 0x82,
    ])
