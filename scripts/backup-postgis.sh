#!/usr/bin/env bash
# ============================================================
# backup-postgis.sh — Backup de la base de datos PostGIS
# ============================================================
# Uso: bash scripts/backup-postgis.sh [output-dir]
# Por defecto guarda en: ./backups/
# ============================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
BACKUP_DIR="${1:-${PROJECT_DIR}/backups}"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="${BACKUP_DIR}/qgis_geo_${TIMESTAMP}.dump"

VERDE='\033[0;32m'
AZUL='\033[0;34m'
ROJO='\033[0;31m'
NC='\033[0m'

log() { echo -e "${AZUL}[$(date +%H:%M:%S)]${NC} $1"; }
ok()  { echo -e "${VERDE}✓${NC} $1"; }
err() { echo -e "${ROJO}✗${NC} $1"; }

mkdir -p "$BACKUP_DIR"

log "Iniciando backup de PostGIS..."

# Cargar variables del .env
set -a
source "${PROJECT_DIR}/.env" 2>/dev/null || true
set +a

# Verificar que el contenedor postgis esté corriendo
if ! docker compose exec -T postgis pg_isready -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" &>/dev/null; then
    err "PostGIS no está disponible. ¿Están los contenedores corriendo?"
    err "Ejecuta: docker compose up -d"
    exit 1
fi

# Hacer el dump desde el contenedor
log "Realizando pg_dump (formato custom)..."
if docker compose exec -T postgis pg_dump \
    -U "${POSTGRES_USER}" \
    -d "${POSTGRES_DB}" \
    -F c \
    -v \
    -f "/tmp/qgis_geo_backup.dump" 2>&1; then

    # Copiar el backup al host
    docker compose cp "postgis:/tmp/qgis_geo_backup.dump" "$BACKUP_FILE"
    docker compose exec -T postgis rm -f /tmp/qgis_geo_backup.dump

    # Comprimir
    gzip -f "$BACKUP_FILE"
    FINAL_FILE="${BACKUP_FILE}.gz"

    # Tamaño
    SIZE=$(du -h "$FINAL_FILE" | cut -f1)
    ok "Backup creado: ${FINAL_FILE} (${SIZE})"
else
    err "Error durante el backup"
    docker compose exec -T postgis rm -f /tmp/qgis_geo_backup.dump 2>/dev/null || true
    exit 1
fi

# Limpiar backups antiguos (>30 días)
find "$BACKUP_DIR" -name "qgis_geo_*.dump.gz" -mtime +30 -delete
ok "Backups antiguos (>30 días) eliminados"

echo ""
ok "Backup completado exitosamente"
