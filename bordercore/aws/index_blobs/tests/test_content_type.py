"""Content detection and ingestion dispatch without production services."""
import base64
from unittest.mock import MagicMock

import pytest

from lib import elasticsearch_indexer as indexer

# Valid 1x1 WebP files generated with Pillow, covering all three first chunks.
WEBP_FILES = [
    "UklGRjoAAABXRUJQVlA4IC4AAADQAQCdASoBAAEAAUAmJaACdLoB+AADsAD+9Bi3/q0PlofLQ/hIf+Uq8FjdmwAA",
    "UklGRh4AAABXRUJQVlA4TBEAAAAvAAAAAAdQqFKUtv+BiOh/AAA=",
    "UklGRlYAAABXRUJQVlA4WAoAAAAQAAAAAAAAAAAAQUxQSAIAAAAAgFZQOCAuAAAA0AEAnQEqAQABAAFAJiWgAnS6AfgAA7AA/vQYt/6tD5aHy0P4SH/lKvBY3ZsAAA==",
]


@pytest.mark.parametrize("encoded", WEBP_FILES)
@pytest.mark.parametrize("generic_type", ["application/octet-stream", "binary/octet-stream"])
def test_detect_webp_with_old_magic_database(tmp_path, monkeypatch, encoded, generic_type):
    path = tmp_path / "image.bin"
    path.write_bytes(base64.b64decode(encoded))
    monkeypatch.setattr(indexer.magic, "from_file", lambda *a, **kw: generic_type)

    assert indexer.detect_content_type(str(path)) == "image/webp"


@pytest.mark.parametrize("data", [
    b"",
    b"RIFF\x00\x00\x00\x00WEBP",
    b"RIFF\x00\x00\x00\x00WEBPVP8",
    b"RIFF\x00\x00\x00\x00WAVEfmt ",
    b"RIFF\x00\x00\x00\x00AVI LIST",
    b"RIFF\x00\x00\x00\x00WEBPJUNK",
    b"not an image, despite its extension",
])
def test_generic_non_webp_stays_binary(tmp_path, monkeypatch, data):
    path = tmp_path / "misleading.webp"
    path.write_bytes(data)
    monkeypatch.setattr(indexer.magic, "from_file", lambda *a, **kw: "application/octet-stream")

    assert indexer.detect_content_type(str(path)) == "application/octet-stream"


@pytest.mark.parametrize("detected", ["image/jpeg", "image/png", "image/webp", "application/pdf"])
def test_preserve_specific_magic_result(monkeypatch, detected):
    monkeypatch.setattr(indexer.magic, "from_file", lambda *a, **kw: detected)
    # No fallback file read is needed for a specific type.
    assert indexer.detect_content_type("unused-file") == detected


@pytest.mark.parametrize("encoded", [*WEBP_FILES, None])
def test_ingestion_dispatches_only_detected_images(tmp_path, monkeypatch, encoded):
    """The actual indexing path must persist the MIME type and enqueue images."""
    blob_uuid = "11111111-1111-4111-8111-111111111111"
    payload = {
        "uuid": blob_uuid, "id": 1, "sha1sum": "test-digest",
        "user": {"id": 1}, "name": "Image", "content": "", "is_note": False,
        "tags": [], "file": "image.webp", "note": "", "importance": 0,
        "date": "", "created": "2026-01-01", "modified": "2026-01-01",
        "metadata": {},
    }
    contents = base64.b64decode(encoded) if encoded else b"plain binary data"
    article = MagicMock()
    enqueue_image = MagicMock()
    monkeypatch.setenv("EFS_DIR", str(tmp_path))
    monkeypatch.setattr(indexer, "get_elasticsearch_connection", MagicMock())
    monkeypatch.setattr(indexer, "get_blob_info", lambda **kw: payload)
    monkeypatch.setattr(indexer, "get_blob_contents_from_s3", lambda blob: contents)
    monkeypatch.setattr(indexer, "ESBlob", MagicMock(return_value=article))
    monkeypatch.setattr(indexer.magic, "from_file", lambda *a, **kw: "application/octet-stream")
    monkeypatch.setattr(indexer, "create_embeddings", MagicMock())
    monkeypatch.setattr(indexer, "create_image_embedding", enqueue_image)

    indexer.index_blob(uuid=blob_uuid)

    article.save.assert_called_once_with()
    if encoded:
        assert article.content_type == "image/webp"
        enqueue_image.assert_called_once_with(blob_uuid)
    else:
        assert article.content_type == "application/octet-stream"
        enqueue_image.assert_not_called()
    assert not list(tmp_path.iterdir())
