# 🗺️ QGIS Geo Server Colombia

> **Servidor geoespacial auto-contenido para Colombia** — PostGIS + QGIS Server + FastAPI + Nginx.  
> Diseñado para funcionar **offline-first**: mapas vectoriales, clima histórico y georreferenciación sin conexión a internet.

---

## 📦 Stack Tecnológico

| Componente | Tecnología | Puerto Host | Estado |
|------------|-----------|-------------|--------|
| **Base de datos espacial** | PostGIS 16-3.4 (Alpine) | `5433` | ✅ |
| **Servidor de mapas** | QGIS Server 3.40 LTR | `8081` | ✅ |
| **API Geoespacial** | FastAPI + Python 3.13 | `8000` | ✅ |
| **Proxy reverso** | Nginx (Alpine) | `8088` | ✅ |

## 🚀 Inicio Rápido

```bash
# 1. Clonar
git clone https://github.com/brysoftserver/qgis-geo-server-colombia.git
cd qgis-geo-server-colombia

# 2. Configurar variables de entorno
cp .env.example .env
# Edita .env con tu password y API key de OpenWeatherMap

# 3. Iniciar todos los servicios
docker compose up -d

# 4. Verificar salud del sistema
curl http://localhost:8088/health
```

Accede a la documentación de la API en: [`http://localhost:8088/docs`](http://localhost:8088/docs)

---

## 🌐 Punto de Entrada Único — Nginx (`http://localhost:8088`)

| Ruta | Proxy hacia | Descripción |
|------|-------------|-------------|
| `/api/*` | FastAPI (geo-api:8000) | API REST geoespacial |
| `/qgis/*` | QGIS Server (WMS/WFS) | Mapas WMS desde QGIS |
| `/docs` | FastAPI /docs | Swagger UI |
| `/openapi.json` | FastAPI /openapi.json | Especificación OpenAPI |
| `/health` | FastAPI /health | Healthcheck del sistema |
| `/tiles/*` | Nginx estático | Teselas estáticas |

---

## 📡 Endpoints de la API

### 🗺️ Georreferenciación — `/api/georeference/`

| Método | Ruta | Descripción |
|--------|------|-------------|
| `GET` | `/api/georeference/?lat=X&lon=X` | Convierte coordenadas a UTM, MGRS y zona horaria. Ej: `?lat=4.711&lon=-74.072` → Bogotá |
| `POST` | `/api/georeference/guardar` | Guarda un punto georreferenciado en PostGIS |
| `GET` | `/api/georeference/cercanos?lat=X&lon=X&radio_km=N` | Puntos cercanos a una ubicación |

### 🌤️ Clima — `/api/climate/`

| Método | Ruta | Descripción |
|--------|------|-------------|
| `GET` | `/api/climate/actual?lat=X&lon=X` | Clima en tiempo real (OpenWeatherMap) con fallback a WorldClim offline |
| `GET` | `/api/climate/historico?lat=X&lon=X` | Datos históricos WorldClim v2.1 (1970-2000) **offline** |
| `GET` | `/api/climate/resumen?lat=X&lon=X` | Resumen combinado (actual + histórico) |

### 🧭 Mapas Offline — `/api/maps/`

| Método | Ruta | Descripción |
|--------|------|-------------|
| `GET` | `/api/maps/capas` | Lista capas MBTiles disponibles |
| `GET` | `/api/maps/tesela/{z}/{x}/{y}` | Sirve vector tiles PBF desde MBTiles **offline** |

### 📸 Fotos — `/api/photos/`

| Método | Ruta | Descripción |
|--------|------|-------------|
| `POST` | `/api/photos/subir` | Sube foto con geotag (extrae GPS de EXIF) |
| `GET` | `/api/photos/{punto_id}` | Obtiene info de fotos de un punto |

---

## 🗄️ Base de Datos — PostGIS

**Esquema `geo`** con las siguientes tablas:

| Tabla | Descripción |
|-------|-------------|
| `geo.puntos` | Puntos georreferenciados (PointZ con altitud) |
| `geo.clima_registros` | Registros climáticos por ubicación |
| `geo.sesiones` | Agrupación de puntos en sesiones de campo |
| `geo.sesion_puntos` | Relación M:N entre sesiones y puntos |
| `geo.capas_offline` | Catálogo de capas descargadas para uso offline |

**Funciones:**

| Función | Descripción |
|---------|-------------|
| `geo.clima_en_punto(lat, lon, radio_km)` | Obtiene el clima más cercano a un punto |
| `geo.puntos_cercanos(lat, lon, radio_km)` | Encuentra puntos dentro de un radio |

**Conexión externa:** `localhost:5433`

---

## 📂 Estructura del Proyecto

```
/opt/Qgis-server/
├── docker-compose.yml          # Orquestación de servicios
├── .env.example                # Plantilla de variables de entorno
├── .gitignore
├── README.md
│
├── postgis/
│   ├── init/
│   │   ├── 01-extensions.sql   # Extensiones PostGIS, pgRouting, etc.
│   │   └── 02-schema.sql       # Esquema geo, tablas y funciones
│   └── data/                   # Datos persistentes (ignorado por git)
│
├── qgis-server/
│   └── projects/
│       └── colombia_base.qgs   # Proyecto QGIS con capa PostGIS
│
├── nginx/
│   └── nginx.conf              # Proxy reverso
│
├── python-env/
│   ├── Dockerfile              # Python 3.13 slim + GDAL
│   ├── requirements.txt
│   ├── main.py                 # FastAPI entry point
│   └── api/
│       ├── health.py           # Healthcheck del sistema
│       ├── georeference.py     # UTM, MGRS, zona horaria
│       ├── climate.py          # WorldClim offline + OpenWeatherMap
│       ├── maps.py             # MBTiles server
│       └── photos.py           # Fotos geotaggeadas
│
├── scripts/
│   ├── setup.sh                # Instalación completa automatizada
│   ├── download-osm-tiles.sh   # Descarga OSM + tilemaker
│   ├── download-climate.sh     # Descarga WorldClim v2.1 Colombia
│   └── backup-postgis.sh       # Backup de la base de datos
│
├── climate-data/
│   └── historical/colombia/    # 48 GeoTIFFs WorldClim (tmin/tmax/tavg/prec)
│
└── maptiles/
    └── osm/                    # MBTiles Colombia (287k teselas, ignorado por git)
```

---

## 📦 Datos Offline

### Teselas OSM (Vector Tiles)
- **Formato:** MBTiles (OpenMapTiles schema)
- **Cobertura:** Colombia (z0-z14)
- **287,038 teselas** (~339MB)
- Capas: place, boundary, transportation, building, water, landuse, landcover, poi, waterway, aeroway, park, mountain_peak, housenumber, aerodrome_label

### Clima histórico (WorldClim v2.1)
- **4 variables:** temperatura mínima, máxima, promedio y precipitación
- **12 meses** cada una = **48 archivos GeoTIFF**
- **Resolución:** 10 minutos (~18.5km en el ecuador)
- **Período:** 1970-2000
- Recortados a los límites de Colombia

---

## 🔧 Scripts Útiles

```bash
# Instalación completa (requisitos → build → deploy → test)
bash scripts/setup.sh

# Backup de PostGIS
bash scripts/backup-postgis.sh

# Descargar/actualizar teselas OSM de Colombia
bash scripts/download-osm-tiles.sh

# Descargar/actualizar datos climáticos WorldClim
bash scripts/download-climate.sh
```

## 🩺 Healthcheck

```bash
docker compose ps                    # Estado de todos los contenedores
docker compose logs -f               # Logs en tiempo real
docker compose logs qgis-server      # Logs de QGIS Server
docker compose restart geo-api       # Reiniciar API
```

---

## 🔐 Variables de Entorno (`.env`)

| Variable | Descripción | Default |
|----------|-------------|---------|
| `POSTGRES_DB` | Nombre de la base de datos | `qgis_geo` |
| `POSTGRES_USER` | Usuario de PostGIS | `qgis_user` |
| `POSTGRES_PASSWORD` | Contraseña | *(requerido)* |
| `NGINX_PORT` | Puerto del proxy Nginx | `8088` |
| `TZ` | Zona horaria | `America/Bogota` |
| `OPENWEATHERMAP_API_KEY` | API key para clima en tiempo real | *(opcional)* |

---

## 🐳 Servicios Docker

```mermaid
graph LR
    A[🌐 Usuario] --> B[Nginx :8088]
    B --> C[FastAPI :8000]
    B --> D[QGIS Server :8081]
    B --> E[Teselas estáticas]
    C --> F[PostGIS :5432]
    D --> F
    C --> G[WorldClim GeoTIFFs]
    D --> H[MBTiles OSM]
```

---

## 🗺️ Créditos y Fuentes de Datos

- **[WorldClim](https://www.worldclim.org/)** — Datos climáticos globales (Fick & Hijmans, 2017)
- **[OpenStreetMap](https://www.openstreetmap.org/)** — Datos cartográficos (© OpenStreetMap contributors, ODbL)
- **[tilemaker](https://github.com/systemed/tilemaker)** — Generación de vector tiles desde OSM
- **[QGIS](https://qgis.org/)** — Servidor de mapas OGC
- **[PostGIS](https://postgis.net/)** — Extensión espacial para PostgreSQL

---

## 📄 Licencia

Este proyecto se distribuye bajo los términos de la licencia MIT.  
Los datos de OpenStreetMap están bajo licencia **ODbL**.  
Los datos de WorldClim son de uso libre para fines no comerciales.
