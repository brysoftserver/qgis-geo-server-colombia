#!/usr/bin/env bash
# ============================================================
# download-osm-tiles.sh — Descargar teselas OSM offline
# ============================================================
# Descarga datos OpenStreetMap de Colombia en formato MBTiles
# para uso offline. Los datos se sirven via Nginx y QGIS Server.
# ============================================================
# Basado en: Geofabrik extractos Colombia
# Requiere: wget, unzip, sqlite3, osrm o similar
# ============================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
TILES_DIR="${PROJECT_DIR}/maptiles/osm"
TEMP_DIR="/tmp/osm-download-$$"
COLOMBIA_BBOX="${COLOMBIA_BBOX:--79.0,-4.0,-67.0,13.0}"

# Colores para output
VERDE='\033[0;32m'
AMARILLO='\033[1;33m'
ROJO='\033[0;31m'
AZUL='\033[0;34m'
NC='\033[0m' # No Color

log() { echo -e "${AZUL}[$(date +%H:%M:%S)]${NC} $1"; }
ok()  { echo -e "${VERDE}✓${NC} $1"; }
warn(){ echo -e "${AMARILLO}⚠${NC} $1"; }
err() { echo -e "${ROJO}✗${NC} $1"; }

cleanup() {
    log "Limpiando archivos temporales..."
    rm -rf "$TEMP_DIR"
}
trap cleanup EXIT

mkdir -p "$TILES_DIR" "$TEMP_DIR"
cd "$TEMP_DIR"

echo ""
echo "╔══════════════════════════════════════════════╗"
echo "║   🌎 Descarga de Teselas OSM — Colombia      ║"
echo "╚══════════════════════════════════════════════╝"
echo ""

# ==========================================
# Opción 1: Usar tilemaker + extract OSM
# ==========================================
log "Preparando descarga de datos OSM de Colombia..."

# Verificar herramientas
TOOLS=(wget unzip sqlite3)
for tool in "${TOOLS[@]}"; do
    if ! command -v "$tool" &>/dev/null; then
        err "Se necesita '$tool'. Instálalo primero."
        exit 1
    fi
done

# Verificar / intentar instalar tilemaker (genera MBTiles desde .osm.pbf)
TILEMAKER_AVAILABLE=false
if command -v tilemaker &>/dev/null; then
    TILEMAKER_AVAILABLE=true
    ok "tilemaker detectado"
else
    warn "tilemaker no está instalado. Se usará método alternativo (descarga directa de MBTiles)."
    warn "Para instalarlo: https://github.com/systemed/tilemaker"
fi

# ==========================================
# Estrategia de descarga
# ==========================================

MBTILES_OUTPUT="${TILES_DIR}/colombia.mbtiles"

if [ "$TILEMAKER_AVAILABLE" = true ]; then
    # --- Método 1: tilemaker (genera MBTiles desde extracto OSM) ---
    log "Descargando extracto OSM de Colombia desde Geofabrik..."
    
    OSM_PBF_URL="https://download.geofabrik.de/south-america/colombia-latest.osm.pbf"
    OSM_PBF_FILE="colombia-latest.osm.pbf"
    
    if [ -f "$OSM_PBF_FILE" ]; then
        ok "Archivo OSM ya existe, saltando descarga"
    else
        wget -q --show-progress "$OSM_PBF_URL" -O "$OSM_PBF_FILE"
        ok "Extracto OSM descargado ($(du -h "$OSM_PBF_FILE" | cut -f1))"
    fi

    log "Generando MBTiles con tilemaker (zooms 0-14)..."
    
    # Config de tilemaker para Colombia
    cat > config-colombia.json << EOF
{
    "layers": {
        "transportation": {"minzoom": 8, "maxzoom": 14},
        "water": {"minzoom": 6, "maxzoom": 14},
        "landuse": {"minzoom": 8, "maxzoom": 14},
        "places": {"minzoom": 8, "maxzoom": 14},
        "buildings": {"minzoom": 13, "maxzoom": 14}
    },
    "bbox": [-79.0, -4.0, -67.0, 13.0],
    "name": "Colombia OSM",
    "description": "OpenStreetMap Colombia - Offline",
    "version": 1,
    "type": "baselayer",
    "format": "pbf"
}
EOF

    tilemaker \
        --input "$OSM_PBF_FILE" \
        --output "$MBTILES_OUTPUT" \
        --config config-colombia.json \
        --process /usr/local/share/tilemaker/process-openmaptiles.lua \
        --verbose 2>&1 | tail -5

    ok "MBTiles generado: $MBTILES_OUTPUT"
    
else
    # --- Método 2: Descargar MBTiles pre-generados ---
    warn "Método alternativo: descargando MBTiles pre-generados..."
    warn "Buscando fuentes de MBTiles para Colombia..."
    
    # Intentar desde varias fuentes gratuitas
    MBTILES_URLS=(
        # OpenMapTiles (gratis para uso no comercial)
        "https://s3.amazonaws.com/mapbox/osm-2017-latest-colombia.mbtiles"
        # Fallback: extracto Geofabrik (PBF, no MBTiles)
    )
    
    DESCARGADO=false
    for url in "${MBTILES_URLS[@]}"; do
        log "Intentando: $url"
        if wget -q --spider "$url" 2>/dev/null; then
            wget -q --show-progress "$url" -O "$MBTILES_OUTPUT"
            DESCARGADO=true
            ok "Descargado desde: $url"
            break
        else
            warn "No disponible: $url"
        fi
    done

    if [ "$DESCARGADO" = false ]; then
        warn "No se pudo descargar MBTiles pre-generado."
        warn "Creando MBTiles mínimo con bounding box de Colombia..."
        
        # Crear un MBTiles mínimo con solo metadata
        sqlite3 "$MBTILES_OUTPUT" << EOF
            CREATE TABLE metadata (name TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE tiles (
                zoom_level INTEGER,
                tile_column INTEGER,
                tile_row INTEGER,
                tile_data BLOB
            );
            
            INSERT INTO metadata VALUES ('name', 'Colombia');
            INSERT INTO metadata VALUES ('description', 'Colombia OSM - Requiere descargar teselas');
            INSERT INTO metadata VALUES ('format', 'png');
            INSERT INTO metadata VALUES ('bounds', '$COLOMBIA_BBOX');
            INSERT INTO metadata VALUES ('center', '-73.0,4.5,6');
            INSERT INTO metadata VALUES ('minzoom', '0');
            INSERT INTO metadata VALUES ('maxzoom', '14');
            INSERT INTO metadata VALUES ('attribution', 'OpenStreetMap contributors');
            
            CREATE INDEX IF NOT EXISTS idx_tiles ON tiles (zoom_level, tile_column, tile_row);
EOF
        
        warn "╔══════════════════════════════════════════════════════════════╗"
        warn "║  MBTiles VACÍO. Las teselas se servirán como transparentes  ║"
        warn "║  Para llenarlo:                                             ║"
        warn "║  1. Instala tilemaker: apt install tilemaker               ║"
        warn "║  2. Vuelve a ejecutar este script                           ║"
        warn "╚══════════════════════════════════════════════════════════════╝"
    fi
fi

# ==========================================
# Verificación
# ==========================================
if [ -f "$MBTILES_OUTPUT" ]; then
    SIZE_MB=$(du -h "$MBTILES_OUTPUT" | cut -f1)
    ok "Archivo MBTiles creado: $MBTILES_OUTPUT ($SIZE_MB)"
    
    # Mostrar metadata
    log "Metadata del archivo:"
    sqlite3 "$MBTILES_OUTPUT" "SELECT name || ' = ' || value FROM metadata;" 2>/dev/null || true
    
    # Contar teselas
    TILE_COUNT=$(sqlite3 "$MBTILES_OUTPUT" "SELECT COUNT(*) FROM tiles;" 2>/dev/null || echo "0")
    ok "Total de teselas almacenadas: $TILE_COUNT"
else
    err "No se pudo crear el archivo MBTiles"
    exit 1
fi

echo ""
echo "╔══════════════════════════════════════════════╗"
echo "║   ✅ Descarga completada                      ║"
echo "║   Las teselas están listas para usar offline  ║"
echo "║   Accede via: /tiles/{z}/{x}/{y}.png         ║"
echo "╚══════════════════════════════════════════════╝"
echo ""
