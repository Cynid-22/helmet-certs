import html
import io

from pypdf import PdfReader

PDF_MAGIC = b"%PDF-"
MAX_PDF_PAGES = 10
HEADING_LINES = 3


def is_pdf(body: bytes, content_type: str) -> bool:
    return body.startswith(PDF_MAGIC) or "pdf" in content_type.lower()


def pdf_as_html(body: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(body))
        pages = [page.extract_text() or "" for page in reader.pages[:MAX_PDF_PAGES]]
        title = (reader.metadata.title if reader.metadata else None) or ""
    except Exception:
        return "<html><body></body></html>"
    lines = [line.strip() for page in pages for line in page.splitlines() if line.strip()]
    heading = " ".join(lines[:HEADING_LINES])
    paragraphs = "".join(f"<p>{html.escape(line)}</p>" for line in lines[HEADING_LINES:])
    return (
        f"<html><head><title>{html.escape(title.strip() or heading)}</title></head>"
        f"<body><h1>{html.escape(heading)}</h1>{paragraphs}</body></html>"
    )
