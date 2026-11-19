"""Reviewer's independent implementation of stage-1 Appendix A ("when an excerpt supports a value")
and of the page header/prose split in section 4 (Pages).

Written from the specification text only. Pure standard library, no I/O.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

FIELDS = ("legal_name", "hq_city", "ceo", "founded_year", "headcount_range", "funding_total")

STATEMENT = {
    "legal_name": ["legal name", "registered name", "registered as", "registered company",
                   "legal entity", "name of record"],
    "hq_city": ["headquartered in", "headquarters in", "head office in", "based in",
                "registered office in", "registered seat in"],
    "ceo": ["chief executive officer", "chief executive", "CEO"],
    "founded_year": ["founded", "founding", "established", "incorporated"],
    "headcount_range": ["employs", "employees", "staff", "people", "headcount", "workforce"],
    "funding_total": ["raised", "funding", "invested", "investment"],
}

NEGATING = ["in talks to", "plans to", "planning to", "wants to", "expects to", "hopes to",
            "aims to", "seeking", "could", "would", "might", "reportedly", "rumoured", "former",
            "formerly", "will become", "not"]

SUFFIXES = ["Inc.", "Corp.", "LLC", "LLP", "L.P.", "Ltd", "Limited", "Pty Ltd", "plc", "PLC",
            "GmbH", "AG", "KG", "SE", "AS", "A/S", "ASA", "AB", "Oy", "Oyj", "B.V.", "N.V.",
            "S.A.", "S.A.S.", "S.L.", "S.r.l.", "S.p.A.", "s.r.o.", "a.s.", "K.K."]
DOT_SUFFIXES = [s for s in SUFFIXES if s.endswith(".")]

RANGES = [(1, 10, "1-10"), (11, 50, "11-50"), (51, 200, "51-200"), (201, 500, "201-500"),
          (501, 1000, "501-1000"), (1001, 5000, "1001-5000"), (5001, 10000, "5001-10000")]

WS = re.compile(r"\s+")


def collapse(s: str) -> str:
    return WS.sub(" ", s)


def _alnum(ch: str) -> bool:
    return ch.isalnum()


def _before_ok(s: str, i: int) -> bool:
    return i == 0 or not _alnum(s[i - 1])


def _after_ok(s: str, j: int) -> bool:
    return j >= len(s) or not _alnum(s[j])


# ---------------------------------------------------------------- section 4: header and prose

HEADER_LINE = re.compile(r"^[A-Z][a-z]+(?:-[A-Z][a-z]+)*:(?: .*)?$")


def split_header(text: str) -> tuple[list[str], str]:
    """Return (header lines, prose). A text whose first line is not a header line is all prose.
    Otherwise the header ends at the first empty line and the prose is everything after it."""
    lines = text.split("\n")
    if not lines or not HEADER_LINE.match(lines[0]):
        return [], text
    for idx, line in enumerate(lines):
        if line.strip() == "":
            return lines[:idx], "\n".join(lines[idx + 1:])
    return lines, ""


def prose_of(text: str) -> str:
    return split_header(text)[1]


# ---------------------------------------------------------------- A.1 sentences

_CLOSERS = "\"”’)"


def _dot_is_suffix_end(line: str, k: int) -> bool:
    """True when the '.' at index k ends a dotted legal-form suffix written as a whole word."""
    for suf in DOT_SUFFIXES:
        start = k - len(suf) + 1
        if start >= 0 and line[start:k + 1] == suf and _before_ok(line, start):
            return True
    return False


def split_line(line: str) -> list[str]:
    out, start, k, n = [], 0, 0, len(line)
    while k < n:
        ch = line[k]
        if ch in ".!?":
            j = k + 1
            while j < n and line[j] in _CLOSERS:
                j += 1
            if j < n and line[j].isspace():
                if not (ch == "." and _dot_is_suffix_end(line, k)):
                    out.append(line[start:j])
                    start = j
                    k = j
                    continue
            k = j if j > k + 1 else k + 1
            continue
        k += 1
    out.append(line[start:])
    return [s.strip() for s in out if s.strip()]


def sentences(prose: str) -> list[str]:
    res = []
    for line in re.split(r"\r\n|\r|\n", prose):
        res.extend(split_line(line))
    return res


def is_single_sentence(excerpt: str) -> bool:
    return len(split_line(collapse(excerpt))) == 1


# ---------------------------------------------------------------- phrase matching

def find_phrase(s: str, phrase: str) -> list[tuple[int, int]]:
    """Case-insensitive whole-word occurrences of phrase in s (s already whitespace-collapsed)."""
    res = []
    low, p = s.lower(), phrase.lower()
    i = low.find(p)
    while i != -1:
        j = i + len(p)
        if _before_ok(s, i) and _after_ok(s, j):
            res.append((i, j))
        i = low.find(p, i + 1)
    return res


def company_name(domain: str) -> str:
    return domain.split(".")[0].replace("-", " ")


def names_company(s: str, domain: str) -> bool:
    return bool(find_phrase(s, domain) or find_phrase(s, company_name(domain)))


def has_statement(s: str, field: str) -> bool:
    return any(find_phrase(s, p) for p in STATEMENT[field])


def has_negation(s: str) -> bool:
    return any(find_phrase(s, p) for p in NEGATING)


# ---------------------------------------------------------------- A.4 words

def _cap_word_at(s: str, i: int) -> int:
    """End index of a capitalised word starting at i, or -1."""
    n = len(s)
    if i >= n or not s[i].isupper() or not _before_ok(s, i):
        return -1
    j = i + 1
    while j < n and s[j].islower():
        j += 1
    if j - i < 2 or not _after_ok(s, j):
        return -1
    return j


def _upper_word_at(s: str, i: int) -> int:
    n = len(s)
    if i >= n or not _before_ok(s, i):
        return -1
    j = i
    while j < n and s[j].isupper():
        j += 1
    if j - i < 2 or not _after_ok(s, j):
        return -1
    return j


# ---------------------------------------------------------------- A.4 numbers and amounts

_NUM = r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
_SCALE_WORD = {"thousand": 10**3, "million": 10**6, "billion": 10**9}
_SCALE_SUF = {"k": 10**3, "m": 10**6, "mn": 10**6, "bn": 10**9}

AMOUNT_RE = re.compile(
    r"(?<![^\W_])(?<!\d[.,])"
    r"(?:"
    r"(?P<cur>US\$|USD|\$) ?(?P<n1>" + _NUM + r")(?![.,]\d)"
    r"(?:(?P<suf>bn|mn|k|m)|(?: (?P<sw1>thousand|million|billion)))?"
    r"|"
    r"(?P<n2>" + _NUM + r")(?![.,]\d)(?: (?P<sw2>thousand|million|billion))? (?:US )?dollars"
    r")"
    r"(?![^\W_])",
    re.IGNORECASE,
)


@dataclass
class Amount:
    start: int
    end: int
    dollars: int | None  # None when not a whole number of dollars


def _to_fraction(num: str) -> tuple[int, int]:
    num = num.replace(",", "")
    if "." in num:
        a, b = num.split(".")
        return int(a + b), 10 ** len(b)
    return int(num), 1


def amounts(s: str) -> list[Amount]:
    res = []
    for m in AMOUNT_RE.finditer(s):
        num = m.group("n1") or m.group("n2")
        scale = 1
        if m.group("suf"):
            scale = _SCALE_SUF[m.group("suf").lower()]
        sw = m.group("sw1") or m.group("sw2")
        if sw:
            scale = _SCALE_WORD[sw.lower()]
        p, q = _to_fraction(num)
        total = p * scale
        res.append(Amount(m.start(), m.end(), total // q if total % q == 0 else None))
    return res


_DIGITRUN = re.compile(r"\d+(?:[.,]\d+)*")
_NUMBER_OK = re.compile(r"^(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$")


@dataclass
class Number:
    start: int
    end: int
    text: str


def numbers(s: str) -> list[Number]:
    """Numbers per A.4 that are not part of an amount."""
    spans = [(a.start, a.end) for a in amounts(s)]
    res = []
    for m in _DIGITRUN.finditer(s):
        i, j, t = m.start(), m.end(), m.group()
        if not _NUMBER_OK.match(t):
            continue
        if (i > 0 and s[i - 1].isalpha()) or (j < len(s) and s[j].isalpha()):
            continue
        if any(a <= i and j <= b for a, b in spans):
            continue
        res.append(Number(i, j, t))
    return res


def bucket(n: int) -> str:
    for lo, hi, label in RANGES:
        if lo <= n <= hi:
            return label
    return "10001+"


# ---------------------------------------------------------------- A.4 values per field

def values_legal_name(s: str, domain: str) -> list[str]:
    res = []
    starts = find_phrase(s, domain) + find_phrase(s, company_name(domain))
    for i, j in sorted(set(starts)):
        best = None
        pos = j
        while True:
            # try a suffix here: optional ',', one space, suffix
            for lead in (", ", " "):
                if s.startswith(lead, pos):
                    k = pos + len(lead)
                    for suf in SUFFIXES:
                        if s.startswith(suf, k) and _after_ok(s, k + len(suf)):
                            end = k + len(suf)
                            if best is None or end < best:
                                best = end
            if best is not None:
                break
            # extend with one more capitalised or uppercase word after one space
            if not s.startswith(" ", pos):
                break
            w = _cap_word_at(s, pos + 1)
            if w == -1:
                w = _upper_word_at(s, pos + 1)
            if w == -1:
                break
            pos = w
        if best is not None:
            res.append(s[i:best])
    return res


def values_hq_city(s: str) -> list[str]:
    res = []
    for phrase in STATEMENT["hq_city"]:
        for _, j in find_phrase(s, phrase):
            if not s.startswith(" ", j):
                continue
            k = j + 1
            end = _cap_word_at(s, k)
            if end == -1:
                continue
            while end < len(s) and s[end] in " -":
                nxt = _cap_word_at(s, end + 1)
                if nxt == -1:
                    break
                end = nxt
            res.append(s[k:end])
    return res


def values_ceo(s: str, domain: str) -> list[str]:
    # take out the company name and ceo statement phrases; they separate the words around them
    mask = [False] * len(s)
    for p in [company_name(domain)] + STATEMENT["ceo"]:
        for i, j in find_phrase(s, p):
            for k in range(i, j):
                mask[k] = True
    t = "".join("\x00" if mask[k] else ch for k, ch in enumerate(s))
    res = []
    i, n = 0, len(t)
    while i < n:
        end = _cap_word_at(t, i)
        if end == -1:
            i += 1
            continue
        words_end = [end]
        while words_end[-1] < n and t[words_end[-1]] == " ":
            nxt = _cap_word_at(t, words_end[-1] + 1)
            if nxt == -1:
                break
            words_end.append(nxt)
        if len(words_end) in (2, 3):
            res.append(t[i:words_end[-1]])
        i = words_end[-1]
    return res


def values_founded_year(s: str) -> list[int]:
    return [int(n.text) for n in numbers(s)
            if re.fullmatch(r"\d{4}", n.text) and 1800 <= int(n.text) <= 2099]


def values_headcount(s: str) -> list[str]:
    res = []
    for n in numbers(s):
        if "." in n.text:
            continue
        v = int(n.text.replace(",", ""))
        if v >= 1:
            res.append(bucket(v))
    return res


def values_funding(s: str) -> list[int]:
    return [a.dollars for a in amounts(s) if a.dollars is not None]


def values(s: str, field: str, domain: str) -> list:
    if field == "legal_name":
        return values_legal_name(s, domain)
    if field == "hq_city":
        return values_hq_city(s)
    if field == "ceo":
        return values_ceo(s, domain)
    if field == "founded_year":
        return values_founded_year(s)
    if field == "headcount_range":
        return values_headcount(s)
    if field == "funding_total":
        return values_funding(s)
    raise ValueError(field)


# ---------------------------------------------------------------- A.2 the rule

def supported_value(excerpt: str, field: str, domain: str):
    """The single value the excerpt supports for field, or None."""
    s = collapse(excerpt).strip()
    if not is_single_sentence(s):
        return None
    if not names_company(s, domain):
        return None
    if not has_statement(s, field):
        return None
    if has_negation(s):
        return None
    vals = values(s, field, domain)
    if not vals or len(set(vals)) != 1:
        return None
    return vals[0]


def supports(excerpt: str, field: str, value, domain: str) -> bool:
    v = supported_value(excerpt, field, domain)
    return v is not None and v == value and type(v) is type(value)
