"""Smoke test del ejecutable congelado (se omite si no hay build: ./build_scripts/build_linux.sh)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pymupdf
import pytest

ROOT = Path(__file__).resolve().parents[2]
EXE = ROOT / "dist" / "PDFEditor" / ("PDFEditor.exe" if sys.platform == "win32" else "PDFEditor")


@pytest.mark.skipif(not EXE.exists(), reason="no hay build en dist/ (ejecuta build_scripts/build_linux.sh)")
def test_frozen_binary_opens_and_saves(pdf_normal, tmp_path):
    out, res = tmp_path / "out.pdf", tmp_path / "res.json"
    env = {"HOME": str(tmp_path), "PATH": "/nonexistent", "QT_QPA_PLATFORM": "offscreen"}  # sin Python en PATH
    r = subprocess.run([str(EXE), "--smoke-test", str(pdf_normal), str(out), str(res)],
                       env=env, capture_output=True, text=True, timeout=120)
    data = json.loads(res.read_text(encoding="utf-8"))
    assert r.returncode == 0 and data["ok"], data.get("traceback", r.stderr)
    assert data["frozen"] is True
    d = pymupdf.open(str(out))
    assert d.page_count == data["pages"] and d[0].rotation == 90
