"""Blob chat uses the current user's saved text and indexed PDF attachment."""

import hashlib
import subprocess
from io import BytesIO
from unittest.mock import patch

import pytest
from elasticsearch import ConnectionTimeout
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from django.contrib.auth.models import User
from django.test import RequestFactory, override_settings

from blob.models import Blob
from blob.pdf_text import get_pdf_file_text
from blob.views import chat


@pytest.fixture(autouse=True)
def read_pdf():
    with patch("blob.pdf_text.s3_read_object", side_effect=OSError("Unavailable")) as read:
        yield read


@pytest.fixture
def pdf():
    return Blob(user=User(pk=42), file="report.PDF", sha1sum="a" * 40, content="My annotation")


@pytest.fixture
def completion():
    with patch("blob.services.OpenAI") as client:
        create = client.return_value.chat.completions.create
        create.return_value = [{"choices": [{"delta": {"content": "The answer."}}]}]
        yield create


def ask(blob, question="What was the outcome?"):
    request = RequestFactory().post("/chat/", {"blob_uuid": str(blob.uuid), "content": question})
    request.user = blob.user
    with patch.object(Blob.objects, "get", return_value=blob) as get:
        result = b"".join(chat(request).streaming_content).decode()
        get.assert_called_once_with(uuid=str(blob.uuid), user=blob.user)
        return result


def prompt(completion):
    messages = completion.call_args.kwargs["messages"]
    return "\n".join(message["content"] for message in messages if message["role"] == "user")


@pytest.mark.parametrize("saved_text", ["My annotation", ""])
def test_pdf_chat_uses_current_attachment_and_saved_text(pdf, mock_elasticsearch, completion, saved_text, read_pdf):
    pdf.content = saved_text
    mock_elasticsearch.search.return_value = {"hits": {"hits": [
        {"_source": {"attachment": {"content": "Findings from the PDF"}}}
    ]}}

    assert ask(pdf) == "The answer."
    read_pdf.assert_not_called()
    filters = mock_elasticsearch.search.call_args.kwargs["query"]["bool"]["filter"]
    assert {"term": {"user_id": pdf.user_id}} in filters
    assert {"term": {"uuid": str(pdf.uuid)}} in filters
    assert {"term": {"sha1sum": pdf.sha1sum}} in filters
    assert "What was the outcome?" in prompt(completion)
    assert "Findings from the PDF" in prompt(completion)
    if saved_text:
        assert saved_text in prompt(completion)


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
def test_scan_with_empty_indexed_content_uses_ocr_and_caches_per_revision(
    pdf, mock_elasticsearch, completion, read_pdf,
):
    mock_elasticsearch.search.return_value = {"hits": {"hits": [
        {"_source": {"attachment": {"content": ""}}}
    ]}}
    read_pdf.side_effect = None
    read_pdf.return_value = b"scanned file"
    pdf.sha1sum = hashlib.sha1(read_pdf.return_value).hexdigest()
    with patch("blob.pdf_text._extract_pdf_text", return_value=("Battery level instructions", True)) as extract:
        assert ask(pdf) == "The answer."
        assert "Battery level instructions" in prompt(completion)
        assert pdf.content in prompt(completion)
        assert ask(pdf) == "The answer."
        read_pdf.assert_called_once()
        extract.assert_called_once_with(read_pdf.return_value)
        pdf.sha1sum = "b" * 40
        assert get_pdf_file_text(pdf) == ""
        assert read_pdf.call_count == 2
        extract.assert_called_once()


def test_reads_scanned_and_native_pages_without_system_tools(pdf, read_pdf, completion, monkeypatch):
    monkeypatch.setenv("PATH", "")
    monkeypatch.setenv("TESSDATA_PREFIX", "/nonexistent")
    image = Image.new("RGB", (1000, 500), "white")
    ImageDraw.Draw(image).text((50, 180), "Battery level indicator", font=ImageFont.load_default(60), fill="black")
    data = BytesIO()
    document = Canvas(data, pagesize=(500, 250))
    document.drawImage(ImageReader(image), 0, 0, width=500, height=250)
    document.showPage()
    document.drawString(30, 100, "Native PDF text")
    document.save()
    read_pdf.side_effect = None
    read_pdf.return_value = data.getvalue()
    pdf.sha1sum = hashlib.sha1(read_pdf.return_value).hexdigest()

    assert ask(pdf) == "The answer."
    sent = prompt(completion)
    assert sent.index("Page 1:\nBattery level indicator") < sent.index("Page 2:\nNative PDF text")


def test_ocr_timeout_preserves_native_pages_without_caching_partial_results(pdf, read_pdf):
    read_pdf.side_effect = None
    read_pdf.return_value = b"mixed PDF"
    pdf.sha1sum = hashlib.sha1(read_pdf.return_value).hexdigest()
    with patch("blob.pdf_text.cache.set") as cache_set, patch("blob.pdf_text.subprocess.run") as run:
        run.side_effect = subprocess.TimeoutExpired(
            "pdf_text_worker", 1, output=b'[1, "First page"]\n[3, "Last page"]\n[2, "partial',
        )
        text = get_pdf_file_text(pdf)
        assert "Only part" in text
        assert "First page" in text and "Last page" in text
        cache_set.assert_not_called()


def test_non_pdf_chat_skips_attachment_lookup(pdf, mock_elasticsearch, completion):
    pdf.file.name = "report.txt"
    assert ask(pdf) == "The answer."
    mock_elasticsearch.search.assert_not_called()
    assert pdf.content in prompt(completion)


def test_pdf_chat_uses_saved_text_when_index_unavailable(pdf, mock_elasticsearch, completion):
    mock_elasticsearch.search.side_effect = ConnectionTimeout("timed out")
    answer = ask(pdf)
    assert "PDF" in answer
    assert "The answer." in answer
    assert pdf.content in prompt(completion)


@pytest.mark.parametrize("hits", [[], [{"_source": {}}], [{"_source": {"attachment": {"content": " \n"}}}]])
def test_pdf_chat_without_any_text_skips_model(pdf, mock_elasticsearch, completion, hits):
    pdf.content = ""
    mock_elasticsearch.search.return_value = {"hits": {"hits": hits}}
    assert "PDF" in ask(pdf)
    completion.assert_not_called()


def test_long_pdf_chat_can_find_late_passages(pdf, mock_elasticsearch, completion):
    # Common words in the question should not outweigh a rare match near the end.
    text = "The road is long. " * 40_000 + "The warranty lasts five years."
    mock_elasticsearch.search.return_value = {"hits": {"hits": [
        {"_source": {"attachment": {"content": text}}}
    ]}}

    ask(pdf, "How long is the warranty?")
    sent = prompt(completion)
    assert "The warranty lasts five years." in sent
    assert pdf.content in sent
    assert len(sent) < len(text) // 2
