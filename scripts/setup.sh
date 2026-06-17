#!/usr/bin/env bash
# ============================================================
# setup.sh — Instalación completa de QGIS Geo Server
# ============================================================
# Este script configura todo el entorno geoespacial:
# 1. Verifica requisitos del sistema
# 2. Construye y levanta los contenedores Docker
# 3. Descarga datos offline (OSM + Clima)
# 4. Verifica que todo funcione correctamente
# ============================================================
# Uso: bash setup.sh
# ============================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

VERDE='\033[0;32m'
AMARILLO='\033[1;33m'
ROJO='\033[0;31m'
AZUL='\033[0;34m'
BLANCO='\033[1;37m'
NC='\033[0m'

log()   { echo -e "${AZUL}[$(date +%H:%M:%S)]${NC} $1"; }
ok()    { echo -e "${VERDE}✓${NC} $1"; }
warn()  { echo -e "${AMARILLO}⚠${NC} $1"; }
err()   { echo -e "${ROJO}✗${NC} $1"; }
header(){ echo -e "\n${BLANCO}═══ $1 ═══${NC}\n"; }

# ==========================================
# Encabezado
# ==========================================
echo ""
echo "${BLANCO}╔═══════════════════════════════════════════════════════╗${NC}"
echo "${BLANCO}║     🗺️  QGIS Geo Server — Colombia                   ║${NC}"
echo "${BLANCO}║     Instalación automatizada                         ║${NC}"
echo "${BLANCO}╚═══════════════════════════════════════════════════════╝${NC}"
echo ""

cd "$PROJECT_DIR"

# ==========================================
# Paso 1: Verificar requisitos
# ==========================================
header "Paso 1/6: Verificando requisitos del sistema"

REQUISITOS_CUMPLIDOS=true

# Docker
if command -v docker &>/dev/null; then
    DOCKER_VER=$(docker --version)
    ok "Docker: $DOCKER_VER"
else
    err "Docker no instalado"
    REQUISITOS_CUMPLIDOS=false
fi

# Docker Compose
if docker compose version &>/dev/null; then
    COMPOSE_VER=$(docker compose version)
    ok "Docker Compose: $COMPOSE_VER"
elif command -v docker-compose &>/dev/null; then
    COMPOSE_VER=$(docker-compose --version)
    ok "Docker Compose: $COMPOSE_VER"
else
    err "Docker Compose no instalado"
    REQUISITOS_CUMPLIDOS=false
fi

# Git (opcional)
if command -v git &>/dev/null; then
    ok "Git: $(git --version)"
fi

if [ "$REQUISITOS_CUMPLIDOS" = false ]; then
    err "Requisitos mínimos no cumplidos. Instala Docker y Docker Compose."
    exit 1
fi

# Verificar que el puerto 5433 esté libre
if ss -tlnp | grep -q ":5433 "; then
    warn "Puerto 5433 ocupado. PostGIS no podrá usar ese puerto."
    warn "Revisa docker-compose.yml y cambia el puerto si es necesario."
fi

# Verificar puerto 8081 (QGIS Server)
if ss -tlnp | grep -q ":8081 "; then
    warn "Puerto 8081 ocupado. QGIS Server no podrá usar ese puerto."
fi

# Verificar puerto 8088 (Nginx)
if ss -tlnp | grep -q ":8088 "; then
    warn "Puerto 8088 ocupado. Nginx no podrá usar ese puerto."
fi

# Verificar puerto 8000 (Geo API)
if ss -tlnp | grep -q ":8000 "; then
    warn "Puerto 8000 ocupado. Geo API no podrá usar ese puerto."
fi

# ==========================================
# Paso 2: Configurar variables de entorno
# ==========================================
header "Paso 2/6: Configurando variables de entorno"

if [ ! -f ".env" ]; then
    warn "Archivo .env no encontrado. Creando desde plantilla..."
    cat > .env << 'EOF'
# ============================================================
# QGIS Server + PostGIS — Variables de Entorno
# ============================================================
POSTGRES_DB=qgis_geo
POSTGRES_USER=qgis_user
POSTGRES_PASSWORD=Qqis_G30_S3cur3_2026!
POSTGRES_HOST=postgis
POSTGRES_PORT=5432
QGIS_SERVER_LOG_LEVEL=0
QGIS_SERVER_PARALLEL_RENDERING=true
QGIS_SERVER_CACHE_SIZE=52428800
NGINX_PORT=8088
TZ=America/Bogota
OPENWEATHERMAP_API_KEY=tu_api_key_aqui
COLOMBIA_BBOX=-79.0,-4.0,-67.0,13.0
EOF
    ok ".env creado con valores por defecto"
else
    ok ".env ya existe"
fi

# Solicitar API key de OpenWeatherMap si no está configurada
if grep -q "tu_api_key_aqui" .env; then
    warn "⚠️  OpenWeatherMap API key no configurada."
    warn "   El clima en tiempo real NO estará disponible."
    warn "   Regístrate gratis: https://home.openweathermap.org/users/sign_up"
    warn "   Luego edita .env y cambia OPENWEATHERMAP_API_KEY"
fi

# ==========================================
# Paso 3: Construir y levantar contenedores
# ==========================================
header "Paso 3/6: Construyendo y levantando contenedores Docker"

log "Deteniendo contenedores existentes (si los hay)..."
docker compose down 2>/dev/null || true

log "Construyendo imágenes (especialmente geo-api)..."
docker compose build geo-api 2>&1 | tail -5

log "Iniciando servicios..."
docker compose up -d 2>&1 | tail -10

# Esperar a que PostGIS esté listo
log "Esperando a que PostGIS esté saludable..."
for i in $(seq 1 30); do
    if docker compose exec -T postgis pg_isready -U qgis_user -d qgis_geo &>/dev/null; then
        ok "PostGIS listo"
        break
    fi
    if [ "$i" -eq 30 ]; then
        err "PostGIS no respondió después de 30 segundos"
        docker compose logs postgis --tail 20
        exit 1
    fi
    sleep 2
done

# Verificar que todos los servicios estén arriba
log "Verificando servicios..."
sleep 5
docker compose ps

# ==========================================
# Paso 4: Verificar extensión PostGIS
# ==========================================
header "Paso 4/6: Verificando extensiones PostGIS"

if docker compose exec -T postgis psql -U qgis_user -d qgis_geo \
    -c "SELECT PostGIS_Full_Version();" 2>/dev/null | grep -q "POSTGIS="; then
    ok "PostGIS funcionando correctamente"
else
    warn "PostGIS parece no estar completamente instalado"
    docker compose exec -T postgis psql -U qgis_user -d qgis_geo \
        -c "CREATE EXTENSION IF NOT EXISTS postgis;" 2>/dev/null || true
fi

# Verificar esquema geo
docker compose exec -T postgis psql -U qgis_user -d qgis_geo \
    -c "\dn geo" 2>/dev/null | grep -q "geo" && {
    ok "Esquema 'geo' creado"
} || {
    warn "Ejecutando scripts de inicialización..."
    # Los scripts en init/ se ejecutan automáticamente al primer inicio
}

# ==========================================
# Paso 5: Descargar datos offline (opcional)
# ==========================================
header "Paso 5/6: Datos offline (opcional)"

DESCARGAR_DATOS="no"
if [ -t 0 ]; then
    # Si hay terminal interactiva, preguntar
    read -r -p "¿Descargar datos offline ahora? (s/N): " DESCARGAR_DATOS
fi

if [ "$DESCARGAR_DATOS" = "s" ] || [ "$DESCARGAR_DATOS" = "S" ]; then
    log "Descargando teselas OSM de Colombia..."
    bash scripts/download-osm-tiles.sh
    
    log "Descargando datos climáticos WorldClim..."
    bash scripts/download-climate.sh
else
    warn "Omitiendo descarga de datos offline."
    warn "Para descargar después:"
    warn "  bash scripts/download-osm-tiles.sh"
    warn "  bash scripts/download-climate.sh"
fi

# ==========================================
# Paso 6/6: Verificación final — vía Nginx (proxy único)
# ==========================================
header "Paso 6/6: Verificación final"

echo ""
echo "Probando endpoints vía Nginx (puerto ${NGINX_PORT:-8088})..."

NGINX_URL="http://localhost:${NGINX_PORT:-8088}"

# Test 1: Health check
log "1. Health → ${NGINX_URL}/health"
if curl -sf "${NGINX_URL}/health" 2>/dev/null | python3 -c "import sys,json; d=json.load(sys.stdin); print('OK' if d.get('status')=='online' else 'WARN')" 2>/dev/null; then
    ok "API Geo saludable ✅"
else
    # Fallback: probar directo
    if curl -sf http://localhost:8000/health 2>/dev/null; then
        ok "API Geo saludable (directo) ✅"
    else
        warn "Health check falló — revisa: docker compose logs geo-api"
    fi
fi

# Test 2: QGIS Server WMS
log "2. QGIS WMS → ${NGINX_URL}/qgis/?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetCapabilities"
QGIS_RESP=$(curl -sf "${NGINX_URL}/qgis/?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetCapabilities" 2>/dev/null || true)
if echo "$QGIS_RESP" | head -1 | grep -qi "WMS_Capabilities"; then
    ok "QGIS WMS respondiendo con proyecto ✅"
elif echo "$QGIS_RESP" | grep -qi "ServiceException"; then
    ok "QGIS WMS activo (puede requerir ajuste fino) ⚠️"
else
    warn "QGIS WMS no respondió — verifica proyecto .qgs en qgis-server/projects/"
fi

# Test 3: Página inicio
log "3. Inicio → ${NGINX_URL}/"
if curl -sf "${NGINX_URL}/" 2>/dev/null | grep -qi "qgis\|geo\|api"; then
    ok "Página de inicio OK ✅"
elif curl -sf -o /dev/null -w "%{http_code}" "${NGINX_URL}/" 2>/dev/null | grep -q "200"; then
    ok "Inicio responde HTTP 200 ✅"
else
    warn "Inicio no respondió"
fi

# Test 4: Georreferencia (Bogotá)
log "4. Georreferencia → ${NGINX_URL}/api/georeference/?lat=4.711&lon=-74.072"
GEO_RESP=$(curl -sf "${NGINX_URL}/api/georeference/?lat=4.711&lon=-74.072" 2>/dev/null || true)
if echo "$GEO_RESP" | python3 -c "import sys,json; d=json.load(sys.stdin); print('OK' if d.get('utm') else 'FAIL')" 2>/dev/null; then
    ok "Georreferencia funcionando ✅"
else
    warn "Georreferencia falló"
fi

# Test 5: Documentación
log "5. Documentación → ${NGINX_URL}/docs"
if curl -sf "${NGINX_URL}/docs" 2>/dev/null | grep -qi "swagger\|openapi\|fastapi"; then
    ok "Documentación API disponible ✅"
else
    warn "Documentación no disponible"
fi

# Test 6: Clima offline (Bogotá)
log "6. Clima histórico → ${NGINX_URL}/api/climate/historico?lat=4.711&lon=-74.072"
CLIMA_RESP=$(curl -sf "${NGINX_URL}/api/climate/historico?lat=4.711&lon=-74.072" 2>/dev/null || true)
if echo "$CLIMA_RESP" | python3 -c "import sys,json; d=json.load(sys.stdin); print('OK' if any(k in d for k in ['temperatura','temperatura_media','temp']) else 'FAIL')" 2>/dev/null; then
    ok "Clima offline disponible ✅"
else
    warn "Clima offline falló — revisa datos en climate-data/"
fi

# Test 7: Teselas OSM (Bogotá z6)
log "7. Teselas OSM → ${NGINX_URL}/api/maps/tesela/6/18/31"
TILE_INFO=$(curl -sf -o /dev/null -w "HTTP %{http_code}, %{size_download} bytes" "${NGINX_URL}/api/maps/tesela/6/18/31" 2>/dev/null || true)
if echo "$TILE_INFO" | grep -q "200"; then
    ok "Teselas OSM funcionando (${TILE_INFO}) ✅"
else
    warn "Teselas OSM fallaron (${TILE_INFO})"
fi

# ==========================================
# Resumen final
# ==========================================
echo ""
echo "${BLANCO}╔══════════════════════════════════════════════════════════════╗${NC}"
echo "${BLANCO}║     ✅ INSTALACIÓN COMPLETADA                               ║${NC}"
echo "${BLANCO}╚══════════════════════════════════════════════════════════════╝${NC}"
echo ""
echo "  📍  Directorio:      ${PROJECT_DIR}"
echo ""
echo "  🌐  Punto único de entrada — Nginx:"
echo "      http://localhost:${NGINX_PORT:-8088}/"
echo ""
echo "      ┌──────────────────────────────────────┬──────────────────────┐"
echo "      │ Ruta                                 │ Proxy hacia          │"
echo "      ├──────────────────────────────────────┼──────────────────────┤"
echo "      │ /docs                                │ Geo API /docs        │"
echo "      │ /health                              │ Geo API /health      │"
echo "      │ /api/*                               │ Geo API (FastAPI)    │"
echo "      │ /qgis/*                              │ QGIS Server (WMS)    │"
echo "      │ /tiles/*                             │ Teselas estáticas    │"
echo "      │ /                                    │ Página de inicio     │"
echo "      └──────────────────────────────────────┴──────────────────────┘"
echo ""
echo "  🗄️  PostGIS (acceso externo):  localhost:5433"
echo ""
echo "  📡  Endpoints de la API (vía Nginx):"
echo "      GET  /api/georeference/?lat=X&lon=X     (UTM, MGRS, zona horaria)"
echo "      POST /api/georeference/guardar           (guardar punto)"
echo "      GET  /api/georeference/cercanos          (puntos cercanos)"
echo "      GET  /api/climate/actual?lat=X&lon=X     (tiempo real / offline)"
echo "      GET  /api/climate/historico?lat=X&lon=X  (WorldClim offline)"
echo "      GET  /api/climate/resumen?lat=X&lon=X    (combinado)"
echo "      GET  /api/maps/capas                     (listar MBTiles)"
echo "      GET  /api/maps/tesela/{z}/{x}/{y}        (vector tiles OSM)"
echo "      POST /api/photos/subir                   (subir foto geotaggeada)"
echo "      GET  /api/photos/{punto_id}              (fotos de un punto)"
echo ""
if grep -q "tu_api_key_aqui" .env 2>/dev/null; then
    echo "  ⚠️   OpenWeatherMap NO configurado → clima actual no disponible"
    echo "      Edita .env con tu API key: nano ${PROJECT_DIR}/.env"
    echo "      Luego reinicia: docker compose restart geo-api"
fi
echo ""
echo "  🚀  Comandos útiles:"
echo "      docker compose logs -f      → Ver logs en tiempo real"
echo "      docker compose ps           → Estado de contenedores"
echo "      bash scripts/backup-postgis.sh → Backup de la BD"
echo "      docker compose restart geo-api → Reiniciar API"
echo "      docker compose restart qgis-server → Reiniciar QGIS Server"
echo "      docker compose ps          → Estado de servicios"
echo "      docker compose down        → Detener todo"
echo "      docker compose up -d       → Iniciar todo"
echo "      bash scripts/download-osm-tiles.sh   → Descargar mapas offline"
echo "      bash scripts/download-climate.sh     → Descargar clima offline"
echo ""
