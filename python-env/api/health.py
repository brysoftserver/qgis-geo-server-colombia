# ============================================================
# Health Check
# ============================================================

import os
from datetime import datetime
from fastapi import APIRouter
import sqlalchemy

router = APIRouter()

VERSION_INFO = {}

try:
    import geopandas
    VERSION_INFO["geopandas"] = geopandas.__version__
except Exception:
    VERSION_INFO["geopandas"] = "no instalado"

try:
    import rasterio
    VERSION_INFO["rasterio"] = rasterio.__version__
except Exception:
    VERSION_INFO["rasterio"] = "no instalado"

try:
    import shapely
    VERSION_INFO["shapely"] = shapely.__version__
except Exception:
    VERSION_INFO["shapely"] = "no instalado"

try:
    import pyproj
    VERSION_INFO["pyproj"] = pyproj.__version__
except Exception:
    VERSION_INFO["pyproj"] = "no instalado"

try:
    import xarray
    VERSION_INFO["xarray"] = xarray.__version__
except Exception:
    VERSION_INFO["xarray"] = "no instalado"


@router.get("")
@router.get("/")
async def health_check():
    """Verificar que el servicio está funcionando correctamente."""
    db_status = "no verificado"
    try:
        pg_host = os.getenv("POSTGRES_HOST", "postgis")
        pg_port = os.getenv("POSTGRES_PORT", "5432")
        pg_db = os.getenv("POSTGRES_DB", "qgis_geo")
        pg_user = os.getenv("POSTGRES_USER", "qgis_user")
        pg_pass = os.getenv("POSTGRES_PASSWORD", "")

        db_url = f"postgresql://{pg_user}:{pg_pass}@{pg_host}:{pg_port}/{pg_db}"
        engine = sqlalchemy.create_engine(db_url, connect_args={"connect_timeout": 3})
        with engine.connect() as conn:
            result = conn.execute(sqlalchemy.text("SELECT PostGIS_Full_Version()"))
            pg_version = result.scalar()
            db_status = f"conectado — {str(pg_version)[:60]}..."
    except Exception as e:
        db_status = f"error: {str(e)[:80]}"

    climate_dir = "/data/climate/historical/colombia"
    maptiles_dir = "/data/maptiles/osm"
    climate_files = []
    maptiles_files = []

    if os.path.isdir(climate_dir):
        climate_files = os.listdir(climate_dir)
    if os.path.isdir(maptiles_dir):
        maptiles_files = [f for f in os.listdir(maptiles_dir) if f.endswith((".mbtiles", ".pbf"))]

    api_key = os.getenv("OPENWEATHERMAP_API_KEY", "")
    owm_status = "configurada" if api_key and api_key != "tu_api_key_aqui" else "no configurada"

    return {
        "estado": "saludable",
        "timestamp": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "base_datos": db_status,
        "librerias": VERSION_INFO,
        "datos_offline": {
            "clima_archivos": len(climate_files),
            "teselas_archivos": len(maptiles_files),
            "clima_dir": climate_files[:5] if climate_files else "vacio",
            "teselas": maptiles_files[:5] if maptiles_files else "vacio",
        },
        "openweathermap_api_key": owm_status,
    }
