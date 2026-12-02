"""The career file: every source and answer the master CV is built from.

The master CV is only as good as what the user has told the app. This is where
they tell it: old CVs, cover letters, postings of jobs they held or want, their
own notes, and answers to the questions that draw out what a CV leaves unsaid.
"""

import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile

from app.ai_limits import MAX_SOURCE_CHARACTERS
from app.config import settings
from app.database import DatabaseBusyError, db
from app.pdf import PRINT_ERROR_SELECTOR, PDFRenderError, render_resume_pdf
from app.schemas.profile import (
    MAX_DOCUMENT_CHARACTERS,
    MAX_DOCUMENTS,
    MAX_QUESTIONS,
    MAX_UPLOADS_PER_REQUEST,
    DocumentKind,
    MasterCvDetail,
    MasterCvSummary,
    MasterCvUploadResult,
    ProfileCounts,
    ProfileDocumentDetail,
    ProfileDocumentResponse,
    ProfileDocumentText,
    ProfileQuestionCreate,
    ProfileQuestionResponse,
    ProfileQuestionUpdate,
    ProfileResponse,
    ProfileUploadResult,
    UploadFailure,
)
from app.services import master_cv
from app.services.parser import parse_document, parse_resume_to_json

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/profile", tags=["Career file"])

MAX_FILE_BYTES = 4 * 1024 * 1024
_CONVERTED = frozenset({".pdf", ".docx"})
_PLAIN = frozenset({".txt", ".md", ".markdown"})
TOO_MANY_DOCUMENTS = (
    f"The career file holds up to {MAX_DOCUMENTS} documents. Remove one first."
)
TOO_MANY_QUESTIONS = (
    f"The career file holds up to {MAX_QUESTIONS} questions. Remove one first."
)
# The master CV as a PDF is a plain document: the same margin on every page.
MASTER_PDF_MARGINS = {"top": 18, "right": 18, "bottom": 18, "left": 18}
MASTER_PRINT_SELECTOR = f".master-cv-print, {PRINT_ERROR_SELECTOR}"


async def _write_answers_into_master() -> None:
    """Keep the master CV's answers section in step; a failure never loses the answer."""
    try:
        await master_cv.sync_answers(db)
    except DatabaseBusyError:
        raise
    except Exception as e:  # noqa: BLE001 - the answer itself is already saved
        logger.error("Failed to write answers into the master CV: %s", e)


def _counts(
    documents: list[dict[str, Any]], questions: list[dict[str, Any]]
) -> ProfileCounts:
    by_status: dict[str, int] = {}
    for question in questions:
        by_status[question["status"]] = by_status.get(question["status"], 0) + 1
    return ProfileCounts(
        documents=len(documents),
        questions=len(questions),
        open=by_status.get("open", 0),
        answered=by_status.get("answered", 0),
        merged=by_status.get("merged", 0),
    )


def _title_from(filename: str | None, content: str) -> str:
    if filename:
        return Path(filename).stem.replace("_", " ").replace("-", " ").strip()[:120]
    first = next(
        (line.strip("# ").strip() for line in content.splitlines() if line.strip()), ""
    )
    return first[:120]


async def _read_capped(file: UploadFile) -> bytes | None:
    """The upload's bytes, or None when it is over the size limit."""
    content = await file.read(MAX_FILE_BYTES + 1)
    return None if len(content) > MAX_FILE_BYTES else content


async def _to_markdown(file: UploadFile) -> str:
    """Convert one upload to Markdown; raises ValueError with a message for the user."""
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in _CONVERTED | _PLAIN:
        raise ValueError("Upload a PDF, DOCX, TXT or Markdown file.")
    content = await _read_capped(file)
    if content is None:
        raise ValueError("File too large. Maximum size is 4MB.")
    if not content:
        raise ValueError("This file is empty.")
    if suffix in _PLAIN:
        return content.decode("utf-8", errors="replace")
    try:
        return await parse_document(content, file.filename or f"document{suffix}")
    except DatabaseBusyError:
        raise
    except Exception as e:
        logger.warning(
            "Career file upload could not be converted: %s", type(e).__name__
        )
        raise ValueError(
            "This file could not be read. If it is password-protected or scanned, "
            "save it as a text PDF or paste its text."
        ) from e


def _master_summary(resume: dict[str, Any]) -> dict[str, Any]:
    # Imported here: the resumes router imports half the app at module load.
    from app.routers.resumes import _get_original_resume_data

    document = master_cv.document_of(resume)
    return {
        "resume_id": resume["resume_id"],
        "title": resume.get("title") or resume.get("filename") or "Master CV",
        "filename": resume.get("filename"),
        "characters": len(document),
        "updated_at": resume.get("updated_at"),
        "has_document": bool(document.strip()),
        "has_base": bool(_get_original_resume_data(resume)),
    }


def _agent_mode() -> bool:
    from app.routers.applications import _agent_mode as agent_mode

    return agent_mode()


@router.get("", response_model=ProfileResponse)
async def get_profile() -> ProfileResponse:
    """The master CV (without its text), the source documents, questions and counts."""
    try:
        master = await db.get_master_resume()
        documents = await db.list_profile_documents()
        # The facts every recruiter asks for are master CV questions from the start.
        questions = await master_cv.ensure_about_you(db)
    except DatabaseBusyError:
        raise
    except Exception as e:
        logger.error("Failed to load the master CV page: %s", e)
        raise HTTPException(
            status_code=500, detail="Failed to load your master CV. Please try again."
        )
    return ProfileResponse(
        master=MasterCvSummary(**_master_summary(master)) if master else None,
        documents=[ProfileDocumentResponse(**doc) for doc in documents],
        questions=[ProfileQuestionResponse(**question) for question in questions],
        counts=_counts(documents, questions),
    )


@router.get("/master", response_model=MasterCvDetail)
async def get_master_cv() -> MasterCvDetail:
    """The master CV with its document, as the page shows it."""
    master = await db.get_master_resume()
    if master is None:
        raise HTTPException(status_code=404, detail="There is no master CV yet.")
    return MasterCvDetail(
        **_master_summary(master), content=master_cv.document_of(master)
    )


@router.get("/master/pdf")
async def download_master_cv_pdf(
    pageSize: str = Query("A4", pattern="^(A4|LETTER)$"),
) -> Response:
    """The master CV document as a PDF, for the user to keep or print.

    It is the document set plainly, answers included. It has no resume design:
    the resume for a job is made on its application.
    """
    master = await db.get_master_resume()
    if master is None or not master_cv.document_of(master).strip():
        raise HTTPException(
            status_code=404, detail="There is no master CV document yet."
        )
    url = f"{settings.frontend_base_url}/print/master"
    try:
        pdf_bytes = await render_resume_pdf(
            url, pageSize, selector=MASTER_PRINT_SELECTOR, margins=MASTER_PDF_MARGINS
        )
    except PDFRenderError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="master-cv.pdf"'},
    )


@router.post("/master", response_model=MasterCvUploadResult)
async def upload_master_cv(file: UploadFile = File(...)) -> MasterCvUploadResult:
    """Upload the master CV: the one document that holds everything about the user.

    The first upload creates it. A later one replaces the document and keeps the
    earlier text as a source document, so nothing the user wrote is lost. Open
    questions the document lists are added to the pending questions, and the
    answers already given are written back into the new document.
    """
    try:
        document = (await _to_markdown(file)).strip()
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    if not document:
        raise HTTPException(status_code=422, detail="No text was found in this file.")
    if len(document) > MAX_SOURCE_CHARACTERS:
        raise HTTPException(
            status_code=413,
            detail=f"A master CV can hold up to {MAX_SOURCE_CHARACTERS} characters.",
        )
    filename = file.filename or None

    try:
        asked = master_cv.open_questions(document)
        before = len(await db.list_profile_questions())
        if asked:
            await db.save_profile_questions(
                [
                    {
                        "question": question,
                        "topic": master_cv.DOCUMENT_QUESTIONS_TOPIC,
                        "source": "user",
                    }
                    for question in asked
                ],
                limit=MAX_QUESTIONS,
            )
        questions = await db.list_profile_questions()
        # Answers given before this upload belong in the new document too.
        document = master_cv.with_answers(document, questions)

        master = await db.get_master_resume()
        replaced = False
        if master is None:
            master = await _create_master(document, filename)
        else:
            previous = master_cv.own_text(master_cv.document_of(master))
            replaced = bool(previous.strip())
            # The earlier text is kept as a source document, unless nothing changed.
            if replaced and previous.strip() != master_cv.own_text(document).strip():
                if len(await db.list_profile_documents()) < MAX_DOCUMENTS:
                    await db.add_profile_document(
                        kind="resume",
                        title=f"Earlier master CV ({(master.get('updated_at') or '')[:10]})",
                        filename=master.get("filename"),
                        content=previous[:MAX_DOCUMENT_CHARACTERS],
                    )
            updates = master_cv.document_updates(master, document)
            if filename:
                updates["filename"] = filename
            master = await db.update_resume(master["resume_id"], updates)
        # Facts the document states (notice period, languages) answer their questions.
        await master_cv.refresh_about_you(db, document)
    except (DatabaseBusyError, HTTPException):
        raise
    except Exception as e:
        logger.exception("Failed to store the master CV")
        raise HTTPException(
            status_code=500, detail="Failed to save your master CV. Please try again."
        ) from e
    return MasterCvUploadResult(
        master=MasterCvSummary(**_master_summary(master)),
        replaced=replaced,
        questions_added=len(questions) - before,
        review_started=await _hand_to_agent(),
    )


async def _hand_to_agent() -> bool:
    """Put the new master CV on the agent's queue, in agent mode.

    True when it is queued or being read. An agent session the user has open takes
    it; with none open, the app starts its own agent where that is switched on and
    possible; otherwise it waits for the next session. Never fails the upload: the
    document is saved either way.
    """
    # Imported here: the agent router imports the config router at module load.
    from app.routers.agent import auto_start_enabled
    from app.services import agent_runner, agent_tasks

    try:
        if not _agent_mode():
            return False
        task = await agent_tasks.submit(
            "review_master_cv",
            app_may_start=auto_start_enabled() and agent_runner.available(),
        )
        return task["status"] in ("queued", "running")
    except Exception as e:  # noqa: BLE001 - the upload itself succeeded
        logger.error(f"Could not hand the master CV to the agent: {e}")
        return False


async def _create_master(document: str, filename: str | None) -> dict[str, Any]:
    """Create the master CV from its first document.

    With the app's own model the document is read into structured data now.
    In agent mode the agent does that; until then the master waits as pending.
    """
    title = _title_from(filename, document)
    processed: dict[str, Any] | None = None
    status = "pending"
    if not _agent_mode():
        try:
            processed = await parse_resume_to_json(document)
            status = "ready"
        except DatabaseBusyError:
            raise
        except Exception as e:  # noqa: BLE001 - the document is kept either way
            logger.warning("Master CV could not be structured: %s", type(e).__name__)
            status = "failed"
    return await db.create_resume_atomic_master(
        content=document,
        content_type="md",
        filename=filename,
        processed_data=processed,
        processing_status=status,
        original_markdown=document,
        title=title,
    )


@router.post("/documents", response_model=ProfileUploadResult)
async def upload_documents(
    files: list[UploadFile] = File(...),
    kind: DocumentKind = Form("resume"),
) -> ProfileUploadResult:
    """Add several files at once. Each is converted to text; a file that fails is reported, not fatal."""
    if len(files) > MAX_UPLOADS_PER_REQUEST:
        raise HTTPException(
            status_code=400,
            detail=f"Upload up to {MAX_UPLOADS_PER_REQUEST} files at a time.",
        )
    result = ProfileUploadResult()
    held = len(await db.list_profile_documents())
    for file in files:
        name = file.filename or "document"
        if held >= MAX_DOCUMENTS:
            result.failed.append(
                UploadFailure(filename=name, reason=TOO_MANY_DOCUMENTS)
            )
            continue
        try:
            markdown = (await _to_markdown(file)).strip()
        except ValueError as e:
            result.failed.append(UploadFailure(filename=name, reason=str(e)))
            continue
        if not markdown:
            result.failed.append(
                UploadFailure(filename=name, reason="No text was found in this file.")
            )
            continue
        try:
            saved = await db.add_profile_document(
                kind=kind,
                title=_title_from(file.filename, markdown),
                filename=file.filename,
                content=markdown[:MAX_DOCUMENT_CHARACTERS],
            )
        except DatabaseBusyError:
            raise
        except Exception as e:
            logger.error("Failed to store a career file document: %s", e)
            result.failed.append(
                UploadFailure(filename=name, reason="This file could not be saved.")
            )
            continue
        held += 1
        result.added.append(ProfileDocumentResponse(**saved))
    return result


@router.post("/documents/text", response_model=ProfileDocumentResponse)
async def add_text_document(request: ProfileDocumentText) -> ProfileDocumentResponse:
    """Add a source pasted as text: notes, a story, a posting."""
    try:
        if len(await db.list_profile_documents()) >= MAX_DOCUMENTS:
            raise HTTPException(status_code=409, detail=TOO_MANY_DOCUMENTS)
        saved = await db.add_profile_document(
            kind=request.kind,
            title=request.title.strip() or _title_from(None, request.content),
            content=request.content,
        )
    except (DatabaseBusyError, HTTPException):
        raise
    except Exception as e:
        logger.error("Failed to store a career file document: %s", e)
        raise HTTPException(
            status_code=500, detail="Failed to save this text. Please try again."
        )
    return ProfileDocumentResponse(**saved)


@router.get("/documents/{document_id}", response_model=ProfileDocumentDetail)
async def get_document(document_id: str) -> ProfileDocumentDetail:
    """One source document with its text."""
    document = await db.get_profile_document(document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    return ProfileDocumentDetail(**document)


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(document_id: str) -> None:
    """Remove one source document."""
    if not await db.delete_profile_document(document_id):
        raise HTTPException(status_code=404, detail="Document not found.")


@router.post("/questions", response_model=ProfileQuestionResponse)
async def add_question(request: ProfileQuestionCreate) -> ProfileQuestionResponse:
    """Add experience the user wants on file, as a question with its answer."""
    answer = request.answer.strip()
    try:
        rows = await db.save_profile_questions(
            [
                {
                    "question": request.question,
                    "topic": request.topic.strip(),
                    "answer": answer,
                    "status": "answered" if answer else "open",
                    "source": request.source,
                    "job_id": request.job_id,
                }
            ],
            limit=MAX_QUESTIONS,
        )
    except DatabaseBusyError:
        raise
    except Exception as e:
        logger.error("Failed to add a career file question: %s", e)
        raise HTTPException(
            status_code=500, detail="Failed to save this. Please try again."
        )
    if rows is None:
        raise HTTPException(status_code=409, detail=TOO_MANY_QUESTIONS)
    await _write_answers_into_master()
    folded = " ".join(request.question.lower().split())
    saved = next(
        row for row in rows if " ".join(row["question"].lower().split()) == folded
    )
    return ProfileQuestionResponse(**saved)


@router.patch("/questions/{question_id}", response_model=ProfileQuestionResponse)
async def update_question(
    question_id: str, request: ProfileQuestionUpdate
) -> ProfileQuestionResponse:
    """Answer, reword or skip one question.

    Saving an answer marks the question answered (open when the text is
    cleared) unless a status is given.
    """
    updates = request.model_dump(exclude_unset=True)
    if "answer" in updates and updates["answer"] is not None:
        updates["answer"] = updates["answer"].strip()
        if "status" not in updates:
            updates["status"] = "answered" if updates["answer"] else "open"
    try:
        if "answer" in updates:
            current = next(
                (
                    question
                    for question in await db.list_profile_questions()
                    if question["question_id"] == question_id
                ),
                None,
            )
            # An answer that was read from the document becomes the user's own once
            # they change it, and is then written into the document like any other.
            if current and current.get("source") == "document":
                if updates["answer"] != (current.get("answer") or ""):
                    updates["source"] = "standard" if current.get("key") else "user"
        updated = await db.update_profile_question(question_id, updates)
    except DatabaseBusyError:
        raise
    except Exception as e:
        logger.error("Failed to update question %s: %s", question_id, e)
        raise HTTPException(
            status_code=500, detail="Failed to save this. Please try again."
        )
    if updated is None:
        raise HTTPException(status_code=404, detail="Question not found.")
    await _write_answers_into_master()
    return ProfileQuestionResponse(**updated)


@router.delete("/questions/{question_id}", status_code=204)
async def delete_question(question_id: str) -> None:
    """Remove one question and its answer."""
    if not await db.delete_profile_question(question_id):
        raise HTTPException(status_code=404, detail="Question not found.")
    await _write_answers_into_master()
