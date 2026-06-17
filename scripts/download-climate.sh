#!/usr/bin/env bash
# ============================================================
# download-climate.sh — Descargar datos climáticos offline
# ============================================================
# Descarga datos climáticos históricos de WorldClim v2.1
# para Colombia. Formato GeoTIFF para usar con QGIS y la API.
# ============================================================
# Fuente: https://www.worldclim.org/data/worldclim21.html
# Datos: Temperatura, precipitación, bioclimáticos
# Resolución: 30 segundos (~1km²)
# ============================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
CLIMATE_DIR="${PROJECT_DIR}/climate-data/historical/colombia"
TEMP_DIR="/tmp/climate-download-$$"

VERDE='\033[0;32m'
AMARILLO='\033[1;33m'
ROJO='\033[0;31m'
AZUL='\033[0;34m'
NC='\033[0m'

log() { echo -e "${AZUL}[$(date +%H:%M:%S)]${NC} $1"; }
ok()  { echo -e "${VERDE}✓${NC} $1"; }
warn(){ echo -e "${AMARILLO}⚠${NC} $1"; }
err() { echo -e "${ROJO}✗${NC} $1"; }

cleanup() { rm -rf "$TEMP_DIR"; }
trap cleanup EXIT

mkdir -p "$CLIMATE_DIR" "$TEMP_DIR"
cd "$TEMP_DIR"

echo ""
echo "╔══════════════════════════════════════════════╗"
echo "║   🌡️  Descarga de Datos Climáticos — Colombia ║"
echo "║   WorldClim v2.1 (1970-2000)                 ║"
echo "╚══════════════════════════════════════════════╝"
echo ""

# Verificar herramientas
for tool in wget gdalinfo; do
    if ! command -v "$tool" &>/dev/null; then
        err "Se necesita '$tool'. Verifica que GDAL esté instalado."
        exit 1
    fi
done

# ==========================================
# Configuración de descarga
# ==========================================

WORLDCLIM_BASE="https://geodata.ucdavis.edu/climate/worldclim/2_1/base"
COLOMBIA_BBOX="${COLOMBIA_BBOX:--79.0 -4.0 -67.0 13.0}"

# Variables a descargar
# tmin = temperatura mínima, tmax = temperatura máxima, tavg = temperatura promedio
# prec = precipitación
# bioclim = variables bioclimáticas (19 variables)
VARIABLES=("tmin" "tmax" "tavg" "prec")

# Resolución: 30s (~1km), 2.5m (~5km), 5m (~10km), 10m (~20km)
RESOLUCION="30s"

# ==========================================
# Paso 1: Descargar datos WorldClim globales
# ==========================================
log "Paso 1/3: Descargando datos globales WorldClim v2.1..."

for var in "${VARIABLES[@]}"; do
    ZIP_FILE="${var}.zip"
    
    if [ -f "$ZIP_FILE" ]; then
        ok "Archivo $ZIP_FILE ya existe, saltando"
    else
        log "Descargando $var (10m de resolución)..."
        wget -q --show-progress "${WORLDCLIM_BASE}/wc2.1_10m_${var}.zip" -O "$ZIP_FILE" || {
            warn "No se pudo descargar $var. Continuando con otras variables..."
            continue
        }
        ok "Descargado: $ZIP_FILE"
    fi

    # Extraer
    log "Extrayendo $var..."
    unzip -q -o "$ZIP_FILE" -d "${TEMP_DIR}/worldclim_${var}" 2>/dev/null || true
    
    # Buscar archivos GeoTIFF
    TIFF_FILES=$(find "${TEMP_DIR}/worldclim_${var}" -name "*.tif" 2>/dev/null | head -20)
    TIFF_COUNT=$(echo "$TIFF_FILES" | wc -l)
    ok "Extraídos $TIFF_COUNT archivos GeoTIFF para $var"
done

# ==========================================
# Paso 2: Recortar a Colombia (bounding box)
# ==========================================
log "Paso 2/3: Recortando datos al área de Colombia..."

for var in "${VARIABLES[@]}"; do
    VAR_DIR="${TEMP_DIR}/worldclim_${var}"
    if [ ! -d "$VAR_DIR" ]; then
        warn "Directorio no encontrado para $var, saltando..."
        continue
    fi

    # Procesar cada mes (01-12) para variables mensuales
    for tif in "$VAR_DIR"/*.tif; do
        [ -f "$tif" ] || continue
        BASENAME=$(basename "$tif" .tif)
        OUTPUT="${CLIMATE_DIR}/${BASENAME}_colombia.tif"
        
        if [ -f "$OUTPUT" ]; then
            ok "Ya existe: $BASENAME"
            continue
        fi

        log "Recortando $BASENAME a Colombia..."
        gdal_translate -q \
            -projwin -79 13 -67 -4 \
            -co "COMPRESS=DEFLATE" \
            -co "TILED=YES" \
            "$tif" "$OUTPUT" 2>/dev/null && {
            ok "Recortado: $BASENAME → Colombia"
        } || {
            warn "Error al recortar $BASENAME"
        }
    done
done

# ==========================================
# Paso 3: Generar mosaicos y resúmenes
# ==========================================
log "Paso 3/3: Generando archivos de resumen..."

# Generar un resumen en JSON
SUMMARY_FILE="${CLIMATE_DIR}/resumen_colombia.json"
cat > "$SUMMARY_FILE" << EOF
{
    "fuente": "WorldClim v2.1",
    "url": "https://worldclim.org/",
    "periodo": "1970-2000",
    "resolucion": "10 minutos (~18.5km²)",
    "area": "Colombia",
    "bbox": "$COLOMBIA_BBOX",
    "variables": ["tmin", "tmax", "tavg", "prec"],
    "archivos_generados": [
EOF

# Listar archivos generados
FIRST=true
for f in "$CLIMATE_DIR"/*.tif; do
    [ -f "$f" ] || continue
    BASENAME=$(basename "$f")
    SIZE=$(du -h "$f" | cut -f1)
    
    if [ "$FIRST" = true ]; then
        FIRST=false
    else
        echo "," >> "$SUMMARY_FILE"
    fi
    echo "        {\"archivo\": \"$BASENAME\", \"tamaño\": \"$SIZE\"}" >> "$SUMMARY_FILE"
done

cat >> "$SUMMARY_FILE" << EOF
    ],
    "descripcion": "Datos climáticos históricos para Colombia. Funcionan sin conexión a internet."
}
EOF

ok "Resumen generado: $SUMMARY_FILE"

# ==========================================
# Verificación final
# ==========================================
echo ""
log "Verificando datos descargados..."

ARCHIVOS=$(find "$CLIMATE_DIR" -name "*.tif" | wc -l)
TOTAL_SIZE=$(du -sh "$CLIMATE_DIR" | cut -f1)

if [ "$ARCHIVOS" -gt 0 ]; then
    ok "✅ Descarga completada: $ARCHIVOS archivos GeoTIFF ($TOTAL_SIZE)"
    echo ""
    echo "Archivos disponibles:"
    ls -lh "$CLIMATE_DIR"/*.tif 2>/dev/null | head -10
    echo "..."
    
    echo ""
    echo "╔══════════════════════════════════════════════╗"
    echo "║   ✅ Datos climáticos listos para uso offline ║"
    echo "║   Integrados via: /api/climate/historico     ║"
    echo "╚══════════════════════════════════════════════╝"
else
    err "No se descargaron archivos GeoTIFF."
    warn "Posibles causas:"
    warn "  - Sin conexión a internet"
    warn "  - El servidor WorldClim no responde"
    warn "  - Los archivos ya existen en $CLIMATE_DIR"
fi

echo ""
