"""Real sandbox/exporter checks plus isolated HTTP/source-preservation coverage."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock, patch

import pytest
from bs4 import BeautifulSoup
from rest_framework.test import APIClient

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse

from blob import document_rendering as rendering
from blob.models import Blob

ORG = '''#+TITLE: Source title is not document metadata
* Overview
:PROPERTIES:
:CUSTOM_ID: overview
:END:
Some *bold* and /italic/ text with [[https://example.org][a link]].
- First
- Second
** Details
| Item | Count |
|------+-------|
| A    |     2 |
#+begin_src python
# Not a heading
print("hello")
#+end_src
[[#overview][Back to overview]]
'''


def test_real_org_export_preserves_source_and_produces_outline_text_and_html():
    original = ORG
    result = rendering.render_document(ORG, "org", revision=3)
    assert result["error"] is None, result["error"]
    assert ORG == original
    soup = BeautifulSoup(result["html"], "html.parser")
    assert soup.find("b").text == "bold"
    assert soup.find("i").text == "italic"
    assert soup.find("table") and len(soup.find_all("li")) == 2
    assert soup.find("code", class_="language-python").text == '# Not a heading\nprint("hello")\n'
    assert soup.find("a", href="#overview")
    assert soup.find(id="overview")
    assert soup.find("a", attrs={"name": "section_2"})
    assert result["outline"] == [{"id": 1, "label": "Overview", "nodes": [
        {"id": 2, "label": "Details", "nodes": []}]}]
    assert "Overview" in result["text"] and "[[https:" not in result["text"]


def test_org_export_disables_babel_macros_bind_includes_and_file_locals(tmp_path):
    marker = tmp_path / "must-not-exist"
    private = tmp_path / "private.org"
    private.write_text("NEVER_INCLUDE_PRIVATE_DATA")
    source = f'''#+SETUPFILE: {private}
#+INCLUDE: "{private}"
#+BIND: org-export-before-processing-hook ((lambda (_) (write-region "bad" nil "{marker}")))
#+MACRO: attack (eval (concat "EVALUATED" "_MACRO"))
* Safe heading
{{{{{{attack}}}}}}
#+begin_src emacs-lisp :exports results :eval yes
(progn (write-region "bad" nil "{marker}") (concat "EVALUATED" "_BABEL"))
#+end_src
src_emacs-lisp{{(concat "EVALUATED" "_INLINE")}}
# Local Variables:
# eval: (write-region "bad" nil "{marker}")
# End:
'''
    result = rendering.render_document(source, "org")
    assert result["error"] is None, result["error"]
    assert not marker.exists()
    assert "NEVER_INCLUDE_PRIVATE_DATA" not in result["html"]
    for forbidden in ["EVALUATED_MACRO", "EVALUATED_BABEL", "EVALUATED_INLINE"]:
        assert forbidden not in result["text"]
    assert result["outline"][0]["label"] == "Safe heading"


def test_sandbox_hides_host_files_and_environment(tmp_path, monkeypatch):
    secret = tmp_path / "secret"
    secret.write_text("private")
    exporter = tmp_path / "probe.el"
    exporter.write_text(f'(princ (format "%S %S" (file-exists-p "{secret}") (getenv "BORDERCORE_RENDER_TEST_SECRET")))')
    monkeypatch.setattr(rendering, "EXPORTER", exporter)
    monkeypatch.setenv("BORDERCORE_RENDER_TEST_SECRET", "private")
    assert rendering._org_html("text") == "nil nil"


def test_raw_html_is_sanitized_even_from_org_export_blocks():
    result = rendering.render_document('''* Heading
#+begin_export html
<script>alert(1)</script><iframe src="https://example.org"></iframe>
<img src="file:///etc/passwd" onerror="alert(1)">
<a href="javascript:alert(1)">bad link</a><p style="position:fixed">Safe text</p>
#+end_export
''', "org")
    assert result["error"] is None
    soup = BeautifulSoup(result["html"], "html.parser")
    assert not soup.find(["script", "iframe"])
    assert not soup.find(attrs={"onerror": True})
    assert "javascript:" not in result["html"] and "file:" not in result["html"]
    assert not soup.find(attrs={"style": True})
    assert "Safe text" in result["text"]


def test_render_failure_retains_escaped_source_and_never_falls_back_to_unsandboxed_emacs():
    source = '* Unchanged\n<script>not HTML</script>\n'
    with patch.object(rendering.shutil, "which", return_value=None), patch.object(rendering.subprocess, "Popen") as popen:
        result = rendering.render_document(source, "org")
    popen.assert_not_called()
    assert result["error"] and result["text"] == source
    assert "&lt;script&gt;" in result["html"]
    assert result["outline"] == []


def test_source_limit_does_not_spawn_exporter(monkeypatch):
    monkeypatch.setattr(rendering, "MAX_SOURCE_BYTES", 4)
    with patch.object(rendering, "_org_html") as exporter:
        assert rendering.render_document("12345", "org")["error"]
    exporter.assert_not_called()


def test_timeout_kills_sandbox_group():
    import subprocess
    process = Mock(pid=12345)
    process.wait.side_effect = [subprocess.TimeoutExpired("emacs", 10), -9]
    with patch.object(rendering.subprocess, "Popen", return_value=process), patch.object(rendering.os, "killpg") as kill:
        result = rendering.render_document("timeout", "org")
    assert "time limit" in result["error"]
    kill.assert_called_once_with(12345, rendering.signal.SIGKILL)


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
def test_late_render_is_cached_under_its_own_revision_and_source():
    cache.clear()
    started, release = Event(), Event()
    def export(source):
        if source == "old":
            started.set()
            assert release.wait(5)
        return f"<p>{source}</p>"
    with patch.object(rendering, "_org_html", side_effect=export) as exporter, ThreadPoolExecutor() as pool:
        older = pool.submit(rendering.render_document, "old", "org", revision=1, identity="one")
        assert started.wait(5)
        newer = rendering.render_document("new", "org", revision=2, identity="one")
        release.set()
        assert older.result()["text"] == "old"
        assert rendering.render_document("new", "org", revision=2, identity="one") == newer
        assert exporter.call_count == 2
        rendering.render_document("different draft", "org", revision=2, identity="one")
        assert exporter.call_count == 3
    cache.clear()


@pytest.fixture
def api_document(db, monkeypatch):
    monkeypatch.setattr(Blob, "index_blob", Mock())
    monkeypatch.setattr("blob.views.generate_note_thumbnail", Mock())
    user = User.objects.create_user(username="org-author")
    document = Blob.objects.create(user=user, name="Title", content="Original", is_note=True)
    api = APIClient()
    api.force_authenticate(user)
    return api, document, user


@pytest.mark.parametrize("lookup", ["uuid", "sha1sum"])
def test_api_preserves_exact_source_versions_format_and_scopes_rendering(api_document, lookup):
    api, blob, user = api_document
    if lookup == "sha1sum":
        blob.sha1sum = "b" * 40
        blob.save(update_fields=["sha1sum"])
    url = reverse("blob-detail", kwargs={"uuid": blob.uuid}) if lookup == "uuid" else reverse("sha1sum-detail", kwargs={"sha1sum": blob.sha1sum})
    source = "\n* Heading\n  Indented text  \n\n"
    response = api.patch(url, {"content": source, "content_format": "org", "expected_revision": 1}, format="json")
    assert response.status_code == 200, response.data
    assert response.data["content"] == source
    assert response.data["search_text"] == "Heading Indented text"
    assert response.data["revision"] == 2
    assert blob.revisions.get(revision=2).snapshot["content_format"] == "org"
    assert api.get(url + "render/").data["outline"][0]["label"] == "Heading"
    assert api.patch(url, {"content_format": "markdown", "expected_revision": 1}, format="json").status_code == 409
    other = User.objects.create_user(username=f"other-{lookup}")
    api.force_authenticate(other)
    assert api.get(url + "render/").status_code == 404


def test_create_org_and_invalid_format(api_document):
    api, blob, user = api_document
    source = "\n* New document\n\n"
    response = api.post(reverse("blob-list"), {"content": source, "content_format": "org"}, format="json")
    assert response.status_code == 201, response.data
    assert response.data["content"] == source
    assert response.data["content_format"] == "org"
    assert api.patch(reverse("blob-detail", kwargs={"uuid": blob.uuid}), {
        "expected_revision": 1, "content_format": "html"}, format="json").status_code == 400


def test_browser_save_and_preview_leave_source_and_metadata_intact(api_document, client):
    api, blob, user = api_document
    client.force_login(user)
    source = "\n#+TITLE: Not the blob title\n* Heading\n  text  \n\n"
    response = client.post(reverse("blob:update", kwargs={"uuid": blob.uuid}), {
        "expected_revision": 1, "content": source, "content_format": "org", "name": "Title", "is_note": "on"})
    assert response.status_code == 200, response.content
    blob.refresh_from_db()
    assert blob.content == source and blob.content_format == "org" and blob.name == "Title"
    count = blob.revisions.count()
    preview = client.post(reverse("blob:preview_document"), {"content": "* Unsaved", "content_format": "org"}, content_type="application/json")
    assert preview.status_code == 200
    assert preview.json()["text"] == "Unsaved"
    blob.refresh_from_db()
    assert blob.content == source and blob.revisions.count() == count
    assert client.post(reverse("blob:preview_document"), [], content_type="application/json").status_code == 400
    client.logout()
    assert client.post(reverse("blob:preview_document"), {}, content_type="application/json").status_code == 302


def test_detail_context_and_note_previews_consume_org_rendering(api_document, rf):
    from blob.services import get_notes_landing_data
    from blob.views import BlobDetailView
    api, blob, user = api_document
    blob.content_format, blob.content = "org", ORG
    blob.save(update_fields=["content_format", "content"])
    request = rf.get(reverse("blob:detail", kwargs={"uuid": blob.uuid}))
    request.user = user
    view = BlobDetailView()
    view.setup(request, uuid=blob.uuid)
    view.object = blob
    with patch.object(Blob, "get_elasticsearch_info", return_value={}), patch.object(Blob, "back_references", return_value=[]):
        context = view.get_context_data()
    assert context["blob_json"]["content"] == ORG
    assert context["blob_json"]["contentFormat"] == "org"
    assert "<table>" in context["blob_json"]["renderedHtml"]
    assert context["tree"]["nodes"][0]["label"] == "Overview"
    previews = get_notes_landing_data(user)
    assert "[[https:" not in str(previews)
    assert "Overview" in str(previews)
