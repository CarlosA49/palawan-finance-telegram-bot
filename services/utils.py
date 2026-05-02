from __future__ import annotations

import base64
import hashlib
import mimetypes
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Tuple

import fitz  # PyMuPDF
from PIL import Image

SUPPORTED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
SUPPORTED_PDF_EXTS = {".pdf"}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def data_url_for_image(path: Path) -> str:
    mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    raw = path.read_bytes()
    return f"data:{mime};base64,{base64.b64encode(raw).decode('utf-8')}"


def convert_pdf_to_images(pdf_path: Path, out_dir: Path, max_pages: int = 3) -> List[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(str(pdf_path))
    image_paths: List[Path] = []
    for page_index in range(min(len(doc), max_pages)):
        page = doc.load_page(page_index)
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
        out_path = out_dir / f"{pdf_path.stem}_page_{page_index + 1}.jpg"
        pix.save(str(out_path))
        image_paths.append(out_path)
    doc.close()
    return image_paths


def prepare_input_as_images(file_path: Path, temp_dir: Path) -> Tuple[List[Path], str]:
    ext = file_path.suffix.lower()
    if ext in SUPPORTED_IMAGE_EXTS:
        return [file_path], "image"
    if ext in SUPPORTED_PDF_EXTS:
        return convert_pdf_to_images(file_path, temp_dir), "pdf"
    raise ValueError(f"Unsupported file type: {file_path.suffix}. Use image or PDF.")


def safe_stem(path: Path) -> str:
    return "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in path.stem)[:80]


def ensure_reasonable_image_size(path: Path, max_side: int = 2048) -> Path:
    """Downscale huge images for cost control while keeping OCR quality."""
    try:
        im = Image.open(path)
        width, height = im.size
        if max(width, height) <= max_side:
            return path
        scale = max_side / max(width, height)
        new_size = (int(width * scale), int(height * scale))
        im = im.resize(new_size)
        out = path.with_name(path.stem + "_resized.jpg")
        im.convert("RGB").save(out, "JPEG", quality=92)
        return out
    except Exception:
        return path
