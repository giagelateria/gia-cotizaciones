#!/usr/bin/env python3
"""
GIA Gelateria — App Web de Cotizaciones
Ejecutar: streamlit run app_cotizacion.py
"""

import streamlit as st
import io
import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from functools import partial
from reportlab.lib.pagesizes import letter
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Image,
    HRFlowable, Table, TableStyle
)
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.utils import ImageReader
from xml.sax.saxutils import escape

# ── Rutas de assets ────────────────────────────────────────────────────────────
BASE_DIR    = os.path.dirname(os.path.abspath(__file__))
LOGO_PATH    = os.path.join(BASE_DIR, "logo_gia.png")
PATRON_PATH  = os.path.join(BASE_DIR, "patron_dorado.png")
BARRERA_PATH = os.path.join(BASE_DIR, "barrera.png")
FOTOS        = [os.path.join(BASE_DIR, f) for f in
                ("foto_carrito.jpg", "foto_vaso.jpg", "foto_carrito_evento.jpg")]

# ── Quién firma la propuesta ───────────────────────────────────────────────────
# Cada persona, menos la primera, tiene su propio enlace. La clave es la dirección:
#   https://gia-cotizaciones.streamlit.app/michelle-correa
# Si "cargo" o "whatsapp" están vacíos, esa parte no sale en la propuesta.
WHATSAPP_GIA = "300 785 6068"
ASESORES = {
    "melissa-gil":     {"nombre": "Melissa Gil",     "cargo": "Co-fundadora & CEO",           "whatsapp": WHATSAPP_GIA},
    "michelle-correa": {"nombre": "Michelle Correa", "cargo": "", "whatsapp": ""},
}

# ── Colores GIA ────────────────────────────────────────────────────────────────
NAVY   = colors.HexColor("#3D4A6B")
GOLD   = colors.HexColor("#B8A96A")
LIGHT  = colors.HexColor("#F7F5F0")
BLACK  = colors.HexColor("#1A1A1A")
GRAY   = colors.HexColor("#666666")

# ── Precios ────────────────────────────────────────────────────────────────────
PRECIO_100_CTG    = 2_500_000
COSTO_EMPLEADO    =   100_000
COSTO_TRANSPORTE  =   250_000
SURCHARGE_RURAL   =   300_000
FIJOS_CTG         = COSTO_EMPLEADO + COSTO_TRANSPORTE
PRECIO_POR_GELATO = (PRECIO_100_CTG - FIJOS_CTG) / 100   # 21,500

# Ahorro por cantidad: (gelatos, porcentaje). Entre un punto y otro sube poco a poco.
AHORRO = [(100, 3), (150, 4), (200, 5), (300, 7), (400, 8), (500, 10)]

def precio_lista(cantidad: int) -> int:
    """Precio en Cartagena sin ahorro por cantidad."""
    return int(round((FIJOS_CTG + cantidad * PRECIO_POR_GELATO) / 50_000) * 50_000)

def porcentaje_ahorro(cantidad: int) -> float:
    if cantidad < AHORRO[0][0]:
        return 0.0
    for (q1, p1), (q2, p2) in zip(AHORRO, AHORRO[1:]):
        if cantidad <= q2:
            return p1 + (p2 - p1) * (cantidad - q1) / (q2 - q1)
    return AHORRO[-1][1]

def _con_ahorro(cantidad: int) -> int:
    neto = precio_lista(cantidad) * (1 - porcentaje_ahorro(cantidad) / 100)
    return int(round(neto / 25_000) * 25_000)

def calcular_precio(cantidad: int, es_rural: bool) -> int:
    """Precio final. Pedir menos gelatos nunca cuesta más que pedir más."""
    precio = min(_con_ahorro(q) for q in range(cantidad, max(cantidad, MAX_GELATOS) + 1))
    return precio + (SURCHARGE_RURAL if es_rural else 0)

def ahorro(cantidad: int) -> int:
    """Pesos que se ahorra el cliente frente al precio de lista (desde 100 gelatos)."""
    if cantidad < AHORRO[0][0]:
        return 0
    return max(0, precio_lista(cantidad) - calcular_precio(cantidad, False))

MIN_GELATOS = 50
MAX_GELATOS = 500

def sabores(cantidad: int) -> int:
    """Cuántos sabores puede escoger el cliente según la cantidad de gelatos."""
    if cantidad <= 50:
        return 2
    if cantidad <= 100:
        return 3
    if cantidad <= 150:
        return 5
    return 6

def personal(cantidad: int) -> str:
    """Quiénes atienden: 1 persona hasta 200 gelatos, 2 en adelante."""
    return "2 personas" if cantidad > 200 else "1 persona"

def fmt_pesos(p: int) -> str:
    return "${:,.0f}".format(p).replace(",", ".")

def fmt_precio(p: int) -> str:
    return "${:,.0f} COP".format(p).replace(",", ".")

# ── Una sola frase por tipo de evento ──────────────────────────────────────────
TEXTOS = {
    "Boda":              "Un momento fresco y elegante que sus invitados van a recordar.",
    "Matrimonio":        "Un momento fresco y elegante que sus invitados van a recordar.",
    "Quinceañero":       "Un toque dulce y diferente para una noche única.",
    "Cumpleaños":        "Gelato artesanal servido en vivo para celebrar con los suyos.",
    "Evento Corporativo":"Un detalle distinto para sus invitados y su equipo.",
    "Congreso":          "Una pausa fresca que invita a conversar.",
    "Graduación":        "Un cierre dulce para celebrar un gran logro.",
    "Otro":              "Gelato artesanal servido en vivo para sus invitados.",
}

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]

def fmt_fecha(d: date) -> str:
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"

def hoy() -> date:
    """Fecha de hoy en Colombia (el servidor está en otra zona horaria)."""
    return datetime.now(ZoneInfo("America/Bogota")).date()

DIAS_VALIDEZ = 30   # la propuesta vence a los 30 días de expedida
DIAS_SALDO   = 5    # el saldo se paga 5 días antes del evento

def condiciones(expedida: date, evento: date | None) -> tuple[list[str], bool]:
    """Condiciones con fechas reales. El segundo valor dice si se paga todo de una vez."""
    vence = expedida + timedelta(days=DIAS_VALIDEZ)
    if evento is None:
        return ["La fecha queda reservada al recibir el anticipo",
                f"El saldo se paga {DIAS_SALDO} días antes del evento",
                f"Válida hasta el {fmt_fecha(vence)}"], False
    limite = evento - timedelta(days=DIAS_SALDO)
    if limite <= expedida:   # evento muy cercano: ya no hay plazo para el saldo
        return ["La fecha queda reservada al recibir el pago total",
                "Sujeta a disponibilidad del carrito"], True
    return ["La fecha queda reservada al recibir el anticipo",
            f"Saldo: hasta el {fmt_fecha(limite)}",
            f"Válida hasta el {fmt_fecha(min(vence, limite))}"], False

def su_evento(tipo: str) -> str:
    return "su evento" if tipo == "Otro" else f"su {tipo.lower()}"

def titulo_tipo(tipo: str) -> str:
    return "Evento especial" if tipo == "Otro" else tipo

# ── Header/Footer en cada página ──────────────────────────────────────────────
PAGE_W, PAGE_H = letter
MARGIN_X      = 0.6 * inch
LOGO_H        = 0.88 * inch
LOGO_W        = 2.0  * inch
BARRERA_H     = 0.44 * inch
TOP_MARGIN    = LOGO_H + 0.42 * inch
BOTTOM_MARGIN = BARRERA_H + 0.12 * inch

def _dibujar_pagina(c, doc):
    """Dibuja logo (header) y barrera (footer) en cada página."""
    c.saveState()

    # ── HEADER: logo GIA centrado con margen superior generoso ────────────
    if os.path.exists(LOGO_PATH):
        logo_img = ImageReader(LOGO_PATH)
        x = (PAGE_W - LOGO_W) / 2
        y = PAGE_H - LOGO_H - 0.30 * inch   # margen superior amplio
        c.drawImage(logo_img, x, y, width=LOGO_W, height=LOGO_H,
                    preserveAspectRatio=True, mask="auto")

    # línea dorada bajo el logo
    ly = PAGE_H - LOGO_H - 0.35 * inch
    c.setStrokeColor(GOLD)
    c.setLineWidth(0.9)
    c.line(MARGIN_X, ly, PAGE_W - MARGIN_X, ly)

    # ── FOOTER: barrera.png a ancho completo ──────────────────────────────
    footer_path = BARRERA_PATH if os.path.exists(BARRERA_PATH) else PATRON_PATH
    if os.path.exists(footer_path):
        barrera_img = ImageReader(footer_path)
        c.drawImage(barrera_img, 0, 0, width=PAGE_W, height=BARRERA_H,
                    preserveAspectRatio=False, mask="auto")

    c.restoreState()


# ── Generador de PDF (una sola página) ─────────────────────────────────────────
def generar_pdf(nombre: str, tipo: str, evento: date | None, cantidad: int,
                es_rural: bool, asesor: dict, lugar: str = "",
                expedida: date | None = None, escala: float = 1.0) -> bytes:
    expedida = expedida or hoy()
    fecha    = fmt_fecha(evento) if evento else "Por definir"
    reglas, pago_total = condiciones(expedida, evento)
    precio   = calcular_precio(cantidad, es_rural)
    anticipo = precio // 2
    buf      = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=letter, leftMargin=MARGIN_X, rightMargin=MARGIN_X,
        topMargin=TOP_MARGIN, bottomMargin=BOTTOM_MARGIN,
        title=f"Propuesta GIA - {titulo_tipo(tipo)} - {nombre}", author="GIA Gelateria",
    )
    ancho = doc.width - 12   # el marco de reportlab tiene 6 pt de aire a cada lado

    def est(n, **kw):
        base = dict(fontName="Times-Roman", fontSize=12, leading=16, textColor=BLACK)
        base.update(kw)
        return ParagraphStyle(n, **base)

    # Una sola letra y cuatro tamaños: 26 título y precio, 18 firma,
    # 12.5 en negrilla para los encabezados y 12 para todo lo demás.
    centro   = dict(alignment=TA_CENTER)
    s_titulo = est("titulo", fontSize=26, leading=32, textColor=NAVY, **centro)
    s_centro = est("centro", **centro)
    s_sec    = est("sec", fontName="Times-Bold", fontSize=12.5, leading=17, textColor=NAVY, spaceAfter=2)
    s_dato   = est("dato")
    s_item   = est("item", leftIndent=11, bulletIndent=0, spaceAfter=3)
    s_caja   = est("caja", textColor=colors.white, **centro)
    s_cajat  = est("cajat", fontName="Times-Bold", fontSize=12.5, leading=17, textColor=colors.white, **centro)
    s_precio = est("precio", fontSize=26, leading=35, textColor=colors.white, **centro)
    s_firma  = est("firma", fontName="Times-Bold", fontSize=18, leading=24, textColor=NAVY, **centro)

    def lista(titulo, items):
        return [Paragraph(titulo, s_sec)] + [Paragraph(i, s_item, bulletText="•") for i in items]

    def columnas(izq, der, w1):
        t = Table([[izq, der]], colWidths=[w1, ancho - w1])
        t.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (0, 0), 16),
            ("RIGHTPADDING", (1, 0), (1, 0), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ]))
        return t

    story = [
        Paragraph(f"Cartagena de Indias, {fmt_fecha(expedida)}", s_centro),
        Spacer(1, 3),
        Paragraph(f"Propuesta para {su_evento(tipo)}", s_titulo),
        Paragraph(TEXTOS[tipo], s_centro),
        Spacer(1, 9),
    ]

    # Datos del evento
    datos = Table(
        [[Paragraph(x, s_sec) for x in ("Cliente", "Fecha del evento", "Lugar")],
         [Paragraph(escape(nombre), s_dato), Paragraph(escape(fecha), s_dato),
          Paragraph(escape(lugar) or ("Fuera de Cartagena" if es_rural else "Cartagena"), s_dato)]],
        colWidths=[ancho * 0.42, ancho * 0.295, ancho * 0.285])
    datos.setStyle(TableStyle([
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 12), ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1), ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story += [datos, Spacer(1, 9)]

    # Fotos: misma altura, ancho según proporción
    fotos = [f for f in FOTOS if os.path.exists(f)]
    if fotos:
        aire  = 8
        prop  = [ImageReader(f).getSize() for f in fotos]
        prop  = [w / h for w, h in prop]
        alto  = (ancho - aire * (len(fotos) - 1)) / sum(prop) * escala
        fila, anchos = [], []
        for i, (f, r) in enumerate(zip(fotos, prop)):
            if i:
                fila.append(""); anchos.append(aire)
            fila.append(Image(f, width=alto * r, height=alto)); anchos.append(alto * r)
        t = Table([fila], colWidths=anchos)
        t.setStyle(TableStyle([(p, (0, 0), (-1, -1), 0) for p in
                   ("LEFTPADDING", "RIGHTPADDING", "TOPPADDING", "BOTTOMPADDING")]))
        story += [t, Spacer(1, 11)]

    # Incluye + precio
    incluye = lista("Incluye", [
        f"Hasta {cantidad} gelatos artesanales en vaso de 4 oz",
        "Carrito GIA, con transporte, montaje y desmontaje",
        f"4 horas de servicio, con {personal(cantidad)} del equipo GIA",
        f"{sabores(cantidad)} sabores a su elección",
        "Vasos, cucharas y servilletas GIA",
    ])
    texto_caja = [
        Paragraph("Inversión total", s_cajat),
        Paragraph(fmt_precio(precio), s_precio),
        Paragraph("Pago total para reservar" if pago_total else
                  f"Anticipo (50%): {fmt_precio(anticipo)}<br/>"
                  f"Saldo: {fmt_precio(precio - anticipo)}", s_caja),
    ]
    if ahorro(cantidad):
        texto_caja.insert(2, Paragraph(
            f"Ahorro por cantidad: {fmt_pesos(ahorro(cantidad))}", s_caja))
    marco = Table([[texto_caja]], colWidths=[ancho * 0.44 - 12])
    marco.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.7, GOLD),
        ("TOPPADDING", (0, 0), (-1, -1), 9), ("BOTTOMPADDING", (0, 0), (-1, -1), 11),
    ]))
    caja = Table([[marco]], colWidths=[ancho * 0.44])
    caja.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), NAVY)] + [
        (lado, (0, 0), (-1, -1), 6) for lado in
        ("LEFTPADDING", "RIGHTPADDING", "TOPPADDING", "BOTTOMPADDING")]))
    story += [columnas(incluye, caja, ancho * 0.56), Spacer(1, 8),
              HRFlowable(width=ancho, thickness=0.6, color=GOLD, spaceAfter=7)]

    # Reserva + requisitos
    reserva = lista("Para reservar",
                    reglas[:-1] + ["Pago a nombre de Jonathan Álvarez Ospina"] + reglas[-1:])
    sitio = lista("Para el montaje", [
        "Un punto de corriente de 220V",
        "Espacio libre de 2 x 2 metros",
        "Altura mínima de 2 metros",
    ])
    story += [columnas(reserva, sitio, ancho * 0.52), Spacer(1, 7),
              HRFlowable(width=ancho, thickness=0.6, color=GOLD, spaceAfter=7)]

    # Firma centrada
    story += [
        Spacer(1, 6),
        Paragraph("Será un placer acompañarlos", s_centro),
        Spacer(1, 4),
        Paragraph(asesor["nombre"], s_firma),
        Paragraph(f"{asesor['cargo']}, GIA Gelateria" if asesor["cargo"] else "GIA Gelateria", s_centro),
    ]
    if asesor["whatsapp"]:
        story.append(Paragraph(f"WhatsApp {asesor['whatsapp']}", s_centro))

    doc.build(story, onFirstPage=_dibujar_pagina, onLaterPages=_dibujar_pagina)
    # Con nombres muy largos, achica un poco las fotos para no pasar de una hoja.
    if doc.page > 1 and escala > 0.7:
        return generar_pdf(nombre, tipo, evento, cantidad, es_rural, asesor, lugar,
                           expedida, escala - 0.1)
    return buf.getvalue()


# ══════════════════════════════════════════════════════════════════════════════
# INTERFAZ STREAMLIT
# ══════════════════════════════════════════════════════════════════════════════
st.set_page_config(
    page_title="GIA Gelateria — Cotizaciones",
    page_icon="🍦",
    layout="centered",
    initial_sidebar_state="collapsed",
)

# ── CSS personalizado ──────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Playfair+Display:wght@400;600;700&family=Lato:wght@300;400;500&display=swap');

html, body, [class*="css"] { font-family: 'Lato', sans-serif; }

.block-container { padding-top: 1.5rem; max-width: 720px; }

h1 { font-family: 'Playfair Display', serif !important; color: #3D4A6B !important; }
h2, h3 { font-family: 'Playfair Display', serif !important; color: #3D4A6B !important; }

.precio-box {
    background: linear-gradient(135deg, #3D4A6B 0%, #2a3550 100%);
    border-radius: 12px;
    padding: 20px 28px;
    text-align: center;
    margin: 12px 0;
}
.precio-label {
    color: #B8A96A;
    font-size: 13px;
    letter-spacing: 2px;
    text-transform: uppercase;
    font-weight: 500;
    margin-bottom: 4px;
}
.precio-valor {
    color: white;
    font-family: 'Playfair Display', serif;
    font-size: 32px;
    font-weight: 700;
    letter-spacing: 1px;
}

.escala-row {
    display: flex;
    justify-content: space-between;
    padding: 6px 0;
    border-bottom: 1px solid #eee;
    font-size: 13px;
}
.escala-header {
    display: flex;
    justify-content: space-between;
    padding: 6px 0;
    font-weight: 600;
    color: #3D4A6B;
    border-bottom: 2px solid #B8A96A;
    font-size: 13px;
}

div[data-testid="stSelectbox"] label,
div[data-testid="stTextInput"] label,
div[data-testid="stNumberInput"] label,
div[data-testid="stDateInput"] label {
    font-weight: 500;
    color: #3D4A6B;
}

.stButton > button {
    background: linear-gradient(135deg, #3D4A6B, #2a3550);
    color: white;
    border: none;
    border-radius: 8px;
    padding: 12px 28px;
    font-size: 15px;
    font-weight: 500;
    width: 100%;
    letter-spacing: 0.5px;
    transition: opacity 0.2s;
}
.stButton > button:hover { opacity: 0.88; }

.stDownloadButton > button {
    background: linear-gradient(135deg, #B8A96A, #a09058);
    color: white;
    border: none;
    border-radius: 8px;
    padding: 12px 28px;
    font-size: 15px;
    font-weight: 600;
    width: 100%;
    letter-spacing: 0.5px;
}

[data-testid="stRadio"] label { font-size: 14px; }

.gold-line {
    height: 2px;
    background: linear-gradient(to right, transparent, #B8A96A, transparent);
    margin: 16px 0;
}
</style>
""", unsafe_allow_html=True)

def pagina(clave_fija=None):
    # ── Header ─────────────────────────────────────────────────────────────────────
    if os.path.exists(PATRON_PATH):
        st.image(PATRON_PATH, width="stretch")

    col_logo, col_titulo = st.columns([1, 2.5])
    with col_logo:
        if os.path.exists(LOGO_PATH):
            st.image(LOGO_PATH, width=130)
    with col_titulo:
        st.markdown("<br>", unsafe_allow_html=True)
        st.markdown("## Generador de Propuestas")
        st.markdown("<span style='color:#B8A96A;font-size:13px;letter-spacing:1px'>GELATO ARTESANAL · CARTAGENA</span>", unsafe_allow_html=True)

    st.markdown("<div class='gold-line'></div>", unsafe_allow_html=True)

    # ── Formulario ─────────────────────────────────────────────────────────────────
    claves = list(ASESORES)

    with st.form("cotizacion_form"):
        st.markdown("### Datos del evento")

        col1, col2 = st.columns(2)
        with col1:
            nombre = st.text_input("Nombre del cliente", placeholder="Ej: Paula Restrepo")
            tipo   = st.selectbox("Tipo de evento", list(TEXTOS.keys()))
        with col2:
            fecha_ev = st.date_input("Fecha del evento", value=None, min_value=hoy(),
                                     format="DD/MM/YYYY")
            cantidad = st.number_input("Cantidad de gelatos", min_value=MIN_GELATOS, max_value=MAX_GELATOS,
                                       value=100, step=5)

        st.markdown("<br>", unsafe_allow_html=True)
        ubicacion = st.radio(
            "Ubicación del evento",
            ["Cartagena (ciudad / Centro Histórico)",
             "Rural / fuera de Cartagena  (+$300.000 transporte)"],
            horizontal=True,
        )
        es_rural = "Rural" in ubicacion
        lugar = st.text_input("Nombre del lugar (opcional)", placeholder="Ej: Casa 1537")

        sin_fecha = st.checkbox("El cliente todavía no tiene fecha")
        # Con enlace propio la firma queda fija; en el enlace general se elige.
        if clave_fija:
            clave = clave_fija
            st.caption(f"Firma: {ASESORES[clave]['nombre']}")
        else:
            clave = st.selectbox("Quién firma", claves,
                                 format_func=lambda k: ASESORES[k]["nombre"])

        submitted = st.form_submit_button("Generar propuesta")

    # ── Resultado ──────────────────────────────────────────────────────────────────
    if submitted:
        if not nombre.strip():
            st.error("Por favor ingresa el nombre del cliente.")
        elif fecha_ev is None and not sin_fecha:
            st.error("Elige la fecha del evento o marca que todavía no hay fecha.")
        else:
            evento = None if sin_fecha else fecha_ev
            fecha  = fmt_fecha(evento) if evento else "Por definir"
            precio = calcular_precio(cantidad, es_rural)

            st.markdown("<div class='gold-line'></div>", unsafe_allow_html=True)
            st.markdown("### Resumen")

            col_r1, col_r2 = st.columns(2)
            with col_r1:
                st.markdown(f"**Cliente:** {nombre}")
                st.markdown(f"**Evento:** {titulo_tipo(tipo)}")
                st.markdown(f"**Fecha:** {fecha}")
            with col_r2:
                st.markdown(f"**Gelatos:** {cantidad} ({sabores(cantidad)} sabores, {personal(cantidad)})")
                st.markdown(f"**Ubicación:** {'Rural / fuera de Cartagena' if es_rural else 'Cartagena'}")

            st.markdown(f"""
            <div class="precio-box">
                <div class="precio-label">Inversión total</div>
                <div class="precio-valor">{fmt_precio(precio)}</div>
            </div>
            """, unsafe_allow_html=True)

            if ahorro(cantidad):
                st.success(f"Incluye {fmt_pesos(ahorro(cantidad))} de ahorro por cantidad.")

            # Anticipo
            anticipo = precio // 2
            if condiciones(hoy(), evento)[1]:
                st.warning("El evento es en 5 días o menos: la propuesta pide el pago total para reservar.")
            else:
                st.markdown(
                    f"<center style='color:#666;font-size:13px'>Anticipo 50%: <b>{fmt_precio(anticipo)}</b> · Saldo: <b>{fmt_precio(precio - anticipo)}</b></center>",
                    unsafe_allow_html=True)

            st.markdown("<div class='gold-line'></div>", unsafe_allow_html=True)

            # PDF
            with st.spinner("Generando PDF..."):
                pdf_bytes = generar_pdf(nombre.strip(), tipo, evento, cantidad, es_rural, ASESORES[clave], lugar.strip())

            nombre_archivo = f"Propuesta GIA - {titulo_tipo(tipo)} - {nombre.strip()}.pdf"

            st.download_button(
                label="⬇  Descargar propuesta en PDF",
                data=pdf_bytes,
                file_name=nombre_archivo,
                mime="application/pdf",
                on_click="ignore",   # así el resumen no desaparece al descargar
            )

    # ── Escala de precios ──────────────────────────────────────────────────────────
    with st.expander("Ver escala de precios completa"):
        st.markdown("""
        <div class="escala-header">
            <span>Gelatos</span>
            <span>Cartagena</span>
            <span>Rural / Fuera CTG</span>
        </div>
        """, unsafe_allow_html=True)
        for qty in [50, 75, 100, 125, 150, 200, 300, 400, 500]:
            p_ctg   = calcular_precio(qty, False)
            p_rural = calcular_precio(qty, True)
            nota    = f' (ahorro {fmt_pesos(ahorro(qty))})' if ahorro(qty) else ''
            st.markdown(f"""
            <div class="escala-row">
                <span>{qty} gelatos, {sabores(qty)} sabores{nota}</span>
                <span>{fmt_precio(p_ctg)}</span>
                <span>{fmt_precio(p_rural)}</span>
            </div>
            """, unsafe_allow_html=True)
        st.markdown("<br><small style='color:#999'>Desde 100 gelatos ya incluye el ahorro por cantidad · Fuera de Cartagena: +$300.000 de transporte</small>", unsafe_allow_html=True)

    # ── Footer ─────────────────────────────────────────────────────────────────────
    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown(
        "<center style='color:#aaa;font-size:11px'>GIA Gelateria · Cartagena de Indias · gelato artesanal</center>",
        unsafe_allow_html=True
    )


# ── Un enlace por persona ──────────────────────────────────────────────────────
paginas = [st.Page(pagina, title="GIA Gelateria - Propuestas", icon="🍦", default=True)]
for _clave, _p in list(ASESORES.items())[1:]:
    paginas.append(st.Page(partial(pagina, _clave), title=f"{_p['nombre']} - GIA Gelateria",
                           icon="🍦", url_path=_clave))
st.navigation(paginas, position="hidden").run()
