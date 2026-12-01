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
