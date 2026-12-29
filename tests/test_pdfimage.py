"""Tests for agents_terminal.pdfimage."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from agents_terminal.docextract import DocumentError
from agents_terminal import pdfimage


def _write_minimal_pdf(path: Path, pages: int = 1) -> None:
    """Smallest valid PDF with blank pages."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{' '.join(['3 0 R'] * pages)}] /Count {pages} >>".encode(),
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << >> >>",
        b"<< /Length 0 >>\nstream\n\nendstream",
    ]
    body = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(body))
        body += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(body)
    body += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        body += f"{off:010d} 00000 n \n".encode()
    body += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    ).encode()
    path.write_bytes(bytes(body))


@pytest.fixture()
def pdf_file(tmp_path: Path) -> Path:
    pdf = tmp_path / "blank.pdf"
    _write_minimal_pdf(pdf)
    return pdf


def test_no_rasterizer_raises_loud(monkeypatch: pytest.MonkeyPatch, pdf_file: Path, tmp_path: Path) -> None:
    monkeypatch.setattr(shutil, "which", lambda _tool: None)
    assert pdfimage.available_rasterizer() is None
    with pytest.raises(DocumentError, match="no PDF rasterizer available"):
        pdfimage.rasterize_pdf(pdf_file, tmp_path / "out")


def test_available_rasterizer_prefers_pdftoppm(monkeypatch: pytest.MonkeyPatch) -> None:
    present = {"pdftoppm", "osascript"}
    monkeypatch.setattr(shutil, "which", lambda tool: f"/usr/bin/{tool}" if tool in present else None)
    assert pdfimage.available_rasterizer() == "pdftoppm"


def test_rasterize_real_pdf(pdf_file: Path, tmp_path: Path) -> None:
    if pdfimage.available_rasterizer() is None:
        pytest.skip("no PDF rasterizer on this host")
    pages = pdfimage.rasterize_pdf(pdf_file, tmp_path / "out")
    assert len(pages) >= 1
    for page in pages:
        assert page.suffix == ".png"
        assert page.stat().st_size > 0


def test_all_pages_up_to_the_limit(tmp_path: Path) -> None:
    if pdfimage.available_rasterizer() is None:
        pytest.skip("no PDF rasterizer on this host")
    pdf = tmp_path / "three.pdf"
    _write_minimal_pdf(pdf, pages=3)
    assert len(pdfimage.rasterize_pdf(pdf, tmp_path / "all", max_pages=5)) == 3
    assert len(pdfimage.rasterize_pdf(pdf, tmp_path / "two", max_pages=2)) == 2
