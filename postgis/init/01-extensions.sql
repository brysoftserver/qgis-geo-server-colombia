-- ============================================================
-- PostGIS — Extensiones Espaciales
-- ============================================================
-- Este script se ejecuta automáticamente al iniciar PostGIS
-- por primera vez (docker-entrypoint-initdb.d)
-- ============================================================

-- Extensión geoespacial principal
CREATE EXTENSION IF NOT EXISTS postgis;

-- Extensión para datos raster (SAT, DEM, clima)
CREATE EXTENSION IF NOT EXISTS postgis_raster;

-- Extensión para geocodificación inversa
CREATE EXTENSION IF NOT EXISTS postgis_topology;

-- Extensión para funciones avanzadas de red
CREATE EXTENSION IF NOT EXISTS pgrouting;

-- Extensión para cálculos con elipsoides
CREATE EXTENSION IF NOT EXISTS postgis_sfcgal;

-- Extensión para UUIDs
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- Extensión para fuzzy string matching (búsquedas)
CREATE EXTENSION IF NOT EXISTS fuzzystrmatch;

-- Verificar versión de PostGIS
SELECT PostGIS_Full_Version();
