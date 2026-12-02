"""Mide apertura y RAM de un PDF en un proceso limpio. Uso: measure_open.py <pdf>
Imprime JSON. RSS: /proc/self/status en Linux, GetProcessMemoryInfo en Windows."""
import json
import sys
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

    def _pmc() -> _PMC:
        c = _PMC()
        c.cb = ctypes.sizeof(c)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.GetCurrentProcess.argtypes = []
        fn = k32.K32GetProcessMemoryInfo
        fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PMC), wintypes.DWORD]
        fn.restype = wintypes.BOOL
        if not fn(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
            raise ctypes.WinError(ctypes.get_last_error())
        return c

    def rss_mb() -> float:
        return _pmc().WorkingSetSize / 1024 / 1024

    def peak_mb() -> float:
        return _pmc().PeakWorkingSetSize / 1024 / 1024
else:
    import resource

    def rss_mb() -> float:
        for line in open("/proc/self/status"):
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024
        return -1.0

    def peak_mb() -> float:
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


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
    "rss_peak_mb": round(peak_mb(), 1),
    "tracemalloc_python_peak_mb": round(py_peak, 2),
}))
