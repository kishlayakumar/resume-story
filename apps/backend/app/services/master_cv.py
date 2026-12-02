"""The master CV: one document that holds everything about the user.

It is the central record, never sent to anyone. Resumes are cut from it per
job. The document is stored as the master resume's source Markdown; the
structured data beside it is the copy resumes are cut from.

Answers the user gives to pending questions are written into the document, in
a section at its end, so answering a question is adding to the master CV. No
LLM is involved: the section is plain text kept in step with the answers.
"""

import re
from datetime import datetime
from typing import Any

from app.database import Database

#: The section answers are written under, at the end of the document.
ANSWERS_HEADING = "## Added answers"
ANSWERS_NOTE = (
    "*Answered in the app. Each one is part of this master CV. "
    "Fold it into the sections above when there is time.*"
)
#: Topic given to questions read out of the document itself.
DOCUMENT_QUESTIONS_TOPIC = "Open questions"

#: Facts about the user that hold for every job. They belong to the master CV: a
#: recruiter asks for them on every application, and the answer never depends on
#: the posting. The key is stable; the web app translates the question by it.
ABOUT_YOU_TOPIC = "About you"
ABOUT_YOU_QUESTIONS: tuple[tuple[str, str], ...] = (
    ("current_compensation", "What is your current compensation?"),
    ("notice_period", "What is your notice period, or when can you start?"),
    ("relocation", "Are you willing to relocate for a role?"),
    ("work_mode", "Do you prefer remote, hybrid or on-site work?"),
    ("languages", "Which languages do you speak, and at what level?"),
)
ABOUT_YOU_KEYS: frozenset[str] = frozenset(key for key, _ in ABOUT_YOU_QUESTIONS)

# How a master CV states each fact on a line of its own: "Notice period: 1 month."
_FACT_LABELS: dict[str, str] = {
    "current_compensation": r"current\s+(?:compensation|salary|pay|ctc|package)",
    "notice_period": r"notice\s+period",
    "relocation": r"(?:relocation|willing(?:ness)?\s+to\s+relocate|open\s+to\s+relocat\w+)",
    "work_mode": r"(?:work\s+mode|working\s+(?:model|arrangement)|work\s+preference|remote\s+or\s+on-?site)",
    "languages": r"(?:spoken\s+)?languages?(?:\s+spoken)?",
}
_FACT_RES: dict[str, re.Pattern[str]] = {
    key: re.compile(rf"^[\s>*_#-]*{label}[\s*_]*[:\u2013-]\s*(.+?)\s*$", re.IGNORECASE)
    for key, label in _FACT_LABELS.items()
}
# A "Languages:" line may list programming languages. A spoken-language line names a
# level or a language people speak.
_SPOKEN_RE = re.compile(
    r"\b(native|fluent|bilingual|conversational|intermediate|beginner|basic|learning|"
    r"mother\s+tongue|[abc][12]|english|hindi|german|french|spanish|portuguese|italian|"
    r"dutch|arabic|mandarin|chinese|japanese|korean|russian|polish|swedish|turkish|"
    r"urdu|bengali|tamil|telugu|marathi|punjabi|gujarati|kannada|malayalam)\b",
    re.IGNORECASE,
)
MAX_IMPORTED_QUESTIONS = 40
_MAX_QUESTION_CHARACTERS = 600

_MARKER = "<!-- answer:{id} -->"
_ENTRY_RE = "<!-- answer:{id} -->.*?(?=<!-- answer:|\\Z)"
_ANY_ENTRY_RE = re.compile(r"<!-- answer:[^>]+ -->")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_OPEN_QUESTIONS_RE = re.compile(
    r"\b(open|pending|unanswered|outstanding)\s+questions?\b", re.IGNORECASE
)
_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)$")
# Leading symbols a list item may start with before its words (warning signs, arrows).
_LEADING_SYMBOLS_RE = re.compile(r"^[^\w(\"'“‘]+", re.UNICODE)


def _answered_on(question: dict[str, Any]) -> str:
    """The day an answer was last saved, as "28 Nov 2026"; empty when unknown."""
    try:
        when = datetime.fromisoformat(str(question.get("updated_at") or ""))
    except ValueError:
        return ""
    return f"{when.day} {when.strftime('%b %Y')}"


def _entry(question: dict[str, Any]) -> str:
    topic = (question.get("topic") or "").strip()
    asked = " ".join((question.get("question") or "").split())
    title = (
        f"{topic}: {asked}" if topic and topic.lower() not in asked.lower() else asked
    )
    day = _answered_on(question)
    heading = f"**{title}**" + (f" *({day})*" if day else "")
    marker = _MARKER.format(id=question["question_id"])
    return f"{marker}\n{heading}\n\n{(question.get('answer') or '').strip()}\n"


def _strip_answers_section(document: str) -> tuple[str, str]:
    """Split a document into its own text and the answers section's entries."""
    index = document.find(ANSWERS_HEADING)
    if index < 0:
        return document.rstrip(), ""
    body = document[:index].rstrip()
    # The rule this module puts above the section goes with it.
    if body.endswith("---"):
        body = body[:-3].rstrip()
    section = document[index + len(ANSWERS_HEADING) :]
    first = _ANY_ENTRY_RE.search(section)
    return body, section[first.start() :] if first else ""


def own_text(document: str) -> str:
    """The document as the user wrote it, without the answers section."""
    return _strip_answers_section(document)[0]


def with_answers(document: str, questions: list[dict[str, Any]]) -> str:
    """``document`` with its answers section brought in step with ``questions``.

    Every question that has an answer and was not skipped gets one entry, in
    the order given. An entry whose question lost its answer, was skipped or
    was deleted is removed. The section disappears when it has no entries.
    The rest of the document is never touched.
    """
    body, _ = _strip_answers_section(document)
    entries = [
        _entry(question)
        for question in questions
        if (question.get("answer") or "").strip()
        and question.get("status") != "skipped"
        # An answer read from the document is in the document already.
        and question.get("source") != "document"
    ]
    if not entries:
        # A document that never had the section is returned exactly as it was.
        if ANSWERS_HEADING not in document:
            return document
        return body + "\n" if body else ""
    section = f"{ANSWERS_HEADING}\n\n{ANSWERS_NOTE}\n\n" + "\n".join(entries)
    return (f"{body}\n\n---\n\n" if body else "") + section


def _clean_question(text: str) -> str:
    cleaned = re.sub(r"[*_`]+", "", text)
    cleaned = _LEADING_SYMBOLS_RE.sub("", cleaned)
    cleaned = " ".join(cleaned.split())
    return cleaned[:_MAX_QUESTION_CHARACTERS].rstrip()


def open_questions(document: str) -> list[str]:
    """Questions the document lists as still open, in its own words.

    Reads the list items under any heading that names open, pending or
    unanswered questions, up to the next heading. A master CV written this way
    tells the app what to ask, with no model involved.
    """
    found: list[str] = []
    collecting = False
    for line in document.splitlines():
        heading = _HEADING_RE.match(line)
        if heading:
            collecting = bool(_OPEN_QUESTIONS_RE.search(heading.group(2)))
            continue
        if not collecting:
            continue
        item = _LIST_ITEM_RE.match(line)
        if not item:
            continue
        question = _clean_question(item.group(1))
        if len(question) >= 8 and question not in found:
            found.append(question)
        if len(found) >= MAX_IMPORTED_QUESTIONS:
            break
    return found


def facts_from_document(document: str) -> dict[str, str]:
    """Facts about the user that the document states on a line of its own.

    Reads lines such as "Notice period: 1 month." Later lines win, because a
    master CV is appended to and the newest statement is the one that holds.
    """
    facts: dict[str, str] = {}
    for line in own_text(document).splitlines():
        for key, pattern in _FACT_RES.items():
            match = pattern.match(line)
            if not match:
                continue
            value = re.sub(r"[*_`]+", "", match.group(1)).strip().rstrip(".").strip()
            if len(value) < 2:
                continue
            if key == "languages" and not _SPOKEN_RE.search(value):
                continue
            facts[key] = value[:_MAX_QUESTION_CHARACTERS]
    return facts


async def ensure_about_you(db: Database) -> list[dict[str, Any]]:
    """The questions list, with the standard facts about the user asked once.

    The five are added the first time, each answered from the document where the
    document states it. A fact the user deletes is not asked again, unless they
    delete all five.
    """
    questions = await db.list_profile_questions()
    if any(question.get("key") in ABOUT_YOU_KEYS for question in questions):
        return questions
    master = await db.get_master_resume()
    facts = facts_from_document(document_of(master)) if master else {}
    seeded = await db.save_profile_questions(
        [
            {
                "key": key,
                "topic": ABOUT_YOU_TOPIC,
                "question": question,
                "answer": facts.get(key, ""),
                # "merged": the document says it, so there is nothing to work in.
                "status": "merged" if key in facts else "open",
                "source": "document" if key in facts else "standard",
            }
            for key, question in ABOUT_YOU_QUESTIONS
        ],
        limit=10_000,
    )
    return seeded if seeded is not None else questions


async def refresh_about_you(db: Database, document: str) -> None:
    """After a new version of the document: take the facts it states.

    Only answers that came from a document, and facts never answered, follow the
    new text. An answer the user typed in the app is theirs and stays.
    """
    facts = facts_from_document(document)
    for question in await ensure_about_you(db):
        key = question.get("key")
        if key not in ABOUT_YOU_KEYS or key not in facts:
            continue
        typed = (
            question.get("source") != "document"
            and (question.get("answer") or "").strip()
        )
        if typed or question.get("answer") == facts[key]:
            continue
        await db.update_profile_question(
            question["question_id"],
            {"answer": facts[key], "status": "merged", "source": "document"},
        )


async def about_you_facts(db: Database) -> list[dict[str, Any]]:
    """The standard facts about the user, in asking order, answered or not."""
    by_key = {q["key"]: q for q in await ensure_about_you(db) if q.get("key")}
    return [
        {
            "key": key,
            "question": question,
            "answer": (by_key.get(key) or {}).get("answer") or "",
        }
        for key, question in ABOUT_YOU_QUESTIONS
        if key in by_key and by_key[key].get("status") != "skipped"
    ]


def document_of(resume: dict[str, Any]) -> str:
    """The master CV document held by a master resume; empty when it has none."""
    source = resume.get("original_markdown")
    if isinstance(source, str) and source.strip():
        return source
    if resume.get("content_type") == "md" and isinstance(resume.get("content"), str):
        return resume["content"]
    return ""


def document_updates(resume: dict[str, Any], document: str) -> dict[str, Any]:
    """The resume fields to write so the master holds ``document``.

    A master that was never structured keeps its text in ``content`` too, which
    is what a later read into structured data starts from.
    """
    updates: dict[str, Any] = {"original_markdown": document}
    if resume.get("content_type") == "md":
        updates["content"] = document
    return updates


async def sync_answers(db: Database) -> bool:
    """Bring the master CV's answers section in step with the stored answers.

    Returns True when the document changed. Does nothing without a master CV:
    the answers stay in the questions list until one exists.
    """
    master = await db.get_master_resume()
    if master is None:
        return False
    current = document_of(master)
    updated = with_answers(current, await db.list_profile_questions())
    if updated == current:
        return False
    await db.update_resume(master["resume_id"], document_updates(master, updated))
    return True
