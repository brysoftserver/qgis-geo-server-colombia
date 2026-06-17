# ============================================================
# Python Geoespacial — Dockerfile
# ============================================================
FROM python:3.13-slim-bookworm

LABEL maintainer="QGIS Geo Server <tu-email@ejemplo.com>"
LABEL description="Entorno Python para procesamiento geoespacial, clima y API REST"

# Evita prompts interactivos
ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# Instalar dependencias del sistema para GDAL, Proj, GEOS, etc.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgdal-dev \
    gdal-bin \
    proj-bin \
    proj-data \
    libgeos-dev \
    sqlite3 \
    libsqlite3-mod-spatialite \
    curl \
    wget \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

ENV CPLUS_INCLUDE_PATH=/usr/include/gdal
ENV C_INCLUDE_PATH=/usr/include/gdal

# Crear directorio de trabajo
WORKDIR /app

# Copiar e instalar dependencias Python
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Verificar instalación de librerías clave
RUN python3 -c "from shapely.geometry import Point; print('Shapely OK')" && \
    python3 -c "import geopandas; print(f'GeoPandas OK - {geopandas.__version__}')" && \
    python3 -c "import rasterio; print(f'Rasterio OK - {rasterio.__version__}')" && \
    python3 -c "import pyproj; print(f'PyProj OK - {pyproj.__version__}')"

# Copiar código de la aplicación
COPY main.py .
COPY api/ ./api/

# Puerto de la API
EXPOSE 8000

# Comando de inicio
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
