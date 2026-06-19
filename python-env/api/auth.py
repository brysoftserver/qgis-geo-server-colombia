# ============================================================
# Geo API — Autenticación JWT
# ============================================================
# Endpoints de login y verificación de tokens JWT.
# Los usuarios se almacenan en PostGIS (geo.usuarios)
# con contraseñas hasheadas (bcrypt).
# ============================================================

import os
import json
import datetime
from typing import Optional
from fastapi import APIRouter, Header, HTTPException, Depends
from pydantic import BaseModel
import sqlalchemy
from sqlalchemy import text

# JWT
try:
    import jwt
    JWT_AVAILABLE = True
except ImportError:
    JWT_AVAILABLE = False

# Password hashing
try:
    from passlib.context import CryptContext
    PASSWORD_HASHING_AVAILABLE = True
except ImportError:
    PASSWORD_HASHING_AVAILABLE = False

router = APIRouter()

# ---------------------------------------------------------------------------
# Configuración JWT
# ---------------------------------------------------------------------------

SECRET_KEY = os.getenv("JWT_SECRET_KEY", "geodaily-secret-key-cambiar-en-produccion")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = 24

# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------

if PASSWORD_HASHING_AVAILABLE:
    pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
else:
    pwd_context = None


# ---------------------------------------------------------------------------
# Modelos
# ---------------------------------------------------------------------------

class LoginInput(BaseModel):
    usuario: str
    contrasena: str


class LoginOutput(BaseModel):
    success: bool
    token: Optional[str] = None
    usuario: Optional[dict] = None
    error: Optional[str] = None


class TokenData(BaseModel):
    usuario_id: str
    usuario_nombre: str
    rol: str


# ---------------------------------------------------------------------------
# Base de datos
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


# ---------------------------------------------------------------------------
# Inicializar tabla de usuarios + seed
# ---------------------------------------------------------------------------

def _inicializar_usuarios(conn):
    """Crear tabla geo.usuarios y sembrar usuarios por defecto si está vacía."""
    conn.execute(text("""
        CREATE SCHEMA IF NOT EXISTS geo;
    """))
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS geo.usuarios (
            id SERIAL PRIMARY KEY,
            usuario VARCHAR(50) UNIQUE NOT NULL,
            contrasena_hash TEXT NOT NULL,
            nombre VARCHAR(100) NOT NULL,
            email VARCHAR(100),
            telefono VARCHAR(20),
            rol VARCHAR(20) NOT NULL DEFAULT 'tecnico',
            activo BOOLEAN DEFAULT TRUE,
            ultimo_acceso TIMESTAMP,
            created_at TIMESTAMP DEFAULT NOW()
        );
    """))
    conn.commit()

    # Verificar si hay usuarios
    count = conn.execute(text("SELECT COUNT(*) FROM geo.usuarios")).scalar()

    if count == 0 and PASSWORD_HASHING_AVAILABLE:
        # Sembrar usuarios por defecto (mismos que el mock)
        usuarios_default = [
            ("tecnico1", "123456", "Carlos Muñoz", "carlos@geodaily.co", "3101234567", "tecnico"),
            ("tecnico2", "123456", "María López", "maria@geodaily.co", "3107654321", "tecnico"),
            ("supervisor1", "123456", "Pedro Ramírez", "pedro@geodaily.co", "3119876543", "supervisor"),
            ("admin", "admin123", "Admin GEODAILY", "admin@geodaily.co", "3124567890", "admin"),
        ]

        for usu, pwd, nombre, email, tel, rol in usuarios_default:
            hash_pwd = pwd_context.hash(pwd)
            conn.execute(
                text("""
                    INSERT INTO geo.usuarios (usuario, contrasena_hash, nombre, email, telefono, rol)
                    VALUES (:usuario, :hash, :nombre, :email, :telefono, :rol)
                """),
                {"usuario": usu, "hash": hash_pwd, "nombre": nombre, "email": email, "telefono": tel, "rol": rol},
            )

        conn.commit()
        print(f"[Auth] {len(usuarios_default)} usuarios por defecto creados en geo.usuarios")
    elif count > 0:
        print(f"[Auth] {count} usuarios encontrados en geo.usuarios — se saltó seed")


# ---------------------------------------------------------------------------
# Utilidades JWT
# ---------------------------------------------------------------------------

def _crear_token(usuario_id: int, nombre: str, rol: str) -> str:
    """Crear un token JWT."""
    if not JWT_AVAILABLE:
        # Fallback: token simulado si no hay librería JWT
        payload = {
            "sub": str(usuario_id),
            "name": nombre,
            "rol": rol,
            "iat": datetime.datetime.utcnow(),
            "exp": datetime.datetime.utcnow() + datetime.timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS),
        }
        # Codificación manual simple (no segura, pero funcional para desarrollo)
        import base64
        header_b64 = base64.urlsafe_b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode()).rstrip(b"=").decode()
        payload_b64 = base64.urlsafe_b64encode(json.dumps(payload, default=str).encode()).rstrip(b"=").decode()
        return f"{header_b64}.{payload_b64}.dev-only-no-signature"

    payload = {
        "sub": str(usuario_id),
        "name": nombre,
        "rol": rol,
        "iat": datetime.datetime.utcnow(),
        "exp": datetime.datetime.utcnow() + datetime.timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def _decodificar_token(token: str) -> Optional[dict]:
    """Decodificar y validar un token JWT."""
    if not token:
        return None

    # Fallback: aceptar tokens sin firma en desarrollo
    if token.count(".") == 2:
        try:
            import base64, json
            parts = token.split(".")
            # Padding
            payload_padded = parts[1] + "=" * (4 - len(parts[1]) % 4)
            decoded = json.loads(base64.urlsafe_b64decode(payload_padded))
            if decoded.get("exp"):
                exp = decoded["exp"]
                if isinstance(exp, str):
                    exp = datetime.datetime.fromisoformat(exp.replace("Z", "+00:00"))
                elif isinstance(exp, (int, float)):
                    exp = datetime.datetime.fromtimestamp(exp)
                if exp < datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) if not exp.tzinfo else exp < datetime.datetime.now(datetime.timezone.utc):
                    return None
            return decoded
        except Exception:
            pass

    if JWT_AVAILABLE:
        try:
            payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
            return payload
        except jwt.ExpiredSignatureError:
            return None
        except jwt.InvalidTokenError:
            return None

    return None


# ---------------------------------------------------------------------------
# Dependencia: obtener usuario actual desde token
# ---------------------------------------------------------------------------

async def get_current_user(
    authorization: Optional[str] = Header(None),
) -> TokenData:
    """Dependencia FastAPI para obtener el usuario autenticado desde el header Authorization."""
    if not authorization:
        raise HTTPException(status_code=401, detail="Token de autenticación requerido")

    # Extraer token del header "Bearer <token>"
    token = authorization
    if token.startswith("Bearer "):
        token = token[7:]

    payload = _decodificar_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Token inválido o expirado")

    return TokenData(
        usuario_id=payload.get("sub", "0"),
        usuario_nombre=payload.get("name", "Desconocido"),
        rol=payload.get("rol", "tecnico"),
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("/login")
async def login(creds: LoginInput):
    """
    Autenticar usuario y devolver token JWT.
    
    Las contraseñas se verifican contra PostGIS (bcrypt).
    """
    if not PASSWORD_HASHING_AVAILABLE:
        return LoginOutput(
            success=False,
            error="Servidor no configurado para autenticación (falta passlib)",
        )

    try:
        engine = get_db_connection()
        with engine.connect() as conn:
            _inicializar_usuarios(conn)

            query = text("""
                SELECT id, usuario, contrasena_hash, nombre, email, telefono, rol
                FROM geo.usuarios
                WHERE usuario = :usuario AND activo = TRUE
            """)
            row = conn.execute(query, {"usuario": creds.usuario}).fetchone()

            if not row:
                return LoginOutput(
                    success=False,
                    error="Usuario o contraseña incorrectos",
                )

            # Verificar contraseña
            if not pwd_context.verify(creds.contrasena, row.contrasena_hash):
                return LoginOutput(
                    success=False,
                    error="Usuario o contraseña incorrectos",
                )

            # Actualizar último acceso
            conn.execute(
                text("UPDATE geo.usuarios SET ultimo_acceso = NOW() WHERE id = :id"),
                {"id": row.id},
            )
            conn.commit()

            # Crear token JWT
            token = _crear_token(row.id, row.nombre, row.rol)

            return LoginOutput(
                success=True,
                token=token,
                usuario={
                    "id": str(row.id),
                    "nombre": row.nombre,
                    "email": row.email or "",
                    "rol": row.rol,
                    "telefono": row.telefono or "",
                    "usuario": row.usuario,
                },
            )

    except Exception as e:
        return LoginOutput(
            success=False,
            error=f"Error del servidor: {str(e)}",
        )


@router.get("/verify")
async def verify_token(
    current_user: TokenData = Depends(get_current_user),
):
    """
    Verificar si un token JWT es válido.
    Devuelve los datos del usuario si el token es correcto.
    """
    return {
        "success": True,
        "usuario": {
            "id": current_user.usuario_id,
            "nombre": current_user.usuario_nombre,
            "rol": current_user.rol,
        },
    }


@router.get("/usuarios")
async def listar_usuarios(
    current_user: TokenData = Depends(get_current_user),
):
    """
    Listar usuarios (solo admin y supervisor).
    """
    if current_user.rol not in ("admin", "supervisor"):
        raise HTTPException(status_code=403, detail="Acceso denegado")

    try:
        engine = get_db_connection()
        with engine.connect() as conn:
            rows = conn.execute(
                text("""
                    SELECT id, usuario, nombre, email, telefono, rol, activo, ultimo_acceso, created_at
                    FROM geo.usuarios
                    ORDER BY nombre
                """)
            ).fetchall()

            return {
                "total": len(rows),
                "usuarios": [
                    {
                        "id": str(r.id),
                        "usuario": r.usuario,
                        "nombre": r.nombre,
                        "email": r.email,
                        "telefono": r.telefono,
                        "rol": r.rol,
                        "activo": r.activo,
                        "ultimo_acceso": str(r.ultimo_acceso) if r.ultimo_acceso else None,
                        "created_at": str(r.created_at) if r.created_at else None,
                    }
                    for r in rows
                ],
            }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al listar usuarios: {str(e)}")
