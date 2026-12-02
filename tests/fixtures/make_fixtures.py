"""Genera PDFs sintéticos para pruebas. Nunca usa documentos reales.

Uso: python tests/fixtures/make_fixtures.py [directorio_salida]
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (ArrayObject, ByteStringObject, DictionaryObject,
                           NameObject, NumberObject, TextStringObject)
from reportlab.lib.pagesizes import A4, letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

OUT = Path(__file__).parent / "pdfs"
USER_PWD = "test123"
OWNER_PWD = "owner123"

# Fase 2: textos conocidos para editar texto y OCR.
FONT_TEXT = ["Texto con fuente incrustada", "Línea dos: ñandú, acción, 12345"]
SCAN_TEXT = ["Factura número 2026", "Total a pagar 150 soles", "Hello OCR test"]

# TTF libre incluida en el repo (DejaVu Sans, licencia libre en fonts/DejaVu-LICENSE.txt), igual en
# Linux y Windows: con Arial, PyMuPDF extrae espacios como U+00A0 y pierde los acentos.
# Solo para pruebas: no se empaqueta en el ejecutable.
_FONT_CANDIDATES = [
    str(Path(__file__).parent / "fonts" / "DejaVuSans.ttf"),
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/calibri.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
]


def find_ttf() -> Path:
    for c in _FONT_CANDIDATES:
        if Path(c).is_file():
            return Path(c)
    raise FileNotFoundError("No hay una fuente TTF del sistema para las fixtures de fase 2")


def _text_pdf(pages: int, size=A4, prefix="Página") -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=size)
    c.setTitle("Fixture sintética")
    for i in range(1, pages + 1):
        c.setFont("Helvetica", 14)
        c.drawString(72, size[1] - 72, f"{prefix} {i}")
        c.setFont("Times-Roman", 11)
        c.drawString(72, size[1] - 100, "Texto de prueba áéíóú ñ 0123456789")
        c.rect(72, 72, 200, 100)
        c.showPage()
    c.save()
    return buf.getvalue()


def make_normal(out: Path) -> Path:
    """3 páginas con texto, dos fuentes, un rectángulo y una imagen."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    img = Image.new("RGB", (120, 80), (30, 120, 200))
    ImageDraw.Draw(img).ellipse((10, 10, 110, 70), fill=(250, 200, 0))
    for i in range(1, 4):
        c.setFont("Helvetica-Bold", 16)
        c.drawString(72, 770, f"Documento normal - página {i}")
        c.setFont("Courier", 10)
        c.drawString(72, 740, "Línea en Courier para extracción de fuentes")
        c.drawImage(ImageReader(img), 72, 500, 120, 80)
        c.showPage()
    c.save()
    p = out / "normal.pdf"
    p.write_bytes(buf.getvalue())
    return p


def make_large(out: Path, pages: int = 500) -> Path:
    p = out / "large_500.pdf"
    p.write_bytes(_text_pdf(pages))
    return p


def make_rotated(out: Path) -> Path:
    """4 páginas con /Rotate 0, 90, 180, 270 y una en horizontal (letter)."""
    reader = PdfReader(io.BytesIO(_text_pdf(4, letter, "Rotada")))
    w = PdfWriter()
    for page, angle in zip(reader.pages, (0, 90, 180, 270)):
        page.rotate(angle)
        w.add_page(page)
    p = out / "rotated.pdf"
    with p.open("wb") as f:
        w.write(f)
    return p


def make_protected(out: Path) -> Path:
    """Cifrado AES-256 con contraseña de usuario y de propietario."""
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(_text_pdf(2, prefix="Protegido"))))
    w.encrypt(user_password=USER_PWD, owner_password=OWNER_PWD, algorithm="AES-256")
    p = out / "protected.pdf"
    with p.open("wb") as f:
        w.write(f)
    return p


def make_damaged(out: Path) -> tuple[Path, Path]:
    """Dos casos: tabla xref corrupta (reparable) y archivo truncado."""
    data = bytearray(_text_pdf(3, prefix="Dañado"))
    idx = data.rfind(b"startxref")
    bad_xref = data[:idx] + b"startxref\n999999\n%%EOF\n"
    p1 = out / "damaged_xref.pdf"
    p1.write_bytes(bytes(bad_xref))
    p2 = out / "damaged_truncated.pdf"
    p2.write_bytes(bytes(data[: len(data) // 2]))
    return p1, p2


def make_scanned(out: Path) -> Path:
    """2 páginas solo-imagen (sin capa de texto), simulando un escaneo."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for i in range(1, 3):
        img = Image.new("L", (1240, 1754), 245)
        d = ImageDraw.Draw(img)
        for y in range(150, 1600, 40):
            d.line((120, y, 1100, y), fill=60, width=3)
        d.text((120, 80), f"ESCANEO {i}", fill=0)
        c.drawImage(ImageReader(img), 0, 0, *A4)
        c.showPage()
    c.save()
    p = out / "scanned.pdf"
    p.write_bytes(buf.getvalue())
    return p


def make_signed(out: Path) -> Path:
    """Campo de firma /Sig con /ByteRange y /Contents.

    Firma estructural (no criptográficamente válida): sirve para probar la
    detección de firmas y el aviso de invalidación al editar.
    """
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(_text_pdf(1, prefix="Firmado"))))
    sig = DictionaryObject({
        NameObject("/Type"): NameObject("/Sig"),
        NameObject("/Filter"): NameObject("/Adobe.PPKLite"),
        NameObject("/SubFilter"): NameObject("/adbe.pkcs7.detached"),
        NameObject("/ByteRange"): ArrayObject([NumberObject(0)] * 4),
        NameObject("/Contents"): ByteStringObject(b"\x00" * 64),
        NameObject("/Name"): TextStringObject("Fixture QA"),
    })
    field = DictionaryObject({
        NameObject("/FT"): NameObject("/Sig"),
        NameObject("/T"): TextStringObject("Firma1"),
        NameObject("/V"): w._add_object(sig),
        NameObject("/Type"): NameObject("/Annot"),
        NameObject("/Subtype"): NameObject("/Widget"),
        NameObject("/Rect"): ArrayObject([NumberObject(0)] * 4),
        NameObject("/F"): NumberObject(132),
        NameObject("/P"): w.pages[0].indirect_reference,
    })
    ref = w._add_object(field)
    w.pages[0][NameObject("/Annots")] = ArrayObject([ref])
    w._root_object[NameObject("/AcroForm")] = DictionaryObject({
        NameObject("/Fields"): ArrayObject([ref]),
        NameObject("/SigFlags"): NumberObject(3),
    })
    p = out / "signed.pdf"
    with p.open("wb") as f:
        w.write(f)
    return p


def make_text_fullfont(out: Path) -> Path:
    """1 página con una TTF incrustada COMPLETA (sin subconjunto), vía PyMuPDF."""
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page(width=A4[0], height=A4[1])
    page.insert_font(fontname="F1", fontfile=str(find_ttf()))
    for i, line in enumerate(FONT_TEXT):
        page.insert_text((72, 100 + 30 * i), line, fontname="F1", fontsize=16)
    p = out / "text_fullfont.pdf"
    doc.save(p)
    return p


def make_text_subset(out: Path) -> Path:
    """1 página con la misma TTF incrustada como SUBCONJUNTO (prefijo ABCDEF+), vía reportlab."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    pdfmetrics.registerFont(TTFont("QASubset", str(find_ttf())))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont("QASubset", 16)
    for i, line in enumerate(FONT_TEXT):
        c.drawString(72, A4[1] - 100 - 30 * i, line)
    c.showPage()
    c.save()
    p = out / "text_subset.pdf"
    p.write_bytes(buf.getvalue())
    return p


def make_scanned_text(out: Path) -> Path:
    """1 página solo-imagen (200 ppp, sin capa de texto) con SCAN_TEXT conocido, para OCR."""
    w, h = 1654, 2339  # A4 a 200 ppp
    img = Image.new("L", (w, h), 250)
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(str(find_ttf()), 48)
    for i, line in enumerate(SCAN_TEXT):
        d.text((160, 200 + 90 * i), line, fill=10, font=font)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawImage(ImageReader(img), 0, 0, *A4)
    c.showPage()
    c.save()
    p = out / "scanned_text.pdf"
    p.write_bytes(buf.getvalue())
    return p


# Fase 3: unir/dividir/extraer, comprimir, exportar a imágenes y Word.
TOC = [[1, "Capítulo 1", 1], [2, "Sección 1.1", 2], [1, "Capítulo 2", 3],
       [2, "Sección 2.1", 4], [3, "Detalle 2.1.1", 5], [1, "Anexo", 6]]
WORD_TITLE = "Informe de prueba"
WORD_PARAS = ["Primer párrafo con acentos: canción, pingüino, año.",
              "Segundo párrafo para comprobar que el texto llega a Word."]
WORD_TABLE = [["Producto", "Cantidad", "Precio"], ["Router", "2", "350"], ["Switch", "1", "420"]]


def make_bookmarks(out: Path) -> Path:
    """6 páginas con marcadores en 3 niveles (TOC) y un enlace interno de la página 1 a la 5."""
    import pymupdf
    doc = pymupdf.open("pdf", _text_pdf(6, prefix="Marcador pág."))
    doc.set_toc(TOC)
    doc[0].insert_link({"kind": pymupdf.LINK_GOTO, "page": 4,
                        "from": pymupdf.Rect(72, 300, 272, 330)})
    p = out / "bookmarks.pdf"
    doc.save(p)
    return p


def make_merge_set(out: Path) -> list[Path]:
    """Tres PDFs distintos para unir: A4 vertical (3 pág.), carta horizontal (2) y A4 rotada 90° (1)."""
    import pymupdf
    a = out / "merge_a.pdf"
    a.write_bytes(_text_pdf(3, A4, "Documento A pág."))
    b = out / "merge_b.pdf"
    b.write_bytes(_text_pdf(2, (letter[1], letter[0]), "Documento B pág."))
    doc = pymupdf.open("pdf", _text_pdf(1, A4, "Documento C pág."))
    doc[0].set_rotation(90)
    c = out / "merge_c.pdf"
    doc.save(c)
    return [a, b, c]


def make_photos(out: Path) -> Path:
    """3 páginas con imágenes grandes (Flate, 2480x3508 = A4 a 300 ppp) para comprimir/exportar."""
    import pymupdf
    doc = pymupdf.open()
    w, h = 2480, 3508
    for i in range(3):
        img = Image.radial_gradient("L").resize((w, h)).convert("RGB")
        d = ImageDraw.Draw(img)
        for k in range(0, w, 160):
            d.ellipse((k, (k * (i + 2)) % h, k + 300, (k * (i + 2)) % h + 300),
                      fill=((40 * i) % 255, k % 255, 200 - (k % 200)))
        buf = io.BytesIO()
        img.save(buf, "PNG")
        page = doc.new_page(width=A4[0], height=A4[1])
        page.insert_image(page.rect, stream=buf.getvalue())
        page.insert_text((72, 60), f"Foto {i + 1}", fontsize=18)
    p = out / "photos.pdf"
    doc.save(p, deflate=True)
    return p


def make_word_layout(out: Path) -> Path:
    """1 página con título, párrafos, una tabla con bordes y una imagen: para exportar a Word."""
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Image as RLImage, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    pdfmetrics.registerFont(TTFont("QAWord", str(find_ttf())))
    st = getSampleStyleSheet()
    for k in ("Title", "BodyText"):
        st[k].fontName = "QAWord"
    img = Image.new("RGB", (300, 150), (30, 120, 200))
    ImageDraw.Draw(img).rectangle((40, 40, 260, 110), fill=(250, 200, 0))
    ib = io.BytesIO()
    img.save(ib, "PNG")
    ib.seek(0)
    t = Table(WORD_TABLE)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 1, colors.black),
                           ("FONTNAME", (0, 0), (-1, -1), "QAWord")]))
    p = out / "word_layout.pdf"
    SimpleDocTemplate(str(p), pagesize=A4).build(
        [Paragraph(WORD_TITLE, st["Title"])] + [Paragraph(x, st["BodyText"]) for x in WORD_PARAS]
        + [Spacer(1, 12), t, Spacer(1, 12), RLImage(ib, 150, 75)])
    return p


def make_all(out: Path = OUT) -> dict[str, Path]:
    out.mkdir(parents=True, exist_ok=True)
    d1, d2 = make_damaged(out)
    return {
        "normal": make_normal(out),
        "large": make_large(out),
        "rotated": make_rotated(out),
        "protected": make_protected(out),
        "damaged_xref": d1,
        "damaged_truncated": d2,
        "scanned": make_scanned(out),
        "signed": make_signed(out),
        "text_fullfont": make_text_fullfont(out),
        "text_subset": make_text_subset(out),
        "scanned_text": make_scanned_text(out),
        "bookmarks": make_bookmarks(out),
        **{p.stem: p for p in make_merge_set(out)},
        "photos": make_photos(out),
        "word_layout": make_word_layout(out),
    }


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT
    for name, path in make_all(target).items():
        print(f"{name}: {path} ({path.stat().st_size} bytes)")
