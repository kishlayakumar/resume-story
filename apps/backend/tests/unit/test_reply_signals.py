"""Reading an employer's reply into a tracker column."""

import pytest

from app.services.reply_signals import classify_reply, rejection_stage_for

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("text", "signal"),
    [
        (
            "Unfortunately we have decided to move forward with other candidates.",
            "rejection",
        ),
        ("We regret to inform you that the position has been filled.", "rejection"),
        (
            "Leider müssen wir Ihnen mitteilen, dass wir uns für einen anderen Bewerber entschieden haben.",
            "rejection",
        ),
        (
            "Nous sommes au regret de ne pas donner suite à votre candidature.",
            "rejection",
        ),
        (
            "Lamentamos informarte que no has sido seleccionado para el puesto.",
            "rejection",
        ),
        ("Infelizmente não foi selecionado para esta vaga.", "rejection"),
        (
            "Helaas hebben wij besloten niet verder te gaan met je sollicitatie.",
            "rejection",
        ),
        (
            "We would like to invite you to a technical interview next week.",
            "interview",
        ),
        ("Wir möchten Sie gerne zu einem Vorstellungsgespräch einladen.", "interview"),
        (
            "Pourriez-vous nous indiquer vos disponibilités pour un entretien ?",
            "interview",
        ),
        ("Nos gustaría agendar una entrevista contigo esta semana.", "interview"),
        ("We are pleased to offer you the position of Staff Engineer.", "offer"),
        ("Wir freuen uns, Ihnen ein Vertragsangebot zu machen.", "offer"),
        ("Could you share your salary expectations and notice period?", "response"),
        ("Thank you for applying. We have received your application.", "received"),
        ("Vielen Dank für Ihre Bewerbung, die bei uns eingegangen ist.", "received"),
    ],
)
def test_a_clear_reply_is_read_with_confidence(text: str, signal: str) -> None:
    reading = classify_reply(text, "applied")
    assert reading.signal == signal
    assert reading.confident
    assert reading.evidence


def test_each_signal_moves_the_card_to_its_column() -> None:
    assert classify_reply("We regret to inform you.", "applied").status == "rejected"
    assert (
        classify_reply("We are pleased to offer you the role.", "interview").status
        == "accepted"
    )
    assert (
        classify_reply("Please share your availability for a call.", "applied").status
        == "interview"
    )
    assert (
        classify_reply("Could you send your salary expectations?", "applied").status
        == "response"
    )


def test_a_rejection_that_mentions_the_interview_is_still_a_rejection() -> None:
    reading = classify_reply(
        "After your interview with the team, we regret to inform you that we "
        "will not be moving forward.",
        "response",
    )
    assert reading.signal == "rejection"
    assert reading.status == "rejected"
    # The reply says it followed an interview, whatever column the card was in.
    assert reading.rejection_stage == "interview"


def test_an_acknowledgement_that_mentions_interviews_is_not_an_invitation() -> None:
    text = (
        "Thank you for applying. We have received your application and will "
        "review it. If your profile matches, we will contact you for an interview."
    )
    assert classify_reply(text, "saved").model_dump(include={"signal", "status"}) == {
        "signal": "received",
        "status": "applied",
    }
    # Once the card is past Saved an acknowledgement changes nothing.
    assert classify_reply(text, "applied").status is None
    assert classify_reply(text, "interview").status is None


def test_a_recruiters_question_never_pulls_a_card_back() -> None:
    text = "Could you confirm your notice period and salary expectations?"
    assert classify_reply(text, "applied").status == "response"
    assert classify_reply(text, "interview").status is None
    assert classify_reply(text, "response").status is None


def test_a_lone_soft_word_suggests_but_does_not_move() -> None:
    reading = classify_reply("Unfortunately the 3pm slot is taken.", "applied")
    assert reading.signal == "rejection"
    assert not reading.confident


def test_an_invitation_outweighs_a_stray_unfortunately() -> None:
    reading = classify_reply(
        "Unfortunately Tuesday is full, but we would like to invite you to an "
        "interview on Wednesday. Please share your availability.",
        "applied",
    )
    assert reading.signal == "interview"
    assert reading.confident


def test_text_with_no_signal_is_a_note() -> None:
    reading = classify_reply("Lunch with Sam was nice.", "applied")
    assert reading.signal is None
    assert reading.status is None
    assert not classify_reply("   ", "applied").signal


def test_the_card_stays_when_it_is_already_in_the_column() -> None:
    assert classify_reply("We regret to inform you.", "rejected").status is None


@pytest.mark.parametrize(
    ("status", "stage"),
    [
        ("saved", "resume"),
        ("applied", "resume"),
        ("no_response", "resume"),
        ("response", "screen"),
        ("interview", "interview"),
        ("accepted", "offer"),
        (None, "resume"),
    ],
)
def test_the_rejection_stage_comes_from_the_column(
    status: str | None, stage: str
) -> None:
    assert rejection_stage_for(status) == stage


def test_evidence_is_the_sentence_that_decided_it() -> None:
    reading = classify_reply(
        "Hi Ada. Thanks for your time. We regret to inform you that we chose "
        "another candidate. Best, Sam",
        "applied",
    )
    assert (
        reading.evidence == "we regret to inform you that we chose another candidate."
    )
