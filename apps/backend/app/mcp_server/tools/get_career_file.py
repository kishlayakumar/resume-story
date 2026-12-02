from typing import Any

from app.database import db
from app.mcp_server.tools._shared import guard
from app.routers.resumes import _get_original_resume_data
from app.services import master_cv


@guard
async def get_career_file() -> dict[str, Any]:
    """Everything the user has told the app about their career. master_cv is the central record: one document, in the user's words, with every role, number, story and rule (including what they do not claim). documents are other sources (old CVs, cover letters, postings), and questions are what was asked, with the answers.

    Read master_cv before you write anything for this user and follow its rules. Its
    last section, "Added answers", holds what the user answered in the app. has_base is
    false until the document has been read into structured data: do that with
    update_resume on master_cv.resume_id. A question's status is open (not answered),
    answered (in the document, not yet in the structured data: write it in with
    update_resume, then mark it merged), merged or skipped.
    """
    master = await db.get_master_resume()
    return {
        "master_cv": (
            {
                "resume_id": master["resume_id"],
                "title": master.get("title") or master.get("filename"),
                "content": master_cv.document_of(master),
                "has_base": bool(_get_original_resume_data(master)),
            }
            if master
            else None
        ),
        "documents": await db.list_profile_documents(with_content=True),
        "questions": await db.list_profile_questions(),
    }
