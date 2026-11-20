"""The research pipeline: evidence enumeration, browser-text reads, accounting, retries and claims,
against a scripted router and a scripted Kernel pool."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any

import pytest
from web_router import ExtractFailedError, ProviderError

from app import research
from app.browsers import KernelUnavailable
from app.candidates import decide_fields
from app.ledger import BUILD_CAP, Reservation
from app.support import FIELDS


def fields_of(outcome):
    """The fields a build's gathered versions decide."""
    return decide_fields([c for v in outcome.versions for c in v.candidates])

DOMAIN = "acme-robotics.test"
AT = "2026-03-01T09:00:00+00:00"
OWN = "https://acme-robotics.test/about"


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
    """Search results by query, browser texts by URL, one research answer; failures scripted per method."""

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

    async def search(self, query, provider=None, **_):
        method = "tavily" if provider == "tavily" else "search"
        self.calls.append((method, query))
        self._fail(method)
        return SearchResponse(self.results.get(query, []))

    async def extract(self, urls, provider_options=None, **_):
        assert provider_options in ({"render": True}, None)  # rendered: browser text; plain: an original
        self.calls.append(("render" if provider_options else "extract", urls[0]))
        self._fail("extract")
        if urls[0] not in self.pages:
            raise ExtractFailedError("nimble", "no page", [])
        return ExtractResponse([Document(urls[0], self.pages[urls[0]])])

    async def research(self, query, **_):
        self.calls.append(("research", query))
        self._fail("research")
        return self.research_response


class FakeKernel:
    """Serves the router's pages as a Kernel session would; ``down`` makes every load unavailable."""

    def __init__(self, router: FakeRouter, down: bool = False):
        self.router = router
        self.down = down

    def available(self):
        return not self.down

    async def load(self, url, timeout):
        if self.down:
            raise KernelUnavailable("down")
        self.router.calls.append(("load", url))
        return self.router.pages.get(url)


@pytest.fixture(autouse=True)
def no_retry_wait(monkeypatch):
    monkeypatch.setattr(research, "RETRY_DELAY", 0)


class FakeSpending:
    """The build's cap and, optionally, a smaller budget (a batch's), with every reservation kept or released."""

    def __init__(self, budget: int = BUILD_CAP):
        self.budget = budget
        self.units = 0
        self.domain_searches = 0

    def reserve(self, cost, domain_search=False):
        if self.units + cost > min(self.budget, BUILD_CAP):
            return None
        self.units += cost
        self.domain_searches += domain_search
        return Reservation(cost)

    def release(self, reservation):
        self.units -= reservation.cost


def run(router, kernel=None, live=False, spending=None, tavily=False):
    spending = spending or FakeSpending()
    outcome = asyncio.run(research._Build(router, kernel, DOMAIN, spending, AT, live=live, tavily=tavily).run())
    return outcome, spending.units, router.calls


def searches(calls):
    return [q for kind, q in calls if kind == "search"]


ALL_QUERIES = [DOMAIN, "acme robotics", *research.field_queries(DOMAIN), *research.executive_queries(DOMAIN),
               *research.field_queries("acme robotics")]
FIRST_TWO = ALL_QUERIES[:2]


def each_query_finds_a_new_page():
    return {q: [Result(f"https://acme-robotics.test/p{i}", "Acme Robotics.")] for i, q in enumerate(ALL_QUERIES)}


def test_searches_until_one_finds_nothing_new_then_reads_in_browser_text():
    page = "Kind: own\nPublished: 2026-01-10T00:00:00Z\n\nAcme Robotics was founded in 2014."
    router = FakeRouter(results={DOMAIN: [Result(OWN, "Acme Robotics makes arms.")]}, pages={OWN: page})
    outcome, spent, calls = run(router)
    assert searches(calls) == FIRST_TWO  # render path: the name search found nothing new, so it stops
    assert ("research", research.research_query(DOMAIN)) in calls
    assert ("render", OWN) in calls
    founded = fields_of(outcome)["founded_year"]
    assert founded["value"] == 2014 and founded["status"] == "known"
    assert founded["candidates"] == [{
        "value": 2014, "url": OWN, "excerpt": "Acme Robotics was founded in 2014.", "provider": "nimble",
        "kind": "own", "published_at": "2026-01-10T00:00:00+00:00", "retrieved_at": AT, "true_from": "2026-01-10",
        "learned_at": None, "origin": "acme-robotics.test", "selected": True}]
    assert spent == len(FIRST_TWO) + 25 + 3


def test_a_result_an_earlier_search_returned_is_not_new():
    results = {DOMAIN: [Result(OWN, "Acme.")], "acme robotics": [Result(OWN, "Acme.")],
               ALL_QUERIES[2]: [Result("https://acme-robotics.test/never", "Acme.")]}
    _, _, calls = run(FakeRouter(results=results))
    assert searches(calls) == FIRST_TWO


def test_render_path_makes_at_most_four_searches_beyond_the_domain_search():
    _, _, calls = run(FakeRouter(results=each_query_finds_a_new_page()))
    assert searches(calls) == ALL_QUERIES[:1 + research.RENDER_EXTRA_SEARCHES]


def test_kernel_path_makes_every_field_search_and_name_field_searches_when_the_name_finds_more():
    router = FakeRouter(results=each_query_finds_a_new_page())
    _, _, calls = run(router, kernel=FakeKernel(router))
    assert searches(calls) == ALL_QUERIES


def test_kernel_path_does_not_stop_at_an_empty_search_and_skips_name_fields_when_the_name_finds_nothing_more():
    router = FakeRouter(results={DOMAIN: [Result(OWN, "Acme.")], "acme robotics": [Result(OWN, "Acme.")]})
    _, _, calls = run(router, kernel=FakeKernel(router))
    assert searches(calls) == ALL_QUERIES[:9]


def test_snippets_are_never_excerpts():
    router = FakeRouter(results={DOMAIN: [Result("https://x.test/1", "Acme Robotics was founded in 2014.")]})
    outcome, _, calls = run(router)
    assert ("render", "https://x.test/1") in calls  # it names the company: read
    assert fields_of(outcome)["founded_year"]["status"] == "unknown"  # no page: the snippet is no evidence


def test_triage_reads_company_host_and_pages_naming_the_company_once():
    results = {DOMAIN: [Result(OWN, "Nothing here."), Result("https://other.test/a", "Unrelated text.")],
               "acme robotics": [Result("https://wire.test/b", "Unrelated.", title="Acme Robotics raises")],
               research.field_queries(DOMAIN)[0]: [Result(OWN, "Nothing here."),
                                                   Result("https://dir.test/c", "See acme-robotics.test.")]}
    _, _, calls = run(FakeRouter(results=results))
    reads = [url for kind, url in calls if kind == "render"]
    assert sorted(reads) == sorted([OWN, "https://wire.test/b", "https://dir.test/c"])


def test_contested_field_across_pages():
    pages = {OWN: "Kind: own\n\nAcme Robotics CEO Dana Ruiz spoke.",
             "https://bizdata.test/acme": "Kind: aggregator\nPublished: 2026-02-20T00:00:00Z\n\n"
                                          "Acme Robotics CEO: Sam Ortiz."}
    results = {DOMAIN: [Result(OWN, "Acme Robotics."), Result("https://bizdata.test/acme", "Acme Robotics.")]}
    outcome, _, _ = run(FakeRouter(results=results, pages=pages))
    ceo = fields_of(outcome)["ceo"]
    assert ceo["status"] == "contested" and ceo["value"] == "Dana Ruiz"
    assert [c["value"] for c in ceo["candidates"]] == ["Dana Ruiz", "Sam Ortiz"]
    assert [c["url"] for c in ceo["citations"]] == [OWN]


def test_kernel_reads_pages_for_one_unit_and_falls_back_to_render():
    page = "Kind: own\n\nAcme Robotics was founded in 2014."
    router = FakeRouter(results={DOMAIN: [Result(OWN, "Acme."), Result("https://acme-robotics.test/gone", "Acme.")]},
                        pages={OWN: page})
    outcome, spent, calls = run(router, kernel=FakeKernel(router))
    assert ("load", OWN) in calls and not any(kind == "render" for kind, _ in calls)
    assert fields_of(outcome)["founded_year"]["candidates"][0]["provider"] == "kernel"
    assert spent == 9 + 25 + 1  # Kernel path: nine searches; the URL with no page cost nothing in a session

    router = FakeRouter(results={DOMAIN: [Result(OWN, "Acme.")]}, pages={OWN: page})
    outcome, spent, calls = run(router, kernel=FakeKernel(router, down=True))
    assert ("render", OWN) in calls
    assert fields_of(outcome)["founded_year"]["candidates"][0]["provider"] == "nimble"
    assert spent == len(FIRST_TWO) + 25 + 3


def test_research_cited_page_is_read_and_claim_is_not_a_candidate_itself():
    hidden = "https://acme-robotics.test/hidden"
    response = ResearchResponse(structured={"ceo": "Dana Ruiz"}, citations=[
        Citation(hidden, "Acme Robotics CEO Dana Ruiz spoke.", "$.ceo")])
    pages = {hidden: "Kind: filing\n\nAcme Robotics CEO Sam Ortiz signed."}
    outcome, _, calls = run(FakeRouter(research_response=response, pages=pages))
    assert ("render", hidden) in calls
    ceo = fields_of(outcome)["ceo"]
    assert [c["value"] for c in ceo["candidates"]] == ["Sam Ortiz"]  # the page, read, is the evidence
    assert ceo["candidates"][0]["kind"] == "filing"


def test_claim_whose_page_cannot_be_read_counts_alone_only_when_it_supports_itself():
    response = ResearchResponse(
        structured={"ceo": "Dana Ruiz", "hq_city": "Porto", "headcount_range": 120},
        citations=[
            Citation("https://r.test/1", "Dana Ruiz is the chief executive of Acme Robotics.", "$.ceo"),
            Citation("https://r.test/2", "Acme Robotics opened an office in Porto.", "$.hq_city"),
            Citation("https://acme-robotics.test/3", "Acme Robotics employs about 120 people.",
                     "$.headcount_range"),
        ])
    outcome, _, _ = run(FakeRouter(research_response=response))
    assert fields_of(outcome)["ceo"]["value"] == "Dana Ruiz"
    assert fields_of(outcome)["ceo"]["candidates"][0]["kind"] == "aggregator"
    assert fields_of(outcome)["ceo"]["candidates"][0]["published_at"] is None
    assert fields_of(outcome)["hq_city"]["status"] == "unknown"
    assert fields_of(outcome)["headcount_range"]["value"] == "51-200"
    assert fields_of(outcome)["headcount_range"]["candidates"][0]["kind"] == "own"


def test_budget_is_never_exceeded_and_company_pages_come_first():
    results = {q: [Result(f"https://{abs(hash(q)) % 997}.test/{i}", "Acme Robotics.") for i in range(10)]
               for q in ALL_QUERIES}
    results[DOMAIN] = [Result("https://x.test/first", "Acme Robotics."), Result(OWN, "Acme Robotics.")]
    router = FakeRouter(results=results, pages={OWN: "Acme Robotics was founded in 2014."})
    outcome, spent, calls = run(router)
    assert spent <= BUILD_CAP
    reads = [url for kind, url in calls if kind == "render"]
    assert reads[0] == OWN
    assert fields_of(outcome)["founded_year"]["value"] == 2014


def test_refusals_cost_nothing_and_are_retried():
    router = FakeRouter(results={DOMAIN: [Result(OWN, "Acme.")]}, pages={OWN: "Acme Robotics was founded in 2014."},
                        failures={"search": [429, 500, 503], "extract": [429]})
    outcome, spent, _ = run(router)
    assert fields_of(outcome)["founded_year"]["value"] == 2014
    assert spent == len(FIRST_TWO) + 25 + 3


def test_lost_and_no_page_calls_are_charged():
    router = FakeRouter(results={DOMAIN: [Result("https://acme-robotics.test/gone", "Acme.")]},
                        failures={"research": [None]})
    _, spent, calls = run(router)
    assert [c for c in calls if c[0] == "research"] == [("research", research.research_query(DOMAIN))]
    assert spent == len(FIRST_TWO) + 25 + 3


def test_all_refused_build_fails_without_spending():
    router = FakeRouter(failures={m: [500] * 60 for m in ("search", "extract", "research")})
    outcome, spent, _ = run(router)
    assert not outcome.succeeded and spent == 0
    assert all(fields_of(outcome)[name]["status"] == "unknown" for name in FIELDS)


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


def test_429_waits_do_not_count_toward_the_allowance(monkeypatch):
    # The real timings scaled down by ten: a 9 s allowance, 1.1 s between retries.
    monkeypatch.setattr(research, "MOCK_ALLOWANCE", 0.9)
    monkeypatch.setattr(research, "MOCK_MIN_WINDOW", 0.1)
    monkeypatch.setattr(research, "RETRY_DELAY", 0.11)
    router = RateLimitedRouter(results={DOMAIN: [Result(OWN, "Acme.")]},
                               pages={OWN: "Acme Robotics was founded in 2014."})
    outcome, spent, _ = run(router)
    assert outcome.succeeded and fields_of(outcome)["founded_year"]["value"] == 2014
    assert spent == len(FIRST_TWO) + 25 + 3  # every call got through after its three 429s


def test_build_ends_within_its_allowance_when_calls_are_refused_with_500(monkeypatch):
    monkeypatch.setattr(research, "MOCK_ALLOWANCE", 0.9)
    monkeypatch.setattr(research, "MOCK_MIN_WINDOW", 0.1)
    monkeypatch.setattr(research, "RETRY_DELAY", 0.11)
    router = FakeRouter(failures={m: [500] * 200 for m in ("search", "extract", "research")})
    clock = time.monotonic()
    outcome, spent, _ = run(router)
    assert time.monotonic() - clock <= 0.9 + 0.15
    assert not outcome.succeeded and spent == 0


def test_each_url_gathered_is_one_version_with_its_true_from_and_candidates():
    team = "https://acme-robotics.test/team"
    empty = "https://acme-robotics.test/blog"
    pages = {team: "Kind: own\nEffective: 2025-09-01\n\nAcme Robotics CFO: Ana Silva. Acme Robotics was founded in 2014.",
             empty: "Kind: own\nPublished: 2026-01-10T00:00:00Z\n\nAcme Robotics makes arms."}
    router = FakeRouter(results={DOMAIN: [Result(team, "Acme."), Result(empty, "Acme.")]}, pages=pages)
    outcome, _, _ = run(router)
    by_url = {v.url: v for v in outcome.versions}
    assert by_url[team].true_from == "2025-09-01"
    assert sorted((c.field, c.title, c.value) for c in by_url[team].candidates) == [
        ("executives", "cfo", "Ana Silva"), ("founded_year", None, 2014)]
    assert by_url[empty].true_from == "2026-01-10" and by_url[empty].candidates == ()  # read, nothing found
    assert fields_of(outcome)["executives"]["value"] == [{"title": "cfo", "name": "Ana Silva"}]


def test_fallback_claims_form_a_version_with_no_true_from_and_never_executives():
    response = ResearchResponse(
        structured={"ceo": "Dana Ruiz", "headcount_range": 120},
        citations=[Citation("https://r.test/1", "Dana Ruiz is the chief executive of Acme Robotics.", "$.ceo"),
                   Citation("https://r.test/1", "Acme Robotics employs about 120 people.", "$.headcount_range"),
                   Citation("https://r.test/2", "Ana Silva is the CFO of Acme Robotics.", "$.executives")])
    outcome, _, _ = run(FakeRouter(research_response=response))
    [version] = [v for v in outcome.versions if v.url.startswith("https://r.test/")]
    assert version.url == "https://r.test/1" and version.true_from is None
    assert sorted(c.field for c in version.candidates) == ["ceo", "headcount_range"]
    assert all(c.true_from is None for c in version.candidates)


def test_research_run_asks_for_the_six_fields_only():
    assert set(research.research_schema()["properties"]) == set(FIELDS)


# --- origins (stage-4.md "Origins"; D-82, D-83) -------------------------------------------------------------

COPY = "https://daily.test/acme"
WIRE = "https://wire.test/acme"


def origins_of(outcome, field="founded_year"):
    return [c["origin"] for c in fields_of(outcome)[field]["candidates"]]


def copy_page(*lines):
    return "\n".join(["Kind: news", "Registrant: daily.test", *lines, "", "Acme Robotics was founded in 2014."])


def test_an_original_not_read_is_obtained_by_one_plain_extract():
    router = FakeRouter(results={DOMAIN: [Result(COPY, "Acme Robotics news.")]},
                        pages={COPY: copy_page(f"Canonical: {WIRE}"), WIRE: "Kind: news\nRegistrant: wire.test\n\nOther."})
    outcome, spent, calls = run(router)
    assert origins_of(outcome) == ["wire.test"]
    assert calls.count(("extract", WIRE)) == 1 and ("render", WIRE) not in calls
    assert spent == len(FIRST_TWO) + 25 + 3 + 1


def test_an_original_read_in_this_build_needs_no_call():
    wire = "Kind: news\nRegistrant: wire.test\n\nAcme Robotics was founded in 2014."
    router = FakeRouter(results={DOMAIN: [Result(COPY, "Acme Robotics news."), Result(WIRE, "Acme Robotics news.")]},
                        pages={COPY: copy_page(f"Canonical: {WIRE}#top"), WIRE: wire})
    outcome, _, calls = run(router)
    assert origins_of(outcome) == ["wire.test", "wire.test"]  # one source, two URLs
    assert not any(kind == "extract" for kind, _ in calls)
    assert fields_of(outcome)["founded_year"]["corroborated"] is False


def test_first_published_by_needs_no_original_and_unserved_original_is_its_host():
    router = FakeRouter(results={DOMAIN: [Result(COPY, "Acme Robotics news.")]},
                        pages={COPY: copy_page(f"Canonical: {WIRE}", "First-Published-By: agency.test")})
    outcome, _, calls = run(router)
    assert origins_of(outcome) == ["agency.test"] and not any(kind == "extract" for kind, _ in calls)

    router = FakeRouter(results={DOMAIN: [Result(COPY, "Acme Robotics news.")]},
                        pages={COPY: copy_page("Canonical: https://www.gone.test/x")})
    outcome, _, calls = run(router)
    assert origins_of(outcome) == ["gone.test"] and ("extract", "https://www.gone.test/x") in calls


def test_two_copies_of_one_original_fetch_it_once():
    other = "https://other.test/acme"
    router = FakeRouter(results={DOMAIN: [Result(COPY, "Acme Robotics news."), Result(other, "Acme Robotics news.")]},
                        pages={COPY: copy_page(f"Canonical: {WIRE}"), other: copy_page(f"Canonical: {WIRE}"),
                               WIRE: "Registrant: wire.test\n\nOther."})
    outcome, _, calls = run(router)
    assert origins_of(outcome) == ["wire.test", "wire.test"]
    assert calls.count(("extract", WIRE)) == 1


def test_pages_without_candidates_and_claim_fallbacks_fetch_no_original():
    router = FakeRouter(
        results={DOMAIN: [Result(COPY, "Acme Robotics news.")]},
        pages={COPY: "Registrant: daily.test\nCanonical: https://wire.test/x\n\nNothing about the company."},
        research_response=ResearchResponse({"founded_year": 2014}, [
            Citation("https://www.cited.test/p", "Acme Robotics was founded in 2014.", "$.founded_year")]))
    outcome, _, calls = run(router)
    assert not any(kind == "extract" for kind, _ in calls)
    assert origins_of(outcome) == ["cited.test"]


def test_investor_candidates_carry_origins():
    page = "Kind: filing\nRegistrant: registry.test\n\nAcme Robotics investors include Northwind Ventures."
    router = FakeRouter(results={DOMAIN: [Result("https://registry.test/acme", "Acme Robotics filing.")]},
                        pages={"https://registry.test/acme": page})
    outcome, _, _ = run(router)
    investors = fields_of(outcome)["investors"]
    assert investors["value"] == ["Northwind Ventures"] and investors["origins"] == ["registry.test"]


# --- provider failure (stage-4.md "Provider failure"; D-91, D-93) -------------------------------------------


def test_a_refused_nimble_search_goes_once_through_tavily():
    page = "Kind: own\n\nAcme Robotics was founded in 2014."
    router = FakeRouter(results={DOMAIN: [Result(OWN, "Acme.")]}, pages={OWN: page},
                        failures={"search": [500] * 4})
    outcome, spent, calls = run(router, tavily=True)
    assert calls.count(("search", DOMAIN)) == 4 and calls.count(("tavily", DOMAIN)) == 1
    assert outcome.succeeded and fields_of(outcome)["founded_year"]["value"] == 2014
    assert spent == 8 + 25 + 3 + 8  # tavily lite, research, render, then the name search straight through tavily


def test_after_one_refused_nimble_search_later_searches_go_straight_to_tavily():
    router = FakeRouter(results={DOMAIN: [Result(OWN, "Acme.")], "acme robotics": [Result("https://x.test/a", "Acme Robotics.")]},
                        failures={"search": [500] * 4})
    _, _, calls = run(router, tavily=True)
    assert [c for c in calls if c[0] in ("search", "tavily")] == [("search", DOMAIN)] * 4 + [
        ("tavily", DOMAIN), ("tavily", "acme robotics")] + [("tavily", q) for q in ALL_QUERIES[2:3]]


def test_without_tavily_a_refused_search_finds_nothing_and_costs_nothing():
    router = FakeRouter(results={DOMAIN: [Result(OWN, "Acme.")]}, failures={"search": [500] * 4})
    outcome, spent, calls = run(router)
    assert not any(kind == "tavily" for kind, _ in calls)
    assert calls.count(("search", DOMAIN)) == 4


def test_a_refused_render_goes_to_kernel_when_available():
    page = "Kind: own\n\nAcme Robotics was founded in 2014."
    router = FakeRouter(results={DOMAIN: [Result(OWN, "Acme.")]}, pages={OWN: page}, failures={"extract": [500] * 4})

    class LateKernel(FakeKernel):
        """Unavailable for the build's first read, available after (as after a pause)."""
        first = True

        async def load(self, url, timeout):
            if self.first:
                self.first = False
                raise KernelUnavailable("busy")
            return await super().load(url, timeout)

    outcome, spent, calls = run(router, kernel=LateKernel(router))
    assert ("load", OWN) in calls and fields_of(outcome)["founded_year"]["candidates"][0]["provider"] == "kernel"


def test_research_down_still_completes_ready():
    page = "Kind: own\n\nAcme Robotics was founded in 2014."
    router = FakeRouter(results={DOMAIN: [Result(OWN, "Acme.")]}, pages={OWN: page},
                        failures={"research": [500] * 4})
    outcome, spent, _ = run(router)
    assert outcome.succeeded and fields_of(outcome)["founded_year"]["value"] == 2014
    assert spent == len(FIRST_TWO) + 3  # the refused research run cost nothing


def test_everything_refused_fails_and_costs_nothing():
    router = FakeRouter(results={DOMAIN: [Result(OWN, "Acme.")]},
                        failures={m: [500] * 40 for m in ("search", "extract", "research", "tavily")})
    outcome, spent, _ = run(router, tavily=True)
    assert not outcome.succeeded and spent == 0


def test_a_build_with_no_budget_completes_with_nothing():
    router = FakeRouter(results={DOMAIN: [Result(OWN, "Acme.")]})
    outcome, spent, calls = run(router, spending=FakeSpending(budget=0))
    assert outcome.succeeded and outcome.versions == [] and calls == [] and spent == 0


def test_a_tight_budget_keeps_the_domain_search_and_reads_what_fits():
    page = "Kind: own\n\nAcme Robotics was founded in 2014."
    router = FakeRouter(results={DOMAIN: [Result(OWN, "Acme.")]}, pages={OWN: page})
    spending = FakeSpending(budget=5)
    outcome, spent, calls = run(router, spending=spending)
    assert spent <= 5 and spending.domain_searches == 1
    assert ("research", research.research_query(DOMAIN)) not in calls  # 25 units do not fit
    assert fields_of(outcome)["founded_year"]["value"] == 2014
