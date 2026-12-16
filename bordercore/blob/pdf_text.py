"""Read a PDF for Blob chat when the search index has no usable text."""

import hashlib
import json
import logging
import subprocess
import sys
from pathlib import Path

from botocore.exceptions import BotoCoreError, ClientError

from django.conf import settings
from django.core.cache import cache

from blob.models import Blob
from lib.aws import s3_read_object

log = logging.getLogger(__name__)

# Limit synchronous work in the streaming request, especially for scanned books.
MAX_PDF_BYTES = 25 * 1024 * 1024
# Leave headroom for first-time OCR on the two-vCPU web host.
EXTRACTION_SECONDS = 45


def _extract_pdf_text(pdf: bytes) -> tuple[str, bool]:
    """Run the virtualenv's PDF reader with a hard deadline and retain completed pages."""
    worker = Path(__file__).with_name("pdf_text_worker.py")
    try:
        result = subprocess.run(
            [sys.executable, "-I", str(worker)], input=pdf, capture_output=True,
            env={"OMP_THREAD_LIMIT": "1"}, timeout=EXTRACTION_SECONDS, check=True,
        )
        output = result.stdout
        complete = True
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as exc:
        log.warning("PDF extraction stopped before completion: %s", exc)
        output = exc.stdout or b""
        complete = False

    # A timeout may interrupt the final line. Native text arrives before OCR.
    pages = dict(json.loads(line) for line in output.split(b"\n")[:-1])
    text = "\n\n".join(f"Page {number}:\n{pages[number]}" for number in sorted(pages))
    return text, complete


def get_pdf_file_text(blob: Blob) -> str:
    """Cache successful extractions by owner and file revision, never by name."""
    key = blob.s3_key
    if not key or not blob.sha1sum:
        return ""
    cache_key = f"pdf-chat:{blob.user_id}:{blob.uuid}:{blob.sha1sum}"
    cached = cache.get(cache_key)
    if cached:
        return str(cached)

    try:
        pdf = s3_read_object(settings.AWS_STORAGE_BUCKET_NAME, key, max_bytes=MAX_PDF_BYTES)
        if hashlib.sha1(pdf).hexdigest() != blob.sha1sum:
            log.warning("PDF file changed for blob %s", blob.uuid)
            return ""
        text, complete = _extract_pdf_text(pdf)
    except (BotoCoreError, ClientError, OSError, ValueError):
        log.warning("Could not extract PDF text for blob %s", blob.uuid, exc_info=True)
        return ""

    if text and complete:
        cache.set(cache_key, text, timeout=86400)
    elif text:
        return f"[Only part of this PDF could be read.]\n{text}"
    return text
