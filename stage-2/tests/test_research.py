"""The research pipeline's accounting, retries and claim checks, against a scripted router."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any

import pytest
from web_router import ExtractFailedError, ProviderError

from app import research
from app.evidence import decide_fields, page_supports, snippet_supports

DOMAIN = "acme-robotics.test"


@dataclass
class Result:
    url: str
    content: str
    title: str = ""


@dataclass
class SearchResponse:
    results: list[Result]


@dataclass
class Document:
    url: str
    content: str


@dataclass
class ExtractResponse:
    documents: list[Document]


@dataclass
class Citation:
    url: str
    snippet: str
    field: str
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class ResearchResponse:
    structured: dict[str, Any]
    citations: list[Citation]


def provider_error(status: int | None) -> ProviderError:
    error = ProviderError("nimble", "scripted failure")
    error.status_code = status
    return error


class FakeRouter:
    def __init__(self, results=None, pages=None, research_response=None, failures=None):
        self.results = results or {}
        self.pages = pages or {}
        self.research_response = research_response
        self.failures = failures or {}  # method -> list of statuses to raise first (None = lost call)
        self.calls: list[tuple[str, Any]] = []

    def _fail(self, method):
        pending = self.failures.get(method)
        if pending:
            raise provider_error(pending.pop(0))

    async def search(self, query, **_):
        self.calls.append(("search", query))
        self._fail("search")
        return SearchResponse(self.results.get(query, []))

    async def extract(self, urls, **_):
        self.calls.append(("extract", urls[0]))
        self._fail("extract")
        if urls[0] not in self.pages:
            raise ExtractFailedError("nimble", "no page", [])
        return ExtractResponse([Document(urls[0], self.pages[urls[0]])])

    async def research(self, query, **_):
        self.calls.append(("research", query))
        self._fail("research")
        return self.research_response


@pytest.fixture(autouse=True)
def no_retry_wait(monkeypatch):
    monkeypatch.setattr(research, "RETRY_DELAY", 0)


def run(router, live=False):
    spent: list[int] = []
    outcome = asyncio.run(research._Build(router, DOMAIN, spent.append, live=live).run())
    return outcome, sum(spent), router.calls


def test_first_round_searches_domain_and_name_and_cites_complete_snippets():
    router = FakeRouter(results={DOMAIN: [Result("https://a.test/1", "Acme Robotics was founded in 2014.")]})
    outcome, spent, calls = run(router)
    assert calls[:2] == [("search", DOMAIN), ("search", "acme robotics")]
    assert outcome.succeeded and outcome.fields["founded_year"]["value"] == 2014
    assert outcome.fields["founded_year"]["citations"] == [
        {"url": "https://a.test/1", "excerpt": "Acme Robotics was founded in 2014.", "provider": "nimble"}]
    # five fields missing: one targeted search each, then research
    assert sum(1 for c in calls if c[0] == "search") == 7 and calls[-1][0] == "research"
    assert spent == 7 + 25


def test_truncated_snippet_is_extracted_and_its_last_sentence_ignored():
    snippet = ("Acme Robotics makes arms. " * 11) + "Acme Robotics raised $12"
    assert len(snippet) >= research.LITE_SNIPPET_LIMIT
    page = "Kind: own\n\n" + snippet + ".5 million in 2024."
    router = FakeRouter(results={DOMAIN: [Result("https://a.test/1", snippet)]}, pages={"https://a.test/1": page})
    outcome, _, calls = run(router)
    assert ("extract", "https://a.test/1") in calls
    assert outcome.fields["funding_total"]["value"] == 12_500_000


def test_budget_is_never_exceeded():
    long_snippets = [Result(f"https://a.test/{i}", "Acme Robotics " + "x" * 400) for i in range(10)]
    results = {q: [Result(f"https://{q.replace(' ', '-')}.test/{i}", "Acme Robotics " + "y" * 400) for i in range(10)]
               for q in ["acme robotics"] + [f"{DOMAIN} {' '.join(p)}" for p in research.STATEMENT_PHRASES.values()]}
    results[DOMAIN] = long_snippets
    router = FakeRouter(results=results)
    outcome, spent, calls = run(router)
    assert spent <= research.BUDGET_UNITS


def test_refusals_cost_nothing_and_are_retried():
    router = FakeRouter(results={DOMAIN: [Result("https://a.test/1", "Acme Robotics was founded in 2014.")]},
                        failures={"search": [429, 500, 503]})
    outcome, spent, calls = run(router)
    assert outcome.fields["founded_year"]["value"] == 2014
    assert calls[:4].count(("search", DOMAIN)) + calls[:4].count(("search", "acme robotics")) == 4
    assert spent == 7 + 25  # the three refused attempts cost nothing


def test_lost_calls_are_charged():
    router = FakeRouter(failures={"research": [None]})
    _, spent, calls = run(router)
    assert spent == 8 + 25 and [c for c in calls if c[0] == "research"] == [("research", research.research_query(DOMAIN))]


def test_extract_without_a_page_is_charged():
    router = FakeRouter(results={DOMAIN: [Result("https://a.test/gone", "Acme Robotics " + "z" * 400)]})
    _, spent, _ = run(router)
    assert spent == 8 + 1 + 25


def test_all_refused_build_fails_without_spending():
    router = FakeRouter(failures={m: [500] * 40 for m in ("search", "extract", "research")})
    outcome, spent, calls = run(router)
    assert not outcome.succeeded and spent == 0
    assert not any(q.startswith(f"{DOMAIN} ") for kind, q in calls if kind == "search")


def test_research_claims_are_kept_only_when_their_excerpt_supports_them():
    response = ResearchResponse(
        structured={"ceo": "Dana Ruiz", "hq_city": "Porto", "headcount_range": 120},
        citations=[
            Citation("https://r.test/1", "Dana Ruiz is the chief executive of Acme Robotics.", "$.ceo"),
            Citation("https://r.test/2", "Acme Robotics opened an office in Porto.", "$.hq_city"),
            Citation("https://r.test/3", "Acme Robotics employs about 120 people.", "$.headcount_range"),
        ])
    outcome, _, _ = run(FakeRouter(research_response=response))
    assert outcome.fields["ceo"]["value"] == "Dana Ruiz"
    assert outcome.fields["hq_city"]["status"] == "unknown"
    assert outcome.fields["headcount_range"]["value"] == "51-200"


def test_live_snippets_are_never_cited():
    snippet = "Acme Robotics was founded in 2014. Acme Robotics raised $12M. Acme Robotics " + "v" * 300
    router = FakeRouter(results={DOMAIN: [Result("https://a.test/1", "Acme Robotics was founded in 2014."),
                                          Result("https://a.test/2", snippet)]},
                        pages={"https://a.test/1": "Acme Robotics was founded in 2014. It makes arms."})
    outcome, _, calls = run(router, live=True)
    assert ("extract", "https://a.test/1") in calls and ("extract", "https://a.test/2") in calls
    # a.test/2 has no extracted page: its snippet sentences, closed before the cut, are still not cited
    assert outcome.fields["funding_total"]["status"] == "unknown"
    assert [c["url"] for c in outcome.fields["founded_year"]["citations"]] == ["https://a.test/1"]


def test_mock_snippet_at_the_cap_cites_its_closed_sentences_only():
    snippet = "Acme Robotics raised $12M. " + "Acme Robotics was founded in " + "x" * 300
    router = FakeRouter(results={DOMAIN: [Result("https://a.test/1", snippet[:research.LITE_SNIPPET_LIMIT])]})
    outcome, _, _ = run(router)
    assert outcome.fields["funding_total"]["citations"][0]["excerpt"] == "Acme Robotics raised $12M."
    assert outcome.fields["founded_year"]["status"] == "unknown"


def test_value_with_most_pages_wins_and_cites_only_its_excerpts():
    supports = (snippet_supports("https://a.test/1", "Acme Robotics was founded in 2014.", True, DOMAIN, "nimble")
                + page_supports("https://b.test/1", "Acme Robotics was founded in 2015.", DOMAIN, "nimble")
                + page_supports("https://c.test/1", "Acme Robotics was established in 2015.", DOMAIN, "nimble"))
    fields = decide_fields(supports)
    assert fields["founded_year"]["value"] == 2015
    assert [c["url"] for c in fields["founded_year"]["citations"]] == ["https://b.test/1", "https://c.test/1"]


class RateLimitedRouter(FakeRouter):
    """Every distinct call is refused with 429 three times, then answered, as the mock's rate_limit fault does."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.attempts: dict[tuple[str, str], int] = {}

    def _refuse_first_three(self, method, key):
        count = self.attempts.get((method, key), 0)
        self.attempts[(method, key)] = count + 1
        if count < 3:
            raise provider_error(429)

    async def search(self, query, **kwargs):
        self._refuse_first_three("search", query)
        return await super().search(query, **kwargs)

    async def extract(self, urls, **kwargs):
        self._refuse_first_three("extract", urls[0])
        return await super().extract(urls, **kwargs)

    async def research(self, query, **kwargs):
        self._refuse_first_three("research", query)
        return await super().research(query, **kwargs)


def test_mock_build_ends_within_its_allowance_when_every_call_is_rate_limited(monkeypatch):
    # The real timings scaled down by ten: a 9 s allowance, 1.1 s between retries.
    monkeypatch.setattr(research, "MOCK_ALLOWANCE", 0.9)
    monkeypatch.setattr(research, "MOCK_MIN_WINDOW", 0.1)
    monkeypatch.setattr(research, "RETRY_DELAY", 0.11)
    snippet = "Acme Robotics " + "w" * 400
    router = RateLimitedRouter(
        results={DOMAIN: [Result("https://a.test/1", "Acme Robotics was founded in 2014.")],
                 "acme robotics": [Result("https://a.test/2", snippet)]},
        pages={"https://a.test/2": "Acme Robotics raised $12M."})
    clock = time.monotonic()
    outcome, spent, calls = run(router)
    assert time.monotonic() - clock <= 0.9 + 0.15
    assert outcome.succeeded and outcome.fields["founded_year"]["value"] == 2014
    assert outcome.fields["funding_total"]["value"] == 12_000_000  # extracted while field searches ran
    assert not any(kind == "research" for kind, _ in calls)  # no time left to start it
    assert spent <= research.BUDGET_UNITS
