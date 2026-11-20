"""When an excerpt supports a value (stage-1.md §4 "Pages" and Appendix A).

A pure module: no I/O, no state. The entry points are

- :func:`split_page` -- a served text's header lines and prose (§4 Pages);
- :func:`sentences` -- the sentences of a prose text (A.1);
- :func:`is_single_sentence` -- whether an excerpt is one sentence (A.1);
- :func:`supported_values` -- for one excerpt and one company, the value each field is
  supported with, if any (A.2 to A.5);
- :func:`supported_executives` -- for one excerpt and one company, the person each executive title
  is supported with, if any (stage-3.md "Executives": each title is a field with the format and
  normalisation of ``ceo`` and its own statement phrases);
- :func:`supported_investors` -- for one excerpt and one company, every investor name it supports
  (stage-4.md "Investors", D-84);
- :func:`supports` -- whether an excerpt supports one value for one field.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Union

FIELDS = ("legal_name", "hq_city", "ceo", "founded_year", "headcount_range", "funding_total")
EXECUTIVES = "executives"
INVESTORS = "investors"
ALL_FIELDS = (*FIELDS, EXECUTIVES, INVESTORS)  # every field a dossier lists, in the order responses list them
TITLES = ("cfo", "coo", "cto")  # the executives' titles, in the order the field lists its members

Value = Union[str, int]

# --- A.3 phrases -------------------------------------------------------------------------------

STATEMENT_PHRASES: dict[str, tuple[str, ...]] = {
    "legal_name": ("legal name", "registered name", "registered as", "registered company", "legal entity",
                   "name of record"),
    "hq_city": ("headquartered in", "headquarters in", "head office in", "based in", "registered office in",
                "registered seat in"),
    "ceo": ("chief executive officer", "chief executive", "CEO"),
    "founded_year": ("founded", "founding", "established", "incorporated"),
    "headcount_range": ("employs", "employees", "staff", "people", "headcount", "workforce"),
    "funding_total": ("raised", "funding", "invested", "investment"),
}

TITLE_PHRASES: dict[str, tuple[str, ...]] = {
    "cfo": ("chief financial officer", "CFO"),
    "coo": ("chief operating officer", "COO"),
    "cto": ("chief technology officer", "CTO"),
}

INVESTOR_PHRASES = ("investor", "investors", "led by", "backed by", "participated")
# An investor name's last word is one of these, exactly as written (stage-4.md "Investors").
INVESTOR_SUFFIXES = ("Ventures", "Capital", "Partners", "Fund", "Investments", "Holdings", "Equity")
LEAD_PHRASES = ("led by", "backed by")  # in an excerpt with an amount, the run after one is a name

NEGATING_PHRASES = ("in talks to", "plans to", "planning to", "wants to", "expects to", "hopes to", "aims to",
                    "seeking", "could", "would", "might", "reportedly", "rumoured", "former", "formerly",
                    "will become", "not")

# --- A.4 legal-form suffixes, matched exactly as written ------------------------------------------

LEGAL_SUFFIXES = ("Inc.", "Corp.", "LLC", "LLP", "L.P.", "Ltd", "Limited", "Pty Ltd", "plc", "PLC", "GmbH", "AG",
                  "KG", "SE", "AS", "A/S", "ASA", "AB", "Oy", "Oyj", "B.V.", "N.V.", "S.A.", "S.A.S.", "S.L.",
                  "S.r.l.", "S.p.A.", "s.r.o.", "a.s.", "K.K.")
_DOTTED_SUFFIXES = tuple(s for s in LEGAL_SUFFIXES if s.endswith("."))

# --- §4 headcount ranges -----------------------------------------------------------------------------

HEADCOUNT_RANGES = ((1, 10, "1-10"), (11, 50, "11-50"), (51, 200, "51-200"), (201, 500, "201-500"),
                    (501, 1000, "501-1000"), (1001, 5000, "1001-5000"), (5001, 10000, "5001-10000"))
HEADCOUNT_TOP = "10001+"

_SENTENCE_CLOSERS = "\"”’)"
_WHITESPACE = re.compile(r"\s+")
_LINE_BREAK = re.compile(r"\r\n|\r|\n")
_ALNUM_RUN = re.compile(r"[^\W_]+")
_DIGIT_RUN = re.compile(r"[0-9]+(?:[.,][0-9]+)*")
_NUMBER = re.compile(r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?")
_SCALES = {"k": 1_000, "m": 1_000_000, "mn": 1_000_000, "bn": 1_000_000_000,
           "thousand": 1_000, "million": 1_000_000, "billion": 1_000_000_000}
_ATTACHED_SCALES = ("mn", "bn", "k", "m")
_WORD_SCALES = ("thousand", "million", "billion")
_CURRENCY_PREFIXES = ("us$", "usd", "$")
_DOLLAR_WORDS = ("us dollars", "dollars")


def _is_alnum(ch: str) -> bool:
    return ch.isalpha() or ch.isdigit()


def _alnum_at(text: str, index: int) -> bool:
    """Whether ``text[index]`` exists and is a letter or a digit."""
    return 0 <= index < len(text) and _is_alnum(text[index])


def normalise_whitespace(text: str) -> str:
    """Every run of whitespace written as one space."""
    return _WHITESPACE.sub(" ", text)


# --- §4 Pages: header and prose -----------------------------------------------------------------------


def _is_capitalised(word: str) -> bool:
    """An uppercase letter followed by one or more lowercase letters (any alphabet)."""
    return len(word) >= 2 and word[0].isupper() and all(c.islower() for c in word[1:])


def _is_uppercase_word(word: str) -> bool:
    """Two or more uppercase letters."""
    return len(word) >= 2 and all(c.isupper() for c in word)


def is_header_line(line: str) -> bool:
    """``Name: value``, where the name is a capitalised word or several joined by ``-``."""
    name, colon, rest = line.partition(":")
    if not colon or (rest and not rest.startswith(" ")):
        return False
    return all(_is_capitalised(part) for part in name.split("-"))


def split_page(text: str) -> tuple[list[str], str]:
    """A served text's header lines and its prose.

    The header is present when the first line is a header line, and ends at the first empty line;
    everything after that line is prose. A text whose first line is not a header line is all prose.
    """
    lines = _LINE_BREAK.split(text)
    if not lines or not is_header_line(lines[0]):
        return [], text
    for index, line in enumerate(lines):
        if not line.strip():
            return lines[:index], "\n".join(lines[index + 1:])
    return lines, ""


# --- A.1 sentences ------------------------------------------------------------------------------------


def _ends_legal_suffix(line: str, dot: int) -> bool:
    """Whether the ``.`` at ``dot`` ends a dotted legal-form suffix written as a whole word."""
    for suffix in _DOTTED_SUFFIXES:
        start = dot - len(suffix) + 1
        if start >= 0 and line[start:dot + 1] == suffix and not _alnum_at(line, start - 1):
            return True
    return False


def _line_sentences(line: str) -> list[str]:
    found: list[str] = []
    start = 0
    for index, ch in enumerate(line):
        if ch not in ".!?":
            continue
        end = index + 1
        while end < len(line) and line[end] in _SENTENCE_CLOSERS:
            end += 1
        if end < len(line) and not line[end].isspace():
            continue
        if ch == "." and _ends_legal_suffix(line, index):
            continue
        found.append(line[start:end])
        start = end
    found.append(line[start:])
    return [s.strip() for s in found if s.strip()]


def sentences(prose: str) -> list[str]:
    """The sentences of a prose text, each without surrounding whitespace, in order (A.1)."""
    result: list[str] = []
    for line in _LINE_BREAK.split(prose):
        result.extend(_line_sentences(line))
    return result


def is_single_sentence(excerpt: str) -> bool:
    """Whether the excerpt, whitespace runs written as one space, splits into exactly one sentence."""
    return len(_line_sentences(normalise_whitespace(excerpt))) == 1


# --- matching helpers -------------------------------------------------------------------------------


def _phrase_pattern(phrases: tuple[str, ...]) -> re.Pattern[str]:
    """Whole-word, case-insensitive alternation, longest phrase first."""
    ordered = sorted(phrases, key=len, reverse=True)
    body = "|".join(re.escape(p) for p in ordered)
    return re.compile(rf"(?<![^\W_])(?:{body})(?![^\W_])", re.IGNORECASE)


_STATEMENT_PATTERNS = {field: _phrase_pattern(phrases) for field, phrases in STATEMENT_PHRASES.items()}
_TITLE_PATTERNS = {title: _phrase_pattern(phrases) for title, phrases in TITLE_PHRASES.items()}
_INVESTOR_PATTERN = _phrase_pattern(INVESTOR_PHRASES)
_NEGATING_PATTERN = _phrase_pattern(NEGATING_PHRASES)


def company_name(domain: str) -> str:
    """The first label of the normalised domain, each ``-`` read as a space."""
    return domain.split(".", 1)[0].replace("-", " ")


@dataclass(frozen=True)
class _Token:
    text: str
    start: int
    end: int

    @property
    def capitalised(self) -> bool:
        return _is_capitalised(self.text)

    @property
    def uppercase(self) -> bool:
        return _is_uppercase_word(self.text)


def _tokens(text: str) -> list[_Token]:
    """Maximal runs of letters and digits, so each has no letter or digit directly around it."""
    return [_Token(m.group(), m.start(), m.end()) for m in _ALNUM_RUN.finditer(text)]


@dataclass(frozen=True)
class _Amount:
    start: int
    end: int
    dollars: Decimal


@dataclass(frozen=True)
class _Number:
    text: str
    start: int
    end: int

    @property
    def value(self) -> Decimal:
        return Decimal(self.text.replace(",", ""))


def _number_runs(text: str) -> list[_Number]:
    """Digit runs that are numbers by A.4's grammar, ignoring what letters sit next to them."""
    return [_Number(m.group(), m.start(), m.end()) for m in _DIGIT_RUN.finditer(text) if _NUMBER.fullmatch(m.group())]


def _amount_before(text: str, number: _Number) -> list[int]:
    """Start offsets of every currency prefix (with its optional space) that ends right before the number."""
    starts = []
    for prefix in _CURRENCY_PREFIXES:
        for gap in ("", " "):
            start = number.start - len(gap) - len(prefix)
            if start >= 0 and text[start:number.start].lower() == prefix + gap and not _alnum_at(text, start - 1):
                starts.append(start)
    return starts


def _scaled_ends(text: str, number: _Number) -> list[tuple[int, int]]:
    """``(end, scale)`` options right after a number in a ``$`` amount, longest first; ``scale`` 1 for none."""
    options: list[tuple[int, int]] = []
    lower = text.lower()
    for scale in _ATTACHED_SCALES:
        if lower.startswith(scale, number.end):
            options.append((number.end + len(scale), _SCALES[scale]))
    for scale in _WORD_SCALES:
        if lower.startswith(" " + scale, number.end):
            options.append((number.end + 1 + len(scale), _SCALES[scale]))
    options.sort(key=lambda option: option[0], reverse=True)
    options.append((number.end, 1))
    return options


def _amounts(text: str) -> list[_Amount]:
    """Every amount in the text (A.4), in either of its two forms."""
    found: list[_Amount] = []
    lower = text.lower()
    for number in _number_runs(text):
        # Form 1: $, US$ or USD, an optional space, the number, an optional scale.
        starts = _amount_before(text, number)
        if starts:
            for end, scale in _scaled_ends(text, number):
                if not _alnum_at(text, end):
                    found.append(_Amount(min(starts), end, number.value * scale))
                    break
        # Form 2: the number, an optional scale word, then "dollars" or "US dollars".
        if _alnum_at(text, number.start - 1):
            continue
        for scale_word in (*_WORD_SCALES, None):
            cursor = number.end
            scale = 1
            if scale_word is not None:
                if not lower.startswith(" " + scale_word, cursor):
                    continue
                cursor += 1 + len(scale_word)
                scale = _SCALES[scale_word]
            dollars_end = next((cursor + 1 + len(word) for word in _DOLLAR_WORDS
                                if lower.startswith(" " + word, cursor)
                                and not _alnum_at(text, cursor + 1 + len(word))), None)
            if dollars_end is not None:
                found.append(_Amount(number.start, dollars_end, number.value * scale))
                break
    return found


def _plain_numbers(text: str, amounts: list[_Amount]) -> list[_Number]:
    """Numbers with no letter directly next to them that are not part of an amount."""
    result = []
    for number in _number_runs(text):
        if _alnum_at(text, number.start - 1) or _alnum_at(text, number.end):
            continue
        if any(a.start <= number.start and number.end <= a.end for a in amounts):
            continue
        result.append(number)
    return result


def headcount_range(count: int) -> str:
    """The §4 range that contains a headcount of one or more."""
    for low, high, label in HEADCOUNT_RANGES:
        if low <= count <= high:
            return label
    return HEADCOUNT_TOP


# --- A.4 value formats per field ------------------------------------------------------------------------


def _whole_word(needle: str, text: str) -> list[re.Match[str]]:
    """Whole-word, case-insensitive occurrences of ``needle`` in ``text``."""
    return list(re.finditer(rf"(?<![^\W_]){re.escape(needle)}(?![^\W_])", text, re.IGNORECASE))


def _company_matches(text: str, domain: str) -> list[re.Match[str]]:
    """Occurrences of the company's name or its domain (A.2 item 2)."""
    return [*_whole_word(company_name(domain), text), *_whole_word(domain, text)]


def names_company(text: str, domain: str) -> bool:
    """Whether the text names the company by its name or its domain, as A.2 matches them."""
    return bool(_company_matches(normalise_whitespace(text), domain))


def _legal_suffix_end(text: str, cursor: int) -> int | None:
    """End of the shortest ``[,] <suffix>`` that starts at ``cursor`` with no letter or digit after it."""
    ends = []
    for comma in ("", ","):
        lead = cursor + len(comma) + 1
        if text[cursor:lead] != comma + " ":
            continue
        for suffix in LEGAL_SUFFIXES:
            end = lead + len(suffix)
            if text[lead:end] == suffix and not _alnum_at(text, end):
                ends.append(end)
    return min(ends) if ends else None


def _legal_name_values(text: str, domain: str) -> list[Value]:
    tokens_by_start = {t.start: t for t in _tokens(text)}
    values: list[Value] = []
    for match in _company_matches(text, domain):
        cursor = match.end()
        while True:
            end = _legal_suffix_end(text, cursor)
            if end is not None:
                values.append(text[match.start():end])
                break
            word = tokens_by_start.get(cursor + 1) if text[cursor:cursor + 1] == " " else None
            if word is None or not (word.capitalised or word.uppercase):
                break
            cursor = word.end
    return values


def _hq_city_values(text: str) -> list[Value]:
    tokens = _tokens(text)
    by_start = {t.start: i for i, t in enumerate(tokens)}
    by_end = {t.end: t for t in tokens}
    values: list[Value] = []
    for match in _STATEMENT_PATTERNS["hq_city"].finditer(text):
        start = match.end() + 1
        if text[match.end():start] != " " or start not in by_start:
            continue
        before = by_end.get(match.end())
        if before is not None and before.capitalised:
            continue  # the run would be part of a longer run that starts inside the phrase
        index = by_start[start]
        if not tokens[index].capitalised:
            continue
        last = index
        while (last + 1 < len(tokens) and tokens[last + 1].capitalised
               and tokens[last + 1].start == tokens[last].end + 1
               and text[tokens[last].end] in " -"):
            last += 1
        values.append(text[tokens[index].start:tokens[last].end])
    return values


def _capitalised_runs(text: str, separators: list[re.Match[str]]) -> list[list[_Token]]:
    """The maximal runs of capitalised words joined by single spaces, with ``separators`` taken out first.

    Each separator is blanked, so it ends any run and the words around it are not joined.
    """
    blanked = list(text)
    for match in separators:
        for i in range(match.start(), match.end()):
            blanked[i] = "\x00"
    runs: list[list[_Token]] = []
    run: list[_Token] = []
    for token in [t for t in _tokens("".join(blanked)) if t.capitalised]:
        if run and token.start == run[-1].end + 1 and text[run[-1].end] == " ":
            run.append(token)
            continue
        if run:
            runs.append(run)
        run = [token]
    if run:
        runs.append(run)
    return runs


def _person_values(text: str, domain: str, phrases: re.Pattern[str]) -> list[Value]:
    """Persons' names in the ``ceo`` format, with ``phrases`` (the field's statement phrases) taken out first."""
    separators = [*_whole_word(company_name(domain), text), *phrases.finditer(text)]
    return [text[run[0].start:run[-1].end] for run in _capitalised_runs(text, separators) if 2 <= len(run) <= 3]


def _investor_values(text: str, domain: str) -> list[str]:
    """The investor names in a statement text (D-84), in order of appearance, each once.

    The company's name and the statement phrases are taken out first. A run of two or more words whose last
    word is an investor suffix is a name; in a text with an amount, so is the run that starts directly
    after ``led by`` or ``backed by`` and one space, whatever its length and last word.
    """
    phrases = list(_INVESTOR_PATTERN.finditer(text))
    runs = _capitalised_runs(text, [*_whole_word(company_name(domain), text), *phrases])
    chosen = {run[0].start: run for run in runs if len(run) >= 2 and run[-1].text in INVESTOR_SUFFIXES}
    if _amounts(text):
        by_start = {run[0].start: run for run in runs}
        for match in phrases:
            if match.group().lower() in LEAD_PHRASES and text[match.end():match.end() + 1] == " ":
                run = by_start.get(match.end() + 1)
                if run is not None:
                    chosen[run[0].start] = run
    names: list[str] = []
    for start in sorted(chosen):
        name = text[start:chosen[start][-1].end]
        if name not in names:
            names.append(name)
    return names


def _founded_year_values(numbers: list[_Number]) -> list[Value]:
    return [int(n.text) for n in numbers if re.fullmatch(r"[0-9]{4}", n.text) and 1800 <= int(n.text) <= 2099]


def _headcount_values(numbers: list[_Number]) -> list[Value]:
    return [headcount_range(int(n.value)) for n in numbers if "." not in n.text and n.value >= 1]


def _funding_values(amounts: list[_Amount]) -> list[Value]:
    """Each amount in whole dollars; one that is not a whole number of dollars is no value (A.5, ruling D-26).

    Such an amount is still an amount, so the numbers in it stay masked for the other fields.
    """
    return [int(a.dollars) for a in amounts if a.dollars == a.dollars.to_integral_value()]


def _format_values(text: str, field: str, domain: str) -> list[Value]:
    if field == "legal_name":
        return list(_legal_name_values(text, domain))
    if field == "hq_city":
        return list(_hq_city_values(text))
    if field == "ceo":
        return _person_values(text, domain, _STATEMENT_PATTERNS["ceo"])
    amounts = _amounts(text)
    if field == "funding_total":
        return _funding_values(amounts)
    numbers = _plain_numbers(text, amounts)
    if field == "founded_year":
        return list(_founded_year_values(numbers))
    return list(_headcount_values(numbers))


# --- A.2 the rule --------------------------------------------------------------------------------------


def _statement_text(excerpt: str, domain: str) -> str | None:
    """The excerpt with whitespace runs as one space when it meets A.2 items 1, 2 and 4, else ``None``."""
    if not is_single_sentence(excerpt):
        return None
    text = normalise_whitespace(excerpt).strip()
    if not _company_matches(text, domain) or _NEGATING_PATTERN.search(text):
        return None
    return text


def supported_executives(excerpt: str, domain: str) -> dict[str, str]:
    """For each executive title the excerpt supports a person for, that person's name (D-63). Titles it
    supports nothing for are absent; one sentence may support several titles."""
    text = _statement_text(excerpt, domain)
    if text is None:
        return {}
    result: dict[str, str] = {}
    for title, pattern in _TITLE_PATTERNS.items():
        if not pattern.search(text):
            continue
        names = _person_values(text, domain, pattern)
        if names and len(set(names)) == 1:
            result[title] = str(names[0])
    return result


def supported_investors(excerpt: str, domain: str) -> list[str]:
    """Every investor name the excerpt supports (D-84): A.2 items 1 to 4 with the statement phrases of
    ``investors``, and in place of item 5 every investor name the excerpt contains."""
    text = _statement_text(excerpt, domain)
    if text is None or not _INVESTOR_PATTERN.search(text):
        return []
    return _investor_values(text, domain)


def supported_values(excerpt: str, domain: str) -> dict[str, Value]:
    """For each field the excerpt supports a value of, that value (A.2). Fields it supports nothing for are absent.

    ``domain`` is the company's normalised domain.
    """
    text = _statement_text(excerpt, domain)
    if text is None:
        return {}
    result: dict[str, Value] = {}
    for field in FIELDS:
        if not _STATEMENT_PATTERNS[field].search(text):
            continue
        values = _format_values(text, field, domain)
        if values and len(set(values)) == 1:
            result[field] = values[0]
    return result


def supports(excerpt: str, field: str, value: Value, domain: str) -> bool:
    """Whether the excerpt supports ``value`` for ``field`` of the company with this normalised domain."""
    found = supported_values(excerpt, domain).get(field)
    return found is not None and type(found) is type(value) and found == value
