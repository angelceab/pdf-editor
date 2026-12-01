"""Excepciones del motor PDF (contrato core ↔ ui)."""


class PdfError(Exception):
    """Base de errores del motor."""


class PdfOpenError(PdfError):
    """El archivo no existe, no es PDF o está dañado sin posibilidad de reparación."""


class PdfPasswordRequired(PdfError):
    """El documento está cifrado y falta la contraseña o es incorrecta."""


class PdfSaveError(PdfError):
    """No se pudo guardar (ruta inválida, sobrescritura no autorizada, E/S)."""


class NoDocumentError(PdfError):
    """Operación sin documento abierto."""
