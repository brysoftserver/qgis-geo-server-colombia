# ============================================================
# Geo API — FastAPI Application Entry Point
# ============================================================
# Servicio REST para georreferenciación, datos climáticos
# y consultas geoespaciales — offline-first
# ============================================================

import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

# Cargar variables de entorno
load_dotenv()

# Importar routers
from api.georeference import router as georeference_router
from api.climate import router as climate_router
from api.maps import router as maps_router
from api.photos import router as photos_router
from api.health import router as health_router
from api.reports import router as reports_router
from api.forms import router as forms_router
from api.auth import router as auth_router

# Crear aplicación
app = FastAPI(
    title="QGIS Geo API — Colombia",
    description="""
    API Geoespacial para georreferenciación, clima y mapas offline.
    
    ## Endpoints principales:
    * **/georeference/** — Georreferenciar coordenadas, obtener info del punto
    * **/climate/** — Datos climáticos (tiempo real e histórico offline)
    * **/maps/** — Teselas de mapas offline (MBTiles)
    * **/photos/** — Georreferenciación de fotos (lectura EXIF)
    * **/pdfs/** — Generación y descarga de reportes PDF
    
    ## Offline-first:
    Los datos climáticos históricos y mapas base funcionan sin internet.
    El clima en tiempo real requiere conexión a OpenWeatherMap.
    """,
    version="1.0.0",
    contact={
        "name": "QGIS Geo Server",
        "url": "http://localhost:8088",
    },
    license_info={
        "name": "MIT",
    },
)

# CORS — permitir desde cualquier origen (app móvil, web)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Incluir routers
app.include_router(health_router, prefix="/health", tags=["Health"])
app.include_router(georeference_router, prefix="/api/georeference", tags=["Georeferencia"])
app.include_router(climate_router, prefix="/api/climate", tags=["Clima"])
app.include_router(maps_router, prefix="/api/maps", tags=["Mapas"])
app.include_router(photos_router, prefix="/api/photos", tags=["Fotos"])
app.include_router(reports_router, prefix="/api/pdfs", tags=["PDFs"])
app.include_router(forms_router, prefix="/api/formularios", tags=["Formularios"])
app.include_router(auth_router, prefix="/api/auth", tags=["Autenticación"])

# Raíz
@app.get("/", tags=["Root"])
async def root():
    return {
        "nombre": "QGIS Geo API — Colombia",
        "version": "1.0.0",
        "documentacion": "/docs",
        "endpoints": {
            "health": "/health",
            "georeference": "/api/georeference/",
            "climate": "/api/climate/",
            "maps": "/api/maps/",
            "photos": "/api/photos/",
            "pdfs": "/api/pdfs/",
        },
        "estado": "operativo",
    }
