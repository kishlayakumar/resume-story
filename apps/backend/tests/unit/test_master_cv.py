"""The master CV document: answers written into it, and open questions read out of it."""

from typing import Any

import pytest

from app.services.master_cv import (
    ANSWERS_HEADING,
    open_questions,
    own_text,
    with_answers,
)

pytestmark = pytest.mark.unit

DOCUMENT = "# Ada Lovelace\n\nRan the platform team.\n\n## Money\n\n| a | b |\n|---|---|\n| 1 | 2 |\n"


def _question(**overrides: Any) -> dict[str, Any]:
    return {
        "question_id": "q1",
        "topic": "Delivery",
        "question": "What did you own in the warehouse move?",
        "answer": "The floor plan and the stock count.",
        "status": "answered",
        "updated_at": "2026-11-28T09:30:00+00:00",
        **overrides,
    }


def test_an_answer_is_written_at_the_end_and_the_document_above_is_untouched() -> None:
    updated = with_answers(DOCUMENT, [_question()])
    assert updated.startswith(DOCUMENT.rstrip())
    assert own_text(updated) == DOCUMENT.rstrip()
    section = updated[updated.index(ANSWERS_HEADING) :]
    assert (
        "**Delivery: What did you own in the warehouse move?** *(28 Nov 2026)*"
        in section
    )
    assert "The floor plan and the stock count." in section


def test_writing_the_same_answers_twice_changes_nothing() -> None:
    once = with_answers(DOCUMENT, [_question()])
    assert with_answers(once, [_question()]) == once


def test_a_changed_answer_replaces_its_entry_instead_of_adding_one() -> None:
    first = with_answers(DOCUMENT, [_question()])
    second = with_answers(first, [_question(answer="Led the whole move.")])
    assert second.count("What did you own in the warehouse move?") == 1
    assert "Led the whole move." in second
    assert "The floor plan" not in second


def test_cleared_skipped_and_deleted_answers_leave_the_document() -> None:
    both = with_answers(
        DOCUMENT,
        [_question(), _question(question_id="q2", question="Team size?", answer="9")],
    )
    assert "Team size?" in both
    # q2 was deleted, q1 cleared: the section goes with its last entry.
    assert with_answers(both, [_question(answer="  ")]) == DOCUMENT.rstrip() + "\n"
    assert ANSWERS_HEADING not in with_answers(both, [_question(status="skipped")])
    assert ANSWERS_HEADING not in with_answers(both, [])


def test_a_document_without_answers_is_returned_exactly_as_it_was() -> None:
    untidy = "Text with trailing space  \n\n\n"
    assert with_answers(untidy, []) is untidy
    assert with_answers(untidy, [_question(answer="")]) is untidy


def test_answers_alone_make_a_document_when_there_is_none() -> None:
    updated = with_answers("", [_question()])
    assert updated.startswith(ANSWERS_HEADING)
    assert own_text(updated) == ""


def test_a_topic_already_named_in_the_question_is_not_repeated() -> None:
    updated = with_answers(
        "", [_question(topic="move", question="What about the move?")]
    )
    assert "**What about the move?**" in updated


def test_open_questions_are_read_from_the_documents_own_list() -> None:
    document = """# Master CV

## ROLES

1. Not a question, just a numbered role.

## OPEN QUESTIONS — ANSWER BEFORE THE NEXT APPLICATION

1. ⚠️ **The 2019 award.** No certificate on file. Find it or leave it out.
2. **Orders handled.** "900" — for a shift or for a day?
3. **Orders handled.** "900" — for a shift or for a day?
- ok

## PRICE LIST

- Not a question either.
"""
    assert open_questions(document) == [
        "The 2019 award. No certificate on file. Find it or leave it out.",
        'Orders handled. "900" — for a shift or for a day?',
    ]


@pytest.mark.parametrize(
    "heading",
    ["## Pending questions", "### Unanswered question", "# Outstanding Questions"],
)
def test_other_headings_for_open_questions_are_recognised(heading: str) -> None:
    assert open_questions(f"{heading}\n\n- What was the team size in 2021?\n") == [
        "What was the team size in 2021?"
    ]


def test_a_document_with_no_such_section_asks_nothing() -> None:
    assert open_questions(DOCUMENT) == []
    assert (
        open_questions("## Questions I ask in interviews\n\n- Why this role?\n") == []
    )


def test_facts_are_read_from_lines_that_state_them() -> None:
    from app.services.master_cv import facts_from_document

    document = """# Master CV

**Languages:** TypeScript, Kotlin, SQL, Bash.

- Notice period: 1 month.
- Current CTC: EUR 58,000
- Willing to relocate: yes, to Portugal or Ireland
- Work mode - hybrid or remote
- Languages: English (native), Spanish (fluent).

## ADDED LATER

- Notice period: 6 weeks.
"""
    assert facts_from_document(document) == {
        # The later statement is the one that holds.
        "notice_period": "6 weeks",
        "current_compensation": "EUR 58,000",
        "relocation": "yes, to Portugal or Ireland",
        "work_mode": "hybrid or remote",
        # The spoken languages, not the programming languages above them.
        "languages": "English (native), Spanish (fluent)",
    }
    assert facts_from_document("Ran the platform team during the notice period.") == {}


def test_an_answer_read_from_the_document_is_not_written_into_it_again() -> None:
    from_document = _question(source="document", answer="1 month")
    assert with_answers(DOCUMENT, [from_document]) is DOCUMENT
    typed = _question(source="standard", answer="Six weeks")
    assert "Six weeks" in with_answers(DOCUMENT, [from_document, typed])
