# ============================================================
# Geo API — Clima
# ============================================================
# Endpoints para datos climáticos:
# - Tiempo real: OpenWeatherMap (requiere internet)
# - Histórico offline: WorldClim GeoTIFF (sin internet)
# ============================================================

import os
import json
import math
from typing import Optional
from datetime import datetime
from fastapi import APIRouter, Query, HTTPException
import httpx
import sqlalchemy
from sqlalchemy import text

router = APIRouter()

# Constantes
CLIMATE_DATA_DIR = "/data/climate/historical/colombia"
OWM_BASE_URL = "https://api.openweathermap.org/data/2.5"


def get_db_connection():
    pg_host = os.getenv("POSTGRES_HOST", "postgis")
    pg_port = os.getenv("POSTGRES_PORT", "5432")
    pg_db = os.getenv("POSTGRES_DB", "qgis_geo")
    pg_user = os.getenv("POSTGRES_USER", "qgis_user")
    pg_pass = os.getenv("POSTGRES_PASSWORD", "")
    db_url = f"postgresql://{pg_user}:{pg_pass}@{pg_host}:{pg_port}/{pg_db}"
    return sqlalchemy.create_engine(db_url)


@router.get("/actual")
async def clima_actual(
    lat: float = Query(..., description="Latitud"),
    lon: float = Query(..., description="Longitud"),
):
    """
    Obtener clima actual desde OpenWeatherMap (requiere internet).
    
    Si no hay conexión o no hay API key, devuelve datos offline
    como fallback.
    """
    api_key = os.getenv("OPENWEATHERMAP_API_KEY", "")

    # Intentar OpenWeatherMap primero
    if api_key and api_key != "tu_api_key_aqui":
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(
                    f"{OWM_BASE_URL}/weather",
                    params={
                        "lat": lat,
                        "lon": lon,
                        "appid": api_key,
                        "units": "metric",
                        "lang": "es",
                    },
                )

                if response.status_code == 200:
                    data = response.json()

                    resultado = {
                        "fuente": "openweathermap",
                        "timestamp": datetime.utcnow().isoformat() + "Z",
                        "ubicacion": {
                            "latitud": lat,
                            "longitud": lon,
                            "nombre": data.get("name", "Desconocido"),
                        },
                        "temperatura": {
                            "actual": data["main"]["temp"],
                            "sensacion_termica": data["main"]["feels_like"],
                            "minima": data["main"]["temp_min"],
                            "maxima": data["main"]["temp_max"],
                        },
                        "humedad": data["main"]["humidity"],
                        "presion": data["main"]["pressure"],
                        "viento": {
                            "velocidad": data["wind"]["speed"],
                            "direccion_grados": data["wind"].get("deg", 0),
                        },
                        "nubosidad": data.get("clouds", {}).get("all", 0),
                        "visibilidad": data.get("visibility", 0),
                        "clima": data["weather"][0]["description"],
                        "icono": data["weather"][0]["icon"],
                        "pais": data.get("sys", {}).get("country", ""),
                        "amanecer": data.get("sys", {}).get("sunrise"),
                        "atardecer": data.get("sys", {}).get("sunset"),
                    }

                    # Guardar en base de datos (async task simplificado)
                    try:
                        await _guardar_clima_en_db(lat, lon, resultado)
                    except Exception:
                        pass  # No crítico si falla el guardado

                    return resultado

        except (httpx.TimeoutException, httpx.ConnectError):
            pass  # Fallback a datos offline

    # Fallback: datos climáticos históricos offline
    return await _clima_historico_fallback(lat, lon)


@router.get("/historico")
async def clima_historico(
    lat: float = Query(..., description="Latitud"),
    lon: float = Query(..., description="Longitud"),
    variable: str = Query("tavg", description="Variable: tavg, tmin, tmax, prec, bioclim"),
):
    """
    Obtener datos climáticos históricos desde WorldClim (offline).
    
    Funciona SIN internet. Los datos deben haberse descargado previamente
    con el script download-climate.sh.
    """
    return await _leer_worldclim_offline(lat, lon, variable)


@router.get("/resumen")
async def resumen_climatico(
    lat: float = Query(..., description="Latitud"),
    lon: float = Query(..., description="Longitud"),
):
    """
    Resumen climático completo: actual (si hay conexión) + histórico offline.
    """
    actual = await clima_actual(lat, lon)
    historico = await _leer_worldclim_offline(lat, lon, "tavg")

    return {
        "ubicacion": {"latitud": lat, "longitud": lon},
        "actual": actual,
        "historico": historico if "error" not in historico else None,
        "nota": "Los datos actuales requieren internet. Los históricos funcionan offline.",
    }


# --- Funciones auxiliares ---

async def _clima_historico_fallback(lat: float, lon: float):
    """Fallback cuando no hay conexión a OpenWeatherMap."""
    historico = await _leer_worldclim_offline(lat, lon, "tavg")

    return {
        "fuente": "worldclim_offline",
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "ubicacion": {"latitud": lat, "longitud": lon},
        "mensaje": "Sin conexión a internet. Mostrando datos climáticos históricos offline.",
        "temperatura_aprox": historico.get("valor"),
        "unidad": "°C",
        "periodo": "1970-2000 (promedio histórico WorldClim v2.1)",
        "detalle_historico": historico,
    }


async def _leer_worldclim_offline(lat: float, lon: float, variable: str):
    """
    Leer datos WorldClim desde archivos GeoTIFF locales.
    NOTA: Implementación básica. Para producción se recomienda
    usar rasterio o xarray + rioxarray.
    """
    import struct

    # Buscar archivo GeoTIFF correspondiente
    tiff_file = None
    if os.path.isdir(CLIMATE_DATA_DIR):
        for f in os.listdir(CLIMATE_DATA_DIR):
            if f.endswith(".tif") and variable.lower() in f.lower():
                tiff_file = os.path.join(CLIMATE_DATA_DIR, f)
                break

    if not tiff_file:
        return {
            "error": f"No hay datos WorldClim para '{variable}' en Colombia.",
            "solucion": "Ejecuta: bash /opt/Qgis-server/scripts/download-climate.sh",
            "datos_disponibles": os.listdir(CLIMATE_DATA_DIR) if os.path.isdir(CLIMATE_DATA_DIR) else [],
        }

    try:
        import rasterio
        from pyproj import Transformer

        with rasterio.open(tiff_file) as src:
            # Transformar WGS84 a CRS del raster si es necesario
            if src.crs and src.crs.to_string() != "EPSG:4326":
                transformer = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
                x, y = transformer.transform(lon, lat)
            else:
                x, y = lon, lat

            # Muestrear el valor
            for val in src.sample([(x, y)]):
                valor = float(val[0])
                break

            # Obtener metadata
            metadata = {
                "archivo": os.path.basename(tiff_file),
                "crs": str(src.crs),
                "resolucion": src.res,
                "bounds": src.bounds._asdict() if hasattr(src.bounds, '_asdict') else {},
            }

            return {
                "variable": variable,
                "valor": round(valor, 2) if valor != -9999 and not math.isnan(valor) else None,
                "unidad": "°C" if "temp" in variable.lower() or "tavg" in variable.lower() or "tmin" in variable.lower() or "tmax" in variable.lower() else "mm",
                "periodo": "1970-2000",
                "fuente": "WorldClim v2.1",
                "metadata": metadata,
            }

    except ImportError:
        return {
            "error": "rasterio no está instalado en el contenedor.",
            "detalle": "Revisa el Dockerfile y requirements.txt",
        }
    except Exception as e:
        return {
            "error": f"Error al leer archivo WorldClim: {str(e)}",
            "archivo": tiff_file,
        }


async def _guardar_clima_en_db(lat: float, lon: float, data: dict):
    """Guardar registro climático en PostGIS."""
    try:
        engine = get_db_connection()
        with engine.connect() as conn:
            query = text("""
                INSERT INTO geo.clima_registros (
                    ubicacion, fuente, temperatura, sensacion_termica,
                    humedad, presion, velocidad_viento, direccion_viento,
                    nubosidad, visibilidad, clima_descripcion, datos_raw
                ) VALUES (
                    ST_SetSRID(ST_MakePoint(:lon, :lat), 4326),
                    :fuente, :temp, :feels_like,
                    :humedad, :presion, :viento_vel, :viento_dir,
                    :nubosidad, :visibilidad, :descripcion, :raw
                )
            """)
            conn.execute(query, {
                "lat": lat, "lon": lon,
                "fuente": "openweathermap",
                "temp": data["temperatura"]["actual"],
                "feels_like": data["temperatura"]["sensacion_termica"],
                "humedad": data["humedad"],
                "presion": data["presion"],
                "viento_vel": data["viento"]["velocidad"],
                "viento_dir": data["viento"]["direccion_grados"],
                "nubosidad": data["nubosidad"],
                "visibilidad": data["visibilidad"],
                "descripcion": data["clima"],
                "raw": json.dumps(data),
            })
            conn.commit()
    except Exception:
        pass  # No crítico
