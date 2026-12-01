"""Mide apertura y RAM de un PDF en un proceso limpio. Uso: measure_open.py <pdf>
Imprime JSON. RSS leído de /proc/self/status (Linux), pico con resource.ru_maxrss."""
import json
import resource
import sys
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))


def rss_mb() -> float:
    for line in open("/proc/self/status"):
        if line.startswith("VmRSS:"):
            return int(line.split()[1]) / 1024
    return -1.0


from pdfeditor.core.document import DocumentService  # noqa: E402

pdf = sys.argv[1]
base = rss_mb()
tracemalloc.start()
svc = DocumentService()
t0 = time.perf_counter()
svc.open(pdf)
t_open = time.perf_counter() - t0
after_open = rss_mb()
t0 = time.perf_counter()
for i in (0, 250, 499):
    svc.render_page(i, 1.0)
t_render3 = time.perf_counter() - t0
after_render = rss_mb()
t0 = time.perf_counter()
for i in range(svc.page_count):
    svc.render_page(i, 0.2)
t_thumbs = time.perf_counter() - t0
after_all = rss_mb()
py_peak = tracemalloc.get_traced_memory()[1] / 1024 / 1024
print(json.dumps({
    "pages": svc.page_count,
    "t_open_s": round(t_open, 4),
    "t_render_3pages_s": round(t_render3, 4),
    "t_render_all_thumbs_s": round(t_thumbs, 3),
    "rss_base_mb": round(base, 1),
    "rss_after_open_mb": round(after_open, 1),
    "rss_after_3_renders_mb": round(after_render, 1),
    "rss_after_all_thumbs_mb": round(after_all, 1),
    "rss_peak_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
    "tracemalloc_python_peak_mb": round(py_peak, 2),
}))
