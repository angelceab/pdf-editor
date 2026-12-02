# Interfaz core ↔ ui (v1)

```python
class DocumentService:
    def open(path: str, password: str | None = None) -> None   # raises PdfPasswordRequired, PdfOpenError
    def close() -> None
    page_count: int
    def page_size(index: int) -> tuple[float, float]           # puntos PDF, considerando rotación
    def render_page(index: int, zoom: float) -> RenderedPage    # RenderedPage(width, height, stride, samples: bytes RGB)
    def rotate_page(index: int, degrees: int) -> None           # múltiplos de 90
    def delete_pages(indexes: list[int]) -> None
    def insert_blank_page(index: int, size=None) -> None
    def insert_pages_from(path: str, at: int) -> None
    def move_page(src: int, dst: int) -> None
    def undo() -> bool; def redo() -> bool; can_undo: bool; can_redo: bool
    def save_as(path: str) -> None                              # nunca escribe sobre el original salvo overwrite=True
    is_modified: bool
    has_signatures: bool                                        # UI debe advertir antes de editar
```
Coordenadas: siempre en puntos PDF; la UI convierte con `zoom`. Métodos thread-safe para render (lectura); mutaciones solo desde un hilo.


# AnnotationService (v2, T-103)

Fuente: docstring de `core/annotations.py`.

```
Texto agregado y formas como anotaciones editables (T-103).

Interfaz para la UI (coordenadas en puntos PDF, origen arriba-izquierda):

    ann = AnnotationService(document_service)
    ann.add_text(page, rect, text, fontsize=12, color=(0,0,0)) -> id
    ann.add_shape(page, kind, rect, color=(1,0,0), fill=None, width=1.5) -> id
        kind: "rect" | "ellipse" | "line" | "arrow" | "highlight"
        line/arrow: rect = (x0, y0, x1, y1) son los extremos inicio -> fin
    ann.move(id, dx, dy); ann.update(id, **campos_de_AnnSpec); ann.delete(id)
    ann.list(page) -> list[AnnSpec]; ann.get(id) -> AnnSpec | None
    ann.export_flattened(path)  # copia con las anotaciones fijadas al contenido

Cada mutación es un paso de undo/redo del DocumentService.
```
