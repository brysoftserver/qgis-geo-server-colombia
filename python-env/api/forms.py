# ============================================================
# Geo API — Formularios de Terreno
# ============================================================
# Endpoint para guardar formularios de terreno completos
# (GEODAILY) en PostGIS, incluyendo datos del técnico,
# beneficiario, actividad, coordenadas, fotos y firmas.
# ============================================================

import os
import json
import math
from typing import Optional
from datetime import datetime
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
import sqlalchemy
from sqlalchemy import text

router = APIRouter()


# ---------------------------------------------------------------------------
# Modelos Pydantic (coinciden con los tipos del frontend)
# ---------------------------------------------------------------------------

class CoordenadasInput(BaseModel):
    latitud: float
    longitud: float
    altitud: Optional[float] = None
    precision_gps: Optional[float] = None
    heading: Optional[float] = None
    timestamp: Optional[str] = None


class FotoGeotagInput(BaseModel):
    id: str
    uri: str
    coordenadas: Optional[CoordenadasInput] = None
    timestamp: str
    metadata: Optional[dict] = None


class FormularioInput(BaseModel):
    id: str
    tipo: str  # 'visita_tecnica' | 'plantacion'
    tecnico: dict
    beneficiario: dict
    actividad: dict
    coordenadas: CoordenadasInput
    georeferencia: Optional[dict] = None
    clima: Optional[dict] = None
    fotos: list[FotoGeotagInput] = []
    firma_beneficiario: Optional[str] = None
    firma_tecnico: Optional[str] = None
    huella_beneficiario: bool = False
    pdf_url: Optional[str] = None
    created_at: str
    updated_at: str


# ---------------------------------------------------------------------------
# Utilidades de base de datos
# ---------------------------------------------------------------------------

def get_db_connection():
    """Obtener conexión a PostGIS."""
    pg_host = os.getenv("POSTGRES_HOST", "postgis")
    pg_port = os.getenv("POSTGRES_PORT", "5432")
    pg_db = os.getenv("POSTGRES_DB", "qgis_geo")
    pg_user = os.getenv("POSTGRES_USER", "qgis_user")
    pg_pass = os.getenv("POSTGRES_PASSWORD", "")

    db_url = f"postgresql://{pg_user}:{pg_pass}@{pg_host}:{pg_port}/{pg_db}"
    engine = sqlalchemy.create_engine(db_url)
    return engine


def _inicializar_tabla(conn):
    """Crear la tabla geo.formularios si no existe."""
    conn.execute(text("""
        CREATE SCHEMA IF NOT EXISTS geo;
    """))
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS geo.formularios (
            id TEXT PRIMARY KEY,
            tipo TEXT NOT NULL,
            tecnico_json TEXT NOT NULL,
            beneficiario_json TEXT NOT NULL,
            actividad_json TEXT NOT NULL,
            ubicacion geometry(Point, 4326) NOT NULL,
            georeferencia_json TEXT,
            clima_json TEXT,
            fotos_json TEXT DEFAULT '[]',
            firma_beneficiario TEXT,
            firma_tecnico TEXT,
            huella_beneficiario BOOLEAN DEFAULT FALSE,
            pdf_url TEXT,
            sincronizado BOOLEAN DEFAULT TRUE,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL
        );
    """))
    conn.commit()


def _calcular_huso_utm(lon: float) -> int:
    return math.floor((lon + 180) / 6) + 1


def _calcular_banda_utm(lat: float) -> str:
    bandas = "CDEFGHJKLMNPQRSTUVWXX"
    idx = min(max(int((lat + 80) / 8), 0), len(bandas) - 1)
    return bandas[idx]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/guardar", status_code=201)
async def guardar_formulario(form: FormularioInput):
    """
    Guardar un formulario de terreno completo en PostGIS.
    
    Recibe todos los datos del formulario (técnico, beneficiario,
    actividad, coordenadas, fotos, firmas) y los almacena en
    la tabla geo.formularios con georreferenciación espacial.
    """
    try:
        engine = get_db_connection()
        with engine.connect() as conn:
            # Crear tabla si no existe
            _inicializar_tabla(conn)

            # Verificar si ya existe (upsert)
            check = conn.execute(
                text("SELECT id FROM geo.formularios WHERE id = :id"),
                {"id": form.id}
            ).fetchone()

            if check:
                # Actualizar registro existente
                query = text("""
                    UPDATE geo.formularios SET
                        tipo = :tipo,
                        tecnico_json = :tecnico_json,
                        beneficiario_json = :beneficiario_json,
                        actividad_json = :actividad_json,
                        ubicacion = ST_SetSRID(ST_MakePoint(:longitud, :latitud), 4326),
                        georeferencia_json = :georeferencia_json,
                        clima_json = :clima_json,
                        fotos_json = :fotos_json,
                        firma_beneficiario = :firma_beneficiario,
                        firma_tecnico = :firma_tecnico,
                        huella_beneficiario = :huella_beneficiario,
                        pdf_url = :pdf_url,
                        sincronizado = TRUE,
                        updated_at = :updated_at
                    WHERE id = :id
                """)
            else:
                # Insertar nuevo registro
                query = text("""
                    INSERT INTO geo.formularios (
                        id, tipo, tecnico_json, beneficiario_json,
                        actividad_json, ubicacion, georeferencia_json,
                        clima_json, fotos_json, firma_beneficiario,
                        firma_tecnico, huella_beneficiario, pdf_url,
                        sincronizado, created_at, updated_at
                    ) VALUES (
                        :id, :tipo, :tecnico_json, :beneficiario_json,
                        :actividad_json,
                        ST_SetSRID(ST_MakePoint(:longitud, :latitud), 4326),
                        :georeferencia_json, :clima_json, :fotos_json,
                        :firma_beneficiario, :firma_tecnico,
                        :huella_beneficiario, :pdf_url,
                        TRUE, :created_at, :updated_at
                    )
                """)

            conn.execute(query, {
                "id": form.id,
                "tipo": form.tipo,
                "tecnico_json": json.dumps(form.tecnico, ensure_ascii=False),
                "beneficiario_json": json.dumps(form.beneficiario, ensure_ascii=False),
                "actividad_json": json.dumps(form.actividad, ensure_ascii=False),
                "latitud": form.coordenadas.latitud,
                "longitud": form.coordenadas.longitud,
                "georeferencia_json": json.dumps(form.georeferencia, ensure_ascii=False) if form.georeferencia else None,
                "clima_json": json.dumps(form.clima, ensure_ascii=False) if form.clima else None,
                "fotos_json": json.dumps([f.model_dump() for f in form.fotos], ensure_ascii=False),
                "firma_beneficiario": form.firma_beneficiario,
                "firma_tecnico": form.firma_tecnico,
                "huella_beneficiario": form.huella_beneficiario,
                "pdf_url": form.pdf_url,
                "created_at": form.created_at,
                "updated_at": form.updated_at,
            })
            conn.commit()

            # Calcular UTM para respuesta informativa
            huso = _calcular_huso_utm(form.coordenadas.longitud)
            banda = _calcular_banda_utm(form.coordenadas.latitud)

            return {
                "estado": "guardado",
                "id": form.id,
                "tipo": form.tipo,
                "ubicacion": {
                    "latitud": round(form.coordenadas.latitud, 6),
                    "longitud": round(form.coordenadas.longitud, 6),
                    "utm": f"{huso}{banda}",
                },
                "mensaje": f"Formulario {form.id} guardado correctamente en PostGIS",
            }

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error al guardar formulario en PostGIS: {str(e)}",
        )


@router.get("/{formulario_id}")
async def obtener_formulario(formulario_id: str):
    """
    Obtener un formulario por su ID desde PostGIS.
    """
    try:
        engine = get_db_connection()
        with engine.connect() as conn:
            query = text("""
                SELECT id, tipo, tecnico_json, beneficiario_json,
                       actividad_json,
                       ST_Y(ubicacion::geometry) as latitud,
                       ST_X(ubicacion::geometry) as longitud,
                       georeferencia_json, clima_json, fotos_json,
                       firma_beneficiario, firma_tecnico,
                       huella_beneficiario, pdf_url, sincronizado,
                       created_at, updated_at
                FROM geo.formularios
                WHERE id = :id
            """)
            row = conn.execute(query, {"id": formulario_id}).fetchone()

            if not row:
                raise HTTPException(status_code=404, detail="Formulario no encontrado")

            return {
                "id": row.id,
                "tipo": row.tipo,
                "tecnico": json.loads(row.tecnico_json),
                "beneficiario": json.loads(row.beneficiario_json),
                "actividad": json.loads(row.actividad_json),
                "coordenadas": {
                    "latitud": float(row.latitud),
                    "longitud": float(row.longitud),
                },
                "georeferencia": json.loads(row.georeferencia_json) if row.georeferencia_json else None,
                "clima": json.loads(row.clima_json) if row.clima_json else None,
                "fotos": json.loads(row.fotos_json) if row.fotos_json else [],
                "firma_beneficiario": row.firma_beneficiario,
                "firma_tecnico": row.firma_tecnico,
                "huella_beneficiario": row.huella_beneficiario,
                "pdf_url": row.pdf_url,
                "sincronizado": row.sincronizado,
                "created_at": str(row.created_at),
                "updated_at": str(row.updated_at),
            }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error al obtener formulario: {str(e)}",
        )


@router.get("/")
async def listar_formularios(
    limite: int = 50,
    offset: int = 0,
    tipo: Optional[str] = None,
):
    """
    Listar formularios guardados en PostGIS.
    """
    try:
        engine = get_db_connection()
        with engine.connect() as conn:
            where = ""
            params = {"limite": limite, "offset": offset}
            if tipo:
                where = "WHERE tipo = :tipo"
                params["tipo"] = tipo

            query = text(f"""
                SELECT id, tipo, created_at, updated_at,
                       ST_Y(ubicacion::geometry) as latitud,
                       ST_X(ubicacion::geometry) as longitud,
                       tecnico_json, beneficiario_json
                FROM geo.formularios
                {where}
                ORDER BY created_at DESC
                LIMIT :limite OFFSET :offset
            """)
            rows = conn.execute(query, params).fetchall()

            # Total count
            count_query = text(f"SELECT COUNT(*) FROM geo.formularios {where}")
            total = conn.execute(count_query, params).scalar()

            resultados = []
            for row in rows:
                try:
                    tecnico = json.loads(row.tecnico_json)
                except (json.JSONDecodeError, TypeError):
                    tecnico = {"nombre": "Desconocido"}
                try:
                    beneficiario = json.loads(row.beneficiario_json)
                except (json.JSONDecodeError, TypeError):
                    beneficiario = {"nombre": "Desconocido"}

                resultados.append({
                    "id": row.id,
                    "tipo": row.tipo,
                    "tecnico": tecnico.get("nombre", "Desconocido"),
                    "beneficiario": beneficiario.get("nombre", "Desconocido"),
                    "municipio": beneficiario.get("municipio", ""),
                    "ubicacion": {
                        "latitud": float(row.latitud),
                        "longitud": float(row.longitud),
                    },
                    "created_at": str(row.created_at),
                    "updated_at": str(row.updated_at),
                })

            return {
                "total": total,
                "limit": limite,
                "offset": offset,
                "resultados": resultados,
            }

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error al listar formularios: {str(e)}",
        )
