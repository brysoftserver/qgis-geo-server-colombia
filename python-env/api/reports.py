# ============================================================
# Geo API — Generación de Reportes PDF
# ============================================================
# Endpoints para generar y servir informes PDF a partir de
# los formularios de terreno de GEODAILY.
# ============================================================

import os
import io
import uuid
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

router = APIRouter()

# Directorio donde se almacenan los PDFs generados
PDF_DIR = "/app/generated_pdfs"
os.makedirs(PDF_DIR, exist_ok=True)

# ---------------------------------------------------------------------------
# Modelos Pydantic (coinciden con los tipos del frontend)
# ---------------------------------------------------------------------------

class DatosTecnico(BaseModel):
    nombre: str
    cedula: str
    telefono: str
    email: str

class DatosBeneficiario(BaseModel):
    nombre: str
    cedula: str
    telefono: str
    municipio: str
    vereda: str
    finca: str

class ActividadRealizada(BaseModel):
    descripcion: str
    observaciones: str
    recomendaciones: str

class Coordenadas(BaseModel):
    latitud: float
    longitud: float
    altitud: Optional[float] = None
    precision: Optional[float] = None

class GeoReferencia(BaseModel):
    utm_este: Optional[float] = None
    utm_norte: Optional[float] = None
    utm_zona: Optional[str] = None
    mgrs: Optional[str] = None
    altura_snmm: Optional[float] = None

class FotoGeotag(BaseModel):
    id: str
    uri: str
    coordenadas: Optional[Coordenadas] = None
    timestamp: str

class SolicitudPDF(BaseModel):
    id: str
    tipo: str  # 'visita_tecnica' | 'plantacion'
    tecnico: DatosTecnico
    beneficiario: DatosBeneficiario
    actividad: ActividadRealizada
    coordenadas: Coordenadas
    georeferencia: Optional[GeoReferencia] = None
    fotos: list[FotoGeotag] = []
    firma_beneficiario: Optional[str] = None
    firma_tecnico: Optional[str] = None
    huella_beneficiario: bool = False
    created_at: str
    updated_at: str


# ---------------------------------------------------------------------------
# Generación de PDF con ReportLab
# ---------------------------------------------------------------------------

def _generar_pdf(data: SolicitudPDF) -> bytes:
    """
    Genera un PDF con el contenido del formulario usando ReportLab.
    Devuelve los bytes del PDF generado.
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import cm, mm
    from reportlab.lib.colors import HexColor, black, white
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
        Image, PageBreak, HRFlowable,
    )
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT, TA_JUSTIFY

    # Colores corporativos GEODAILY
    PRIMARY = HexColor("#1B5E20")
    SECONDARY = HexColor("#F9A825")
    LIGHT_GRAY = HexColor("#F5F5F5")
    BORDER_GRAY = HexColor("#E0E0E0")

    # Buffer para el PDF
    buf = io.BytesIO()

    # Documento
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        topMargin=2*cm,
        bottomMargin=2*cm,
        leftMargin=2.5*cm,
        rightMargin=2.5*cm,
    )

    # Estilos
    styles = getSampleStyleSheet()

    titulo_style = ParagraphStyle(
        "TituloPDF",
        parent=styles["Heading1"],
        fontSize=20,
        textColor=PRIMARY,
        spaceAfter=4*mm,
        alignment=TA_CENTER,
    )
    subtitulo_style = ParagraphStyle(
        "SubtituloPDF",
        parent=styles["Heading2"],
        fontSize=11,
        textColor=HexColor("#666666"),
        spaceAfter=6*mm,
        alignment=TA_CENTER,
    )
    seccion_style = ParagraphStyle(
        "SeccionPDF",
        parent=styles["Heading2"],
        fontSize=13,
        textColor=PRIMARY,
        spaceBefore=6*mm,
        spaceAfter=3*mm,
        borderWidth=0,
        borderPadding=0,
    )
    label_style = ParagraphStyle(
        "LabelPDF",
        parent=styles["Normal"],
        fontSize=8,
        textColor=HexColor("#888888"),
        spaceAfter=0,
    )
    valor_style = ParagraphStyle(
        "ValorPDF",
        parent=styles["Normal"],
        fontSize=10,
        textColor=black,
        spaceAfter=3*mm,
    )
    observacion_style = ParagraphStyle(
        "ObsPDF",
        parent=styles["Normal"],
        fontSize=10,
        textColor=black,
        spaceAfter=3*mm,
        alignment=TA_JUSTIFY,
        leading=14,
    )
    footer_style = ParagraphStyle(
        "FooterPDF",
        parent=styles["Normal"],
        fontSize=7,
        textColor=HexColor("#AAAAAA"),
        alignment=TA_CENTER,
    )

    elements = []

    # ---- ENCABEZADO ----
    elements.append(Paragraph("GEODAILY", titulo_style))
    elements.append(Paragraph(
        "Sistema de Gestión de Visitas Técnicas y Supervisión de Terreno",
        subtitulo_style,
    ))

    # Línea decorativa
    elements.append(HRFlowable(
        width="100%",
        thickness=2,
        color=PRIMARY,
        spaceAfter=6*mm,
    ))

    # Tipo de formulario
    tipo_texto = "Visita Técnica" if data.tipo == "visita_tecnica" else "Plantación"
    tipo_badge = Paragraph(
        f"<b>Formulario: {tipo_texto}</b>",
        ParagraphStyle("Badge", parent=styles["Normal"], fontSize=11,
                       textColor=PRIMARY, alignment=TA_CENTER,
                       spaceAfter=6*mm),
    )
    elements.append(tipo_badge)

    # ID y fecha
    info_header = Table(
        [
            [Paragraph("<b>ID Formulario:</b>", label_style),
             Paragraph(data.id, valor_style)],
            [Paragraph("<b>Fecha de creación:</b>", label_style),
             Paragraph(data.created_at, valor_style)],
            [Paragraph("<b>Última actualización:</b>", label_style),
             Paragraph(data.updated_at, valor_style)],
        ],
        colWidths=[4*cm, 10*cm],
    )
    info_header.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
    ]))
    elements.append(info_header)
    elements.append(Spacer(1, 4*mm))

    # ---- SECCIÓN 1: DATOS DEL TÉCNICO ----
    elements.append(Paragraph("1. Datos del Técnico", seccion_style))
    elements.append(HRFlowable(width="100%", thickness=0.5, color=BORDER_GRAY, spaceAfter=2*mm))

    tecnico_data = [
        [Paragraph("<b>Nombre completo:</b>", label_style),
         Paragraph(data.tecnico.nombre, valor_style)],
        [Paragraph("<b>Cédula:</b>", label_style),
         Paragraph(data.tecnico.cedula, valor_style)],
        [Paragraph("<b>Teléfono:</b>", label_style),
         Paragraph(data.tecnico.telefono, valor_style)],
        [Paragraph("<b>Email:</b>", label_style),
         Paragraph(data.tecnico.email, valor_style)],
    ]
    t_tecnico = Table(tecnico_data, colWidths=[4*cm, 10*cm])
    t_tecnico.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [white, LIGHT_GRAY]),
    ]))
    elements.append(t_tecnico)
    elements.append(Spacer(1, 4*mm))

    # ---- SECCIÓN 2: DATOS DEL BENEFICIARIO ----
    elements.append(Paragraph("2. Datos del Beneficiario", seccion_style))
    elements.append(HRFlowable(width="100%", thickness=0.5, color=BORDER_GRAY, spaceAfter=2*mm))

    ben_data = [
        [Paragraph("<b>Nombre:</b>", label_style),
         Paragraph(data.beneficiario.nombre, valor_style)],
        [Paragraph("<b>Cédula:</b>", label_style),
         Paragraph(data.beneficiario.cedula or "N/R", valor_style)],
        [Paragraph("<b>Teléfono:</b>", label_style),
         Paragraph(data.beneficiario.telefono or "N/R", valor_style)],
        [Paragraph("<b>Municipio:</b>", label_style),
         Paragraph(data.beneficiario.municipio, valor_style)],
        [Paragraph("<b>Zona Rural / Vereda:</b>", label_style),
         Paragraph(data.beneficiario.vereda or "N/R", valor_style)],
        [Paragraph("<b>Finca / Predio:</b>", label_style),
         Paragraph(data.beneficiario.finca or "N/R", valor_style)],
    ]
    t_ben = Table(ben_data, colWidths=[4*cm, 10*cm])
    t_ben.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [white, LIGHT_GRAY]),
    ]))
    elements.append(t_ben)
    elements.append(Spacer(1, 4*mm))

    # ---- SECCIÓN 3: ACTIVIDAD REALIZADA ----
    elements.append(Paragraph("3. Actividad Realizada", seccion_style))
    elements.append(HRFlowable(width="100%", thickness=0.5, color=BORDER_GRAY, spaceAfter=2*mm))

    elements.append(Paragraph(f"<b>Descripción:</b>", label_style))
    elements.append(Paragraph(data.actividad.descripcion, observacion_style))

    if data.actividad.observaciones:
        elements.append(Paragraph(f"<b>Observaciones:</b>", label_style))
        elements.append(Paragraph(data.actividad.observaciones, observacion_style))

    if data.actividad.recomendaciones:
        elements.append(Paragraph(f"<b>Recomendaciones:</b>", label_style))
        elements.append(Paragraph(data.actividad.recomendaciones, observacion_style))

    elements.append(Spacer(1, 4*mm))

    # ---- SECCIÓN 4: UBICACIÓN Y GEORREFERENCIA ----
    elements.append(Paragraph("4. Ubicación y Georreferencia", seccion_style))
    elements.append(HRFlowable(width="100%", thickness=0.5, color=BORDER_GRAY, spaceAfter=2*mm))

    coord_valor = f"{data.coordenadas.latitud:.6f}, {data.coordenadas.longitud:.6f}"
    if data.coordenadas.altitud is not None:
        coord_valor += f"  |  Altitud: {data.coordenadas.altitud:.1f} m"

    geo_data = [
        [Paragraph("<b>Coordenadas (WGS84):</b>", label_style),
         Paragraph(coord_valor, valor_style)],
    ]
    if data.georeferencia:
        if data.georeferencia.utm_este is not None:
            utm_str = f"{data.georeferencia.utm_este:.2f} E, {data.georeferencia.utm_norte:.2f} N  |  Zona {data.georeferencia.utm_zona or 'N/R'}"
            geo_data.append([
                Paragraph("<b>UTM:</b>", label_style),
                Paragraph(utm_str, valor_style),
            ])
        if data.georeferencia.mgrs:
            geo_data.append([
                Paragraph("<b>MGRS:</b>", label_style),
                Paragraph(data.georeferencia.mgrs, valor_style),
            ])
        if data.georeferencia.altura_snmm is not None:
            geo_data.append([
                Paragraph("<b>Altura (SNMM):</b>", label_style),
                Paragraph(f"{data.georeferencia.altura_snmm:.1f} m", valor_style),
            ])

    t_geo = Table(geo_data, colWidths=[4*cm, 10*cm])
    t_geo.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [white, LIGHT_GRAY]),
    ]))
    elements.append(t_geo)
    elements.append(Spacer(1, 4*mm))

    # ---- SECCIÓN 5: EVIDENCIAS ----
    elements.append(Paragraph("5. Evidencias", seccion_style))
    elements.append(HRFlowable(width="100%", thickness=0.5, color=BORDER_GRAY, spaceAfter=2*mm))

    # Fotos
    cant_fotos = len(data.fotos)
    elements.append(Paragraph(
        f"<b>Fotografías capturadas:</b> {cant_fotos}",
        valor_style,
    ))

    # Firmas
    firma_ben = "✓ Registrada" if data.firma_beneficiario else "✗ Pendiente"
    firma_tec = "✓ Registrada" if data.firma_tecnico else "✗ Pendiente"
    huella = "✓ Registrada" if data.huella_beneficiario else "✗ No registrada"

    evid_data = [
        [Paragraph("<b>Firma del Beneficiario:</b>", label_style),
         Paragraph(firma_ben, valor_style)],
        [Paragraph("<b>Firma del Técnico:</b>", label_style),
         Paragraph(firma_tec, valor_style)],
        [Paragraph("<b>Huella Biométrica:</b>", label_style),
         Paragraph(huella, valor_style)],
    ]
    t_evid = Table(evid_data, colWidths=[4*cm, 10*cm])
    t_evid.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [white, LIGHT_GRAY]),
    ]))
    elements.append(t_evid)
    elements.append(Spacer(1, 6*mm))

    # ---- Línea de cierre ----
    elements.append(HRFlowable(width="100%", thickness=1, color=SECONDARY, spaceAfter=3*mm))

    # Footer
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    elements.append(Paragraph(
        f"Documento generado por GEODAILY el {now_str}  |  ID: {data.id}  |  "
        "Este es un documento digital válido",
        footer_style,
    ))

    # Construir PDF
    doc.build(elements)
    pdf_bytes = buf.getvalue()
    buf.close()
    return pdf_bytes


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/generar")
async def generar_reporte(data: SolicitudPDF):
    """
    Generar un PDF con los datos del formulario de terreno.
    
    Recibe el JSON completo del formulario y devuelve
    la URL del PDF generado.
    """
    try:
        # Generar PDF
        pdf_bytes = _generar_pdf(data)

        # Guardar a archivo
        filename = f"reporte_{data.id}_{uuid.uuid4().hex[:8]}.pdf"
        filepath = os.path.join(PDF_DIR, filename)

        with open(filepath, "wb") as f:
            f.write(pdf_bytes)

        # Devolver URL pública
        # Nginx sirve en /pdfs/ los archivos generados
        pdf_url = f"/api/pdfs/static/{filename}"

        return {
            "estado": "ok",
            "pdf_url": pdf_url,
            "nombre_archivo": filename,
            "tamaño_bytes": len(pdf_bytes),
        }

    except ImportError as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error de dependencia: reportlab no está instalado. {str(e)}",
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error generando PDF: {str(e)}",
        )


@router.get("/static/{filename}")
async def servir_pdf(filename: str):
    """
    Servir un PDF generado previamente.
    """
    filepath = os.path.join(PDF_DIR, filename)

    if not os.path.isfile(filepath):
        raise HTTPException(
            status_code=404,
            detail="Archivo PDF no encontrado",
        )

    return FileResponse(
        path=filepath,
        media_type="application/pdf",
        filename=filename,
        headers={
            "Cache-Control": "public, max-age=3600",
            "Access-Control-Allow-Origin": "*",
        },
    )


@router.get("/listar")
async def listar_reportes():
    """
    Listar todos los PDFs generados.
    """
    try:
        archivos = []
        for f in os.listdir(PDF_DIR):
            if f.endswith(".pdf"):
                filepath = os.path.join(PDF_DIR, f)
                stats = os.stat(filepath)
                archivos.append({
                    "nombre": f,
                    "tamaño_bytes": stats.st_size,
                    "creado": datetime.fromtimestamp(stats.st_ctime).isoformat(),
                    "url": f"/api/pdfs/static/{f}",
                })
        archivos.sort(key=lambda x: x["creado"], reverse=True)
        return {"estado": "ok", "total": len(archivos), "archivos": archivos}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
