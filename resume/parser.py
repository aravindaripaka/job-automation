"""
Parse PDF or DOCX resume into structured text for Claude to work with.
"""
from pathlib import Path


def parse_resume(path: str) -> str:
    """Returns full resume text from PDF or DOCX."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Resume not found: {path}")

    suffix = p.suffix.lower()
    if suffix == ".pdf":
        return _parse_pdf(p)
    elif suffix in (".docx", ".doc"):
        return _parse_docx(p)
    else:
        raise ValueError(f"Unsupported resume format: {suffix}. Use PDF or DOCX.")


def _parse_pdf(path: Path) -> str:
    import fitz  # pymupdf
    doc = fitz.open(str(path))
    text = ""
    for page in doc:
        text += page.get_text()
    doc.close()
    return text.strip()


def _parse_docx(path: Path) -> str:
    from docx import Document
    doc = Document(str(path))
    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
    return "\n".join(paragraphs)
