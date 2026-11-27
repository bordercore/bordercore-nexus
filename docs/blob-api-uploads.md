# Upload files through the blob API

Send an authenticated `multipart/form-data` request to `POST /api/blobs/`
with a `file` part. JSON note creation remains supported. For example, with
`bordercore_api_token` already populated securely:

```bash
curl --fail-with-body --silent --show-error \
  -H "Authorization: Token $bordercore_api_token" \
  --form 'file=@/path/to/manual.pdf;type=application/pdf' \
  --form-string 'name=Anker PowerConf C200 User Manual' \
  --form-string 'note=Source: https://lp.ankerjapan.com/hubfs/aoos/manual/A3369Manual.pdf' \
  --form-string 'tags=manuals' \
  --form-string 'tags=webcams' \
  https://www.bordercore.com/api/blobs/
```

Let curl set the multipart content type and boundary. Repeat `tags` for multiple
tag names. Other editable metadata fields use the same names as JSON requests.
Omit `is_note` or set it to false for file uploads.

A successful response is HTTP 201 with the server-generated UUID, revision,
and metadata. `file` remains the filename string, not a download URL. The file
uses the existing blob storage and indexing pipeline; the initial document
revision records metadata, not file bytes. The checksum is computed from the
uploaded bytes, overriding any supplied `sha1sum`.

Empty files, reserved cover-image filenames, and uploads marked as notes return
HTTP 400. An identical file already owned by the caller also returns HTTP 400,
before writing to storage. Duplicate checking is scoped to the caller; another
user's files are neither exposed nor rejected as duplicates.

Uploads are supported only on creation through `/api/blobs/`. PUT and PATCH
reject file uploads, because document revisions do not preserve file bytes.
Existing metadata edits still require `expected_revision`; stale edits return
HTTP 409. The alternate SHA-1 endpoint retains its existing read-only file field.

This change needs no database migration. Test with disposable databases and
mocked storage, never with the production-backed local development settings.
