"""HTTP yanıt yardımcıları."""

from __future__ import annotations

import unicodedata
from urllib.parse import quote

from flask import Response

_TR_ASCII = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def ascii_filename(filename: str) -> str:
    """Türkçe karakterleri sadeleştirip başlıkta güvenli bir dosya adı üretir."""
    folded = unicodedata.normalize("NFKD", filename.translate(_TR_ASCII)).encode("ascii", "ignore").decode("ascii")
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in folded)
    return safe.strip("_") or "dosya"


def content_disposition(filename: str, *, download: bool = False) -> str:
    """RFC 6266/5987 uyumlu Content-Disposition değeri.

    HTTP başlıkları latin-1 ile kodlanır; "Şubat" veya "Ağaoğlu" gibi adlar
    doğrudan yazılırsa gerçek sunucu bağlantıyı keser. ASCII yedek ad ve
    UTF-8 `filename*` birlikte gönderilir.
    """
    disposition = "attachment" if download else "inline"
    return f"{disposition}; filename=\"{ascii_filename(filename)}\"; filename*=UTF-8''{quote(filename, safe='')}"


def pdf_response(pdf_bytes: bytes, filename: str, *, download: bool = False) -> Response:
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": content_disposition(filename, download=download)},
    )
