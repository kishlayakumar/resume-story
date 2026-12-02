"""Guess the language a job posting is written in. No LLM, no dependency.

Enough to tell the user "this posting is in German, ask for an English
version". Scripts are told apart by their characters; Latin-script languages by
their most common short words.
"""

import re

#: ISO code -> English name, for every language this module can name.
LANGUAGE_NAMES: dict[str, str] = {
    "en": "English",
    "de": "German",
    "fr": "French",
    "es": "Spanish",
    "pt": "Portuguese",
    "it": "Italian",
    "nl": "Dutch",
    "pl": "Polish",
    "sv": "Swedish",
    "ja": "Japanese",
    "ko": "Korean",
    "zh": "Chinese",
    "ru": "Russian",
    "ar": "Arabic",
    "hi": "Hindi",
    "he": "Hebrew",
    "el": "Greek",
    "th": "Thai",
}

# (code, first code point, last code point). Japanese is checked before Chinese:
# Japanese text mixes kana with the same ideographs Chinese uses.
_SCRIPTS: tuple[tuple[str, int, int], ...] = (
    ("ja", 0x3040, 0x30FF),
    ("ko", 0xAC00, 0xD7AF),
    ("zh", 0x4E00, 0x9FFF),
    ("ru", 0x0400, 0x04FF),
    ("ar", 0x0600, 0x06FF),
    ("hi", 0x0900, 0x097F),
    ("he", 0x0590, 0x05FF),
    ("el", 0x0370, 0x03FF),
    ("th", 0x0E00, 0x0E7F),
)

_STOPWORDS: dict[str, frozenset[str]] = {
    "en": frozenset(
        "the and of to in for with you our are is will that this your we as on be "
        "have or an at from by their".split()
    ),
    "de": frozenset(
        "der die das und für mit von sie wir ist ein eine bei den dem zu im auf "
        "sind als oder deine ihre unser werden nicht auch".split()
    ),
    "fr": frozenset(
        "le la les des et de du pour vous nous dans une un est sur avec votre "
        "notre que qui au aux en ce ces sont".split()
    ),
    "es": frozenset(
        "el la los las de y en para con que una un del por se tu nuestro nuestra "
        "es como al sus más te buscamos".split()
    ),
    "pt": frozenset(
        "o a os as de e em para com que uma um do da dos das por você nossa nosso "
        "é como ao não mais se na no".split()
    ),
    "it": frozenset(
        "il lo la gli le di e in per con che una un del della dei delle da è "
        "come al sono nostro nostra più si".split()
    ),
    "nl": frozenset(
        "de het een en van voor met je wij zijn is op in te dat die als bij onze "
        "ons naar aan ook of jouw wordt".split()
    ),
    "pl": frozenset(
        "i w na z do oraz się jest dla nie że to jako przez lub od po nasz "
        "naszej twoje oferujemy szukamy".split()
    ),
    "sv": frozenset(
        "och att i för med som på är en ett av till du vi den det har om eller "
        "vår din kommer inom hos söker".split()
    ),
}

_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)
_SAMPLE_CHARACTERS = 6000
# A script claims the text once this share of its letters are in that script.
_SCRIPT_SHARE = 0.2
_MIN_WORDS = 20


def detect_language(text: str) -> str | None:
    """The ISO 639-1 code of the language ``text`` is mostly written in, or None."""
    sample = text[:_SAMPLE_CHARACTERS]
    letters = [ch for ch in sample if ch.isalpha()]
    if not letters:
        return None
    for code, first, last in _SCRIPTS:
        hits = sum(1 for ch in letters if first <= ord(ch) <= last)
        if hits / len(letters) >= _SCRIPT_SHARE:
            return code

    words = [word.lower() for word in _WORD_RE.findall(sample)]
    if len(words) < _MIN_WORDS:
        return None
    counts = {
        code: sum(1 for word in words if word in stopwords)
        for code, stopwords in _STOPWORDS.items()
    }
    best = max(counts, key=lambda code: counts[code])
    # Too few common words of any language: a list of skills, a table, code.
    if counts[best] / len(words) < 0.08:
        return None
    return best


def language_name(code: str | None) -> str | None:
    """The English name of a language code, or the code itself when unknown."""
    if not code:
        return None
    return LANGUAGE_NAMES.get(code.lower(), code)
