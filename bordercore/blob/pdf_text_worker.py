"""Extract PDF pages in a separate Python process so OCR can be stopped safely."""

import json
import sys

import pymupdf
import tessdata


def main() -> None:
    """Emit each page as soon as it's ready, prioritizing native text over OCR."""
    pymupdf.set_messages(stream=sys.stderr)
    with pymupdf.open(stream=sys.stdin.buffer.read(), filetype="pdf") as document:
        scans = []
        for number, page in enumerate(document, start=1):
            text = page.get_textpage().extractText().strip()
            if text:
                print(json.dumps([number, text]), flush=True)
            else:
                scans.append(number)

        for number in scans:
            page = document[number - 1]
            # Bound the rendered image's longest side even for large page formats.
            dpi = int(1650 * 72 / max(page.rect.width, page.rect.height))
            if dpi < 1:
                continue
            text = page.get_textpage_ocr(
                full=True, dpi=min(dpi, 600), language="eng", tessdata=tessdata.data_path(),
            ).extractText().strip()
            if text:
                print(json.dumps([number, text]), flush=True)


if __name__ == "__main__":
    main()
