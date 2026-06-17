-- ============================================================
-- PostGIS — Esquema Base para Datos Geoespaciales
-- ============================================================
-- Crea las tablas y esquemas base para el proyecto
-- de georreferenciación, clima y fotografía
-- ============================================================

-- Esquema para datos del proyecto
CREATE SCHEMA IF NOT EXISTS geo;

-- ------------------------
-- Tabla: Puntos georreferenciados (fotos, waypoints, etc.)
-- ------------------------
CREATE TABLE IF NOT EXISTS geo.puntos (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    nombre          VARCHAR(255),
    descripcion     TEXT,
    ubicacion       GEOMETRY(PointZ, 4326) NOT NULL,  -- PointZ incluye altitud
    altitud         DOUBLE PRECISION,
    precision_gps   DOUBLE PRECISION,  -- metros
    heading         DOUBLE PRECISION,  -- dirección de la brújula (grados)
    timestamp_captura TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    timestamp_registro TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    foto_path       TEXT,             -- ruta a la imagen local
    foto_metadata   JSONB,            -- metadatos EXIF de la foto
    fuente          VARCHAR(50) DEFAULT 'mobile_app',
    usuario_id      VARCHAR(100),
    tags            TEXT[],
    activo          BOOLEAN DEFAULT TRUE
);

-- Índice espacial
CREATE INDEX IF NOT EXISTS idx_puntos_ubicacion
    ON geo.puntos USING GIST (ubicacion);

-- Índice por timestamp
CREATE INDEX IF NOT EXISTS idx_puntos_timestamp
    ON geo.puntos (timestamp_captura DESC);

-- ------------------------
-- Tabla: Datos climáticos por ubicación
-- ------------------------
CREATE TABLE IF NOT EXISTS geo.clima_registros (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    punto_id        UUID REFERENCES geo.puntos(id) ON DELETE CASCADE,
    ubicacion       GEOMETRY(Point, 4326) NOT NULL,
    timestamp_dato  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    fuente          VARCHAR(50),  -- 'openweathermap', 'worldclim', 'estacion_local'
    temperatura     DOUBLE PRECISION,  -- °C
    sensacion_termica DOUBLE PRECISION, -- °C
    humedad         DOUBLE PRECISION,  -- %
    presion         DOUBLE PRECISION,  -- hPa
    velocidad_viento DOUBLE PRECISION, -- m/s
    direccion_viento DOUBLE PRECISION, -- grados
    precipitacion   DOUBLE PRECISION,  -- mm (última hora)
    nubosidad       DOUBLE PRECISION,  -- %
    visibilidad     DOUBLE PRECISION,  -- metros
    clima_descripcion VARCHAR(255),
    clima_icono     VARCHAR(10),
    datos_raw       JSONB,            -- respuesta completa de la API
    marco_muestreo  VARCHAR(20) DEFAULT 'puntual'  -- puntual, historico, promedio
);

CREATE INDEX IF NOT EXISTS idx_clima_ubicacion
    ON geo.clima_registros USING GIST (ubicacion);

CREATE INDEX IF NOT EXISTS idx_clima_timestamp
    ON geo.clima_registros (timestamp_dato DESC);

-- ------------------------
-- Tabla: Sesiones de campo (agrupación de puntos)
-- ------------------------
CREATE TABLE IF NOT EXISTS geo.sesiones (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    nombre          VARCHAR(255) NOT NULL,
    descripcion     TEXT,
    fecha_inicio    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    fecha_fin       TIMESTAMPTZ,
    area_estudio    GEOMETRY(Polygon, 4326),  -- polígono del área
    centroide       GEOMETRY(Point, 4326),
    usuario_id      VARCHAR(100),
    metadata        JSONB,
    activo          BOOLEAN DEFAULT TRUE
);

CREATE INDEX IF NOT EXISTS idx_sesiones_area
    ON geo.sesiones USING GIST (area_estudio);

-- ------------------------
-- Tabla: Puntos ↔ Sesiones (relación M:N)
-- ------------------------
CREATE TABLE IF NOT EXISTS geo.sesion_puntos (
    sesion_id       UUID REFERENCES geo.sesiones(id) ON DELETE CASCADE,
    punto_id        UUID REFERENCES geo.puntos(id) ON DELETE CASCADE,
    timestamp_asociacion TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (sesion_id, punto_id)
);

-- ------------------------
-- Tabla: Capas offline (para sincronización móvil)
-- ------------------------
CREATE TABLE IF NOT EXISTS geo.capas_offline (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    nombre          VARCHAR(255) NOT NULL,
    tipo            VARCHAR(50) NOT NULL,  -- 'mbtiles', 'geojson', 'gpkg', 'tiff'
    archivo_path    TEXT NOT NULL,
    bbox            GEOMETRY(Polygon, 4326),  -- bounding box de la capa
    zoom_min        INTEGER DEFAULT 0,
    zoom_max        INTEGER DEFAULT 14,
    tamaño_mb       DOUBLE PRECISION,
    hash_sha256     VARCHAR(64),
    fecha_descarga  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    version         INTEGER DEFAULT 1,
    metadata        JSONB,
    activo          BOOLEAN DEFAULT TRUE
);

CREATE INDEX IF NOT EXISTS idx_capas_bbox
    ON geo.capas_offline USING GIST (bbox);

-- ------------------------
-- Función: Obtener clima en un punto (query rápida)
-- ------------------------
CREATE OR REPLACE FUNCTION geo.clima_en_punto(
    p_lat DOUBLE PRECISION,
    p_lon DOUBLE PRECISION,
    p_radio_km DOUBLE PRECISION DEFAULT 1.0
)
RETURNS TABLE(
    temperatura DOUBLE PRECISION,
    humedad DOUBLE PRECISION,
    presion DOUBLE PRECISION,
    precipitacion DOUBLE PRECISION,
    fuente VARCHAR(50),
    timestamp_dato TIMESTAMPTZ,
    distancia_m DOUBLE PRECISION
)
LANGUAGE SQL STABLE
AS $$
    SELECT
        temperatura,
        humedad,
        presion,
        precipitacion,
        fuente,
        timestamp_dato,
        ST_Distance(ubicacion::geography, ST_SetSRID(ST_MakePoint(p_lon, p_lat), 4326)::geography) AS distancia_m
    FROM geo.clima_registros
    WHERE ST_DWithin(
        ubicacion::geography,
        ST_SetSRID(ST_MakePoint(p_lon, p_lat), 4326)::geography,
        p_radio_km * 1000
    )
    ORDER BY timestamp_dato DESC
    LIMIT 1;
$$;

-- ------------------------
-- Función: Puntos cercanos a una ubicación
-- ------------------------
CREATE OR REPLACE FUNCTION geo.puntos_cercanos(
    p_lat DOUBLE PRECISION,
    p_lon DOUBLE PRECISION,
    p_radio_km DOUBLE PRECISION DEFAULT 5.0
)
RETURNS TABLE(
    id UUID,
    nombre VARCHAR(255),
    descripcion TEXT,
    latitud DOUBLE PRECISION,
    longitud DOUBLE PRECISION,
    altitud DOUBLE PRECISION,
    distancia_m DOUBLE PRECISION,
    timestamp_captura TIMESTAMPTZ
)
LANGUAGE SQL STABLE
AS $$
    SELECT
        p.id,
        p.nombre,
        p.descripcion,
        ST_Y(p.ubicacion::geometry) AS latitud,
        ST_X(p.ubicacion::geometry) AS longitud,
        p.altitud,
        ST_Distance(p.ubicacion::geography, ST_SetSRID(ST_MakePoint(p_lon, p_lat), 4326)::geography) AS distancia_m,
        p.timestamp_captura
    FROM geo.puntos p
    WHERE ST_DWithin(
        p.ubicacion::geography,
        ST_SetSRID(ST_MakePoint(p_lon, p_lat), 4326)::geography,
        p_radio_km * 1000
    )
    AND p.activo = TRUE
    ORDER BY distancia_m ASC;
$$;

-- Nota informativa
DO $$
BEGIN
    RAISE NOTICE 'Esquema geo creado correctamente. PostGIS listo para georreferenciación y clima.';
END $$;
