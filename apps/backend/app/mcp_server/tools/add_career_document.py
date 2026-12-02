from pathlib import Path
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from app.database import db
from app.mcp_server.tools._shared import guard, read_document_bytes
from app.schemas.profile import MAX_DOCUMENT_CHARACTERS, MAX_DOCUMENTS, DocumentKind
from app.services.parser import parse_document


@guard
async def add_career_document(
    kind: DocumentKind = "resume",
    file_path: str | None = None,
    content: str | None = None,
    title: str | None = None,
) -> dict[str, Any]:
    """Add one source to the user's career file: an old resume, a cover letter, a posting of a job they held or want, or notes from talking to them.

    Pass file_path (PDF, DOCX, TXT or Markdown; it is converted to text) or content.
    Call it once per document; the user may have several of each kind.
    """
    if (file_path is None) == (content is None):
        raise ToolError("Pass exactly one of file_path or content.")
    filename: str | None = None
    if file_path is not None:
        path = Path(file_path).expanduser()
        if not path.is_file():
            raise ToolError(f"File not found: {file_path}")
        filename = path.name
        raw = await read_document_bytes(path)
        if path.suffix.lower() in (".txt", ".md", ".markdown"):
            content = raw.decode("utf-8", errors="replace")
        else:
            try:
                content = await parse_document(raw, filename)
            except Exception as e:  # noqa: BLE001 - any converter failure reads the same
                raise ToolError("Could not read this document.") from e
    text = (content or "").strip()
    if not text:
        raise ToolError("The document has no text.")
    if len(await db.list_profile_documents()) >= MAX_DOCUMENTS:
        raise ToolError(f"The career file holds up to {MAX_DOCUMENTS} documents.")
    fallback = Path(filename).stem if filename else text.splitlines()[0].strip("# ")
    return await db.add_profile_document(
        kind=kind,
        title=(title or fallback).strip()[:120],
        filename=filename,
        content=text[:MAX_DOCUMENT_CHARACTERS],
    )
