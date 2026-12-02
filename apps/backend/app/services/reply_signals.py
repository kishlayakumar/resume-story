"""Read an employer's reply and say which tracker column it belongs in. No LLM.

The user pastes the email they got; the card moves on its own. The rules are
phrase lists in seven languages (English, German, French, Spanish, Portuguese,
Italian, Dutch), scored so that one stray word does not decide the outcome: a
rejection that says "after your interview" is still a rejection, and an
automatic "we received your application" that mentions interviews is not an
invitation.
"""

import re
import unicodedata
from typing import Literal

from pydantic import BaseModel

Signal = Literal["rejection", "offer", "interview", "response", "received"]

#: Tracker columns in pipeline order; a weak signal never moves a card backwards.
STAGE_ORDER: tuple[str, ...] = (
    "saved",
    "applied",
    "no_response",
    "response",
    "interview",
    "accepted",
    "rejected",
)

#: Where a rejection happened, from the column the card was in.
REJECTION_STAGES: tuple[str, ...] = ("resume", "screen", "interview", "offer")
_STAGE_BY_STATUS: dict[str, str] = {
    "saved": "resume",
    "applied": "resume",
    "no_response": "resume",
    "response": "screen",
    "interview": "interview",
    "accepted": "offer",
}

_STRONG = 3
_WEAK = 1
#: A reply moves the card only when its best signal scores at least this.
CONFIDENT = 3

# Each entry is (pattern, weight). Patterns run on lower-cased text with
# straight apostrophes and single spaces; accents are kept.
_RULES: dict[Signal, tuple[tuple[str, int], ...]] = {
    "rejection": (
        # English
        (r"regret to inform", _STRONG),
        (r"we regret", _STRONG),
        (r"not (?:be )?(?:moving|going|proceeding) (?:forward|ahead|further)", _STRONG),
        (
            r"(?:won't|will not|are not|aren't|not able to|unable to) (?:be )?(?:mov(?:e|ing)|proceed(?:ing)?|progress(?:ing)?|advanc(?:e|ing)|tak(?:e|ing)) .{0,40}(?:forward|further|next)",
            _STRONG,
        ),
        (
            r"decided (?:not to|to not) (?:proceed|move|progress|continue|advance)",
            _STRONG,
        ),
        (
            r"(?:decided|chosen|elected) to (?:move forward|proceed|go|continue|progress) with (?:other|another|a different)",
            _STRONG,
        ),
        (
            r"(?:pursue|pursuing|progress|proceed with|move forward with|selected) (?:other|another) (?:candidates?|applicants?)",
            _STRONG,
        ),
        (
            r"(?:not|haven't|have not) (?:been )?(?:selected|shortlisted|successful)",
            _STRONG,
        ),
        (r"unsuccessful", _STRONG),
        (r"unable to offer you", _STRONG),
        (r"(?:position|role|vacancy) has (?:now )?been filled", _STRONG),
        (r"no longer (?:under consideration|being considered)", _STRONG),
        (r"not (?:the right|a) (?:match|fit)", _STRONG),
        (r"(?:closer|better|stronger) (?:match|fit|aligned)", _STRONG),
        (
            r"wish you (?:all the best|the (?:very )?best|every success|success|luck) (?:in|with|for) your",
            _WEAK + 1,
        ),
        (r"unfortunately", _WEAK),
        (r"at this time", _WEAK),
        # German
        (r"\babsage\b", _STRONG),
        (r"(?:leider|bedauerlicherweise) (?:mitteilen|absagen|nicht)", _STRONG),
        (r"müssen wir ihnen (?:heute )?(?:leider )?(?:mitteilen|absagen)", _STRONG),
        (r"nicht (?:weiter )?berücksichtigen", _STRONG),
        (r"für (?:eine[nr]? )?andere[nr]? (?:bewerber|kandidat|person)", _STRONG),
        (r"nicht in die engere (?:aus)?wahl", _STRONG),
        (r"keine positive (?:rück|nach)richt", _STRONG),
        (r"\bleider\b", _WEAK),
        # French
        (r"au regret de", _STRONG),
        (
            r"ne (?:pas )?(?:donner|donnerons pas) (?:une )?suite (?:favorable)?",
            _STRONG,
        ),
        (r"n'a(?:vons)? pas (?:été )?retenu", _STRONG),
        (r"pas (?:été )?retenue?", _STRONG),
        (r"ne correspond pas", _STRONG),
        (r"d'autres candidat", _STRONG),
        (r"malheureusement", _WEAK),
        # Spanish
        (r"lamentamos (?:informar|comunicar)", _STRONG),
        (r"no (?:has|ha|haber) sido seleccionad", _STRONG),
        (
            r"no (?:continuar|seguir|avanzar)(?:emos|á|ás)? (?:con|en) (?:tu|su|el)",
            _STRONG,
        ),
        (r"hemos decidido (?:no|continuar con otr|avanzar con otr)", _STRONG),
        (r"otros? (?:candidatos?|perfiles?)", _STRONG),
        (r"lamentablemente|desafortunadamente", _WEAK),
        # Portuguese
        (r"lamentamos (?:informar|comunicar)", _STRONG),
        (r"não (?:foi|foste|foram) selecionad", _STRONG),
        (
            r"não (?:iremos|vamos|poderemos) (?:avançar|prosseguir|seguir|dar continuidade)",
            _STRONG,
        ),
        (r"outros? (?:candidatos?|perfis)", _STRONG),
        (r"infelizmente", _WEAK),
        # Italian
        (r"siamo spiacenti", _STRONG),
        (r"non (?:è|e) stat[oa] selezionat", _STRONG),
        (r"altri candidati", _STRONG),
        (r"purtroppo", _WEAK),
        # Dutch
        (r"\bafwijzing\b", _STRONG),
        (r"tot onze spijt", _STRONG),
        (r"niet (?:verder|door) (?:te )?gaan", _STRONG),
        (r"andere kandida", _STRONG),
        (r"\bhelaas\b", _WEAK),
    ),
    "offer": (
        (
            r"(?:pleased|happy|delighted|excited|thrilled|glad) to (?:offer|extend)",
            _STRONG,
        ),
        (r"(?:would|'d) like to (?:offer you|extend (?:you )?an offer)", _STRONG),
        (r"offer of employment", _STRONG),
        (r"(?:formal|written|job|employment) offer", _STRONG),
        (r"offer letter", _STRONG),
        (r"extend(?:ing)? (?:you )?(?:an|the|our) offer", _STRONG),
        (r"congratulations", _WEAK + 1),
        # German
        (r"(?:vertrags|job)angebot", _STRONG),
        (r"arbeitsvertrag", _STRONG),
        (r"freuen uns,? ihnen .{0,40}(?:anbieten|anzubieten|angebot)", _STRONG),
        (r"\bzusage\b", _STRONG),
        # French
        (
            r"(?:heureux|ravis|plaisir) de vous proposer (?:le poste|une offre|un contrat)",
            _STRONG,
        ),
        (r"promesse d'embauche", _STRONG),
        (r"proposition d'embauche", _STRONG),
        # Spanish
        (r"nos complace (?:ofrecer|hacer(?:te|le) una oferta)", _STRONG),
        (r"carta (?:de )?oferta", _STRONG),
        (r"oferta formal", _STRONG),
        # Portuguese
        (
            r"(?:prazer|satisfação) (?:de|em) (?:lhe |te )?(?:oferecer|apresentar (?:uma|a) proposta)",
            _STRONG,
        ),
        (r"proposta de (?:contratação|emprego)", _STRONG),
        # Italian, Dutch
        (r"lieti di offrir", _STRONG),
        (r"proposta di assunzione", _STRONG),
        (r"(?:arbeids)?contract aanbieden", _STRONG),
    ),
    "interview": (
        (
            r"invit(?:e|ing) you (?:to|for) (?:an? |the |our )?(?:\w+[- ]?){0,3}(?:interview|call|conversation|chat|meeting|screen(?:ing)?|assessment)",
            _STRONG,
        ),
        (
            r"schedul(?:e|ing) (?:an? |your |the |some )?(?:\w+[- ]?){0,3}(?:interview|call|conversation|chat|meeting|screen(?:ing)?|time)",
            _STRONG,
        ),
        (
            r"set up (?:an? |some )?(?:\w+ ){0,2}(?:call|interview|time|meeting|chat)",
            _STRONG,
        ),
        (
            r"(?:would|'d) (?:like|love) to (?:speak|talk|meet|chat|connect) (?:with|to) you",
            _STRONG,
        ),
        (r"(?:your|share your|send (?:me |us )?your) availability", _STRONG),
        (r"(?:book|pick|choose|select) (?:a |your )?(?:time|slot)", _STRONG),
        (r"calendly\.com|cal\.com/|goodtime\.io|/schedule/", _STRONG),
        (r"phone screen|screening call|intro(?:ductory)? call", _STRONG),
        (
            r"(?:next|second|final|first) (?:round|stage) (?:of|in) (?:the|our) (?:interview|hiring|recruitment|selection)",
            _STRONG,
        ),
        (
            r"(?:technical|coding|take[- ]home|online) (?:interview|assessment|challenge|test|exercise|assignment)",
            _STRONG,
        ),
        (r"case study", _WEAK + 1),
        (r"\binterview", _WEAK),
        # German
        (
            r"(?:laden|einladen|einladung) .{0,60}(?:gespräch|interview|kennenlernen)",
            _STRONG,
        ),
        (
            r"(?:gespräch|interview|kennenlernen).{0,60}(?:einladen|einzuladen|eingeladen)",
            _STRONG,
        ),
        (r"(?:vorstellungs|kennenlern|erst|telefon|video)gespräch", _WEAK + 1),
        (r"terminvorschl[aä]g|termin (?:vereinbaren|finden|abstimmen)", _STRONG),
        (r"wann (?:sie|du) (?:zeit|verfügbar)", _STRONG),
        # French
        (r"(?:convier|inviter|proposer) .{0,40}entretien", _STRONG),
        (r"vos disponibilités", _STRONG),
        (r"échanger avec vous", _STRONG),
        (r"entretien", _WEAK),
        # Spanish, Portuguese
        (
            r"(?:invitar|invitarte|invitarle|convocar|agendar|coordinar|programar) .{0,40}entrevista",
            _STRONG,
        ),
        (
            r"(?:convidar|convidá-l[oa]|agendar|marcar) .{0,40}(?:entrevista|conversa|chamada)",
            _STRONG,
        ),
        (r"(?:tu|su|sua|a sua) disponibili(?:dad|dade)", _STRONG),
        (r"entrevista", _WEAK),
        # Italian, Dutch
        (r"(?:invitar|fissare|organizzare) .{0,40}colloquio", _STRONG),
        (r"colloquio", _WEAK),
        (r"(?:uitnodigen|uitnodiging) .{0,40}gesprek", _STRONG),
        (r"gesprek.{0,40}(?:uitnodigen|uit te nodigen|uitgenodigd)", _STRONG),
        (r"nodigen .{0,40}uit voor .{0,30}gesprek", _STRONG),
        (r"(?:kennismakings|sollicitatie)gesprek", _WEAK + 1),
    ),
    "response": (
        (
            r"(?:would|'d) like to (?:move|proceed|progress|take) .{0,30}(?:forward|further|next)",
            _STRONG,
        ),
        (
            r"(?:move|moving|progress(?:ing)?) (?:you|your application) (?:forward|to the next)",
            _STRONG,
        ),
        (r"(?:been|you are|you're) shortlisted", _STRONG),
        (
            r"(?:could|can|would) you (?:please )?(?:send|share|provide|confirm|let (?:me|us) know)",
            _STRONG,
        ),
        (r"(?:a few|some|couple of) (?:quick |short |more )?questions", _STRONG),
        (r"(?:salary|compensation) expectations?", _STRONG),
        (r"notice period", _WEAK + 1),
        (r"next steps?", _WEAK),
        # German
        (r"gehaltsvorstellung", _STRONG),
        (
            r"rückfragen|weitere (?:unterlagen|informationen) (?:senden|zukommen)",
            _STRONG,
        ),
        (r"frühestmögliche[rn]? eintritt", _STRONG),
        # French, Spanish, Portuguese
        (r"prétentions salariales", _STRONG),
        (r"pourriez-vous (?:nous |me )?(?:envoyer|transmettre|préciser)", _STRONG),
        (r"(?:expectativas?|pretensi[oó]n(?:es)?) salarial", _STRONG),
        (
            r"(?:podr[ií]as?|puedes|pode(?:ria)?) (?:enviar|compartir|partilhar|confirmar)",
            _STRONG,
        ),
        (r"pretens[aã]o salarial", _STRONG),
    ),
    "received": (
        (
            r"(?:have |'ve |successfully )?received your (?:application|cv|resume|résumé)",
            _STRONG,
        ),
        (
            r"thank(?:s| you) for (?:applying|your application|your interest|submitting)",
            _STRONG,
        ),
        (r"application (?:has been|was) (?:received|submitted)", _STRONG),
        (r"(?:will|shall) review your (?:application|profile|cv|resume)", _STRONG),
        (r"(?:is|are) (?:currently )?(?:reviewing|being reviewed)", _WEAK + 1),
        # German
        (r"eingang ihrer bewerbung", _STRONG),
        (
            r"bewerbung (?:ist |haben wir )?(?:bei uns )?(?:eingegangen|erhalten)",
            _STRONG,
        ),
        (r"(?:vielen )?dank für (?:ihre|deine) bewerbung", _STRONG),
        # French
        (r"(?:bien )?reçu votre candidature", _STRONG),
        (r"accusons réception", _STRONG),
        # Spanish, Portuguese
        (r"hemos recibido (?:tu|su) (?:candidatura|solicitud|cv)", _STRONG),
        (r"gracias por (?:tu|su) (?:candidatura|solicitud|inter[eé]s)", _STRONG),
        (r"recebemos a (?:sua|tua) candidatura", _STRONG),
        (r"obrigad[oa] pel[ao] (?:sua |tua )?(?:candidatura|interesse)", _STRONG),
        # Italian, Dutch
        (r"abbiamo ricevuto la (?:sua|tua) candidatura", _STRONG),
        (
            r"(?:we hebben|hebben we) (?:je|uw) sollicitatie (?:goed )?ontvangen",
            _STRONG,
        ),
    ),
}

_COMPILED: dict[Signal, tuple[tuple[re.Pattern[str], int], ...]] = {
    signal: tuple((re.compile(pattern), weight) for pattern, weight in rules)
    for signal, rules in _RULES.items()
}

#: Ties go to the earlier signal: a reply that rejects wins over one that invites.
_PRIORITY: tuple[Signal, ...] = (
    "rejection",
    "offer",
    "interview",
    "response",
    "received",
)

_STATUS_FOR: dict[Signal, str] = {
    "rejection": "rejected",
    "offer": "accepted",
    "interview": "interview",
    "response": "response",
    "received": "applied",
}

# A rejection that follows a conversation was decided at the interview, whatever
# column the card sat in.
_AFTER_INTERVIEW_RE = re.compile(
    r"(?:after|following) (?:your|the|our) (?:\w+ ){0,2}(?:interview|conversation|meeting|call)"
    r"|(?:speaking|meeting|talking) with you"
    r"|nach (?:dem|unserem|ihrem) (?:\w+ )?(?:gespräch|interview)"
    r"|suite à (?:notre|votre) (?:entretien|échange)"
    r"|(?:después|tras) (?:de )?(?:la|tu|su|nuestra) (?:entrevista|conversación)"
    r"|(?:após|depois d)[ae]? (?:a |nossa |sua )?(?:entrevista|conversa)"
)


class ReplySignal(BaseModel):
    """What a pasted reply means for its tracker card."""

    #: What the reply is, or None when nothing in it was recognised.
    signal: Signal | None = None
    #: True when the reply is clear enough to move the card without asking.
    confident: bool = False
    #: The column the card belongs in now; None when it should stay.
    status: str | None = None
    #: The words in the reply that decided it, for the user to check.
    evidence: str | None = None
    #: For a rejection, the stage it happened at.
    rejection_stage: str | None = None


def _normalise(text: str) -> str:
    folded = unicodedata.normalize("NFKC", text).lower()
    folded = folded.replace("’", "'").replace("‘", "'").replace("`", "'")
    return re.sub(r"\s+", " ", folded).strip()


def _sentence_around(text: str, start: int, end: int) -> str:
    """The sentence that holds ``text[start:end]``, trimmed for display."""
    left = max(text.rfind(mark, 0, start) for mark in (". ", "! ", "? ", ": "))
    left = 0 if left < 0 else left + 2
    stops = [pos for mark in (". ", "! ", "? ") if (pos := text.find(mark, end)) >= 0]
    right = min(stops) + 1 if stops else len(text)
    sentence = text[left:right].strip()
    return sentence if len(sentence) <= 220 else sentence[:217].rstrip() + "..."


def rejection_stage_for(status: str | None, text: str = "") -> str:
    """The stage a rejection happened at, from the card's column and the reply."""
    if text and _AFTER_INTERVIEW_RE.search(_normalise(text)):
        return "interview"
    return _STAGE_BY_STATUS.get(status or "", "resume")


def classify_reply(text: str, current_status: str | None = None) -> ReplySignal:
    """Read a reply from an employer. ``current_status`` is the card's column."""
    folded = _normalise(text)
    if not folded:
        return ReplySignal()

    scores: dict[Signal, int] = {}
    best_match: dict[Signal, tuple[int, re.Match[str]]] = {}
    for signal, rules in _COMPILED.items():
        total = 0
        for pattern, weight in rules:
            match = pattern.search(folded)
            if match is None:
                continue
            total += weight
            if signal not in best_match or weight > best_match[signal][0]:
                best_match[signal] = (weight, match)
        if total:
            scores[signal] = total
    if not scores:
        return ReplySignal()

    # Only signals carried by a strong phrase compete on priority; among weak
    # ones the highest score wins.
    strong = [s for s in _PRIORITY if scores.get(s, 0) >= CONFIDENT]
    signal = strong[0] if strong else max(_PRIORITY, key=lambda s: scores.get(s, 0))
    confident = scores[signal] >= CONFIDENT
    match = best_match[signal][1]
    evidence = _sentence_around(folded, match.start(), match.end())

    target: str | None = _STATUS_FOR[signal]
    if current_status == target:
        target = None
    elif signal == "received" and current_status not in (None, "saved"):
        # An automatic acknowledgement only confirms the application was sent.
        target = None
    elif signal == "response" and current_status in STAGE_ORDER:
        # A recruiter's question never pulls a card back from an interview.
        if STAGE_ORDER.index(current_status) >= STAGE_ORDER.index("response"):
            target = None

    return ReplySignal(
        signal=signal,
        confident=confident,
        status=target,
        evidence=evidence,
        rejection_stage=(
            rejection_stage_for(current_status, text) if signal == "rejection" else None
        ),
    )
