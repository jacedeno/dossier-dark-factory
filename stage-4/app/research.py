"""The research pipeline: provider calls through WebRouter, cost accounting and gathering
(stage-1.md §8, §9; stage-2.md "Web access", "Rate limits", "Candidates"; stage-3.md "Executives";
stage-4.md "Origins", "Batches", "Provider failure"; decisions D-40 to D-45, D-58, D-59, D-73, D-82, D-83, D-88,
D-91, D-93, D-94).

One build:

1. The build's one Nimble research run starts, its 25 units reserved first.
2. Beside it, lite searches: the domain search (query exactly the normalised domain), the company's
   name, the domain with each field's statement phrases and the domain with every executive title's
   phrases (a query containing the domain ranks the company's pages first; a search returns at most 10).
   When the name search found pages the domain searches did not (other sites naming the company), the
   name with each field's phrases as well. On the render path (no Kernel session to be had) the same
   queries, in the same order, go one at a time: at most RENDER_EXTRA_SEARCHES beyond the domain search,
   stopping at the first that finds no result worth reading that an earlier one had not returned (cap and
   order measured on the cost workload, D-59, D-73: more correct fields for fewer units).

Every build reads afresh: nothing an earlier build was served is reused, and no URL is read twice. Then
every result worth reading -- on the company's host, or naming the company
in its title or snippet -- and every page a research claim cites is read once in browser text:
through a Kernel session when Kernel is configured and has a session to give (1 unit a page), else
through Nimble's rendered extract (3 units a URL). Every page read becomes candidates and one page version (its
``true_from`` and candidates, D-65); a research claim whose page could not be read becomes a candidate when
its excerpt alone supports it, the claims from one such URL forming its version with no ``true_from``.

After each read wave, every page that gave candidates gets its origin (D-82): rule 2 needs the page's
original, which is used as is when this build read it, read in browser text now when it is queued, and
otherwise obtained by one plain Nimble extract (1 unit, D-83); each original at most once per build.

Every call reserves its full table cost first, durably, through the build's ledger (the build's 80 units
and, in a batch, the batch's budget, D-91, D-94), and is not started when it does not fit; when the budget
cannot cover every page, research-cited and company-host pages are read first, then the others in the
order the searches returned them. A refused call (error status) costs nothing and is retried after 1.1 s,
at most 3 times; a call that times out or loses its connection costs its units. Refused after its
retries, a Nimble search goes once through Tavily (lite, 8 units) when Tavily is configured, a rendered
extract goes to Kernel when a session can be had, and a research run is done without (D-93).

A build has a time allowance: against the mock it ends about 9 s after it started, not counting the
time it spends waiting to retry a 429 (stage-2.md "Rate limits"); against the live providers within
300 s. No call is started, and no refusal retried, once too little of the allowance is left for it.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass, replace
from typing import Any, Awaitable, Callable, TypeVar
from urllib.parse import urlparse, urlsplit

from web_router import AsyncWebRouter, ExtractFailedError, ProviderError, WebRouterError

from app.browsers import KernelPages, KernelUnavailable, kernel_configured
from app.builds import BuildOutcome
from app.candidates import claim_candidate, page_candidates
from app.domains import normalise_host
from app.ledger import Reservation, Spending
from app.lineage import resolve_origin, url_key
from app.pages import page_meta
from app.support import FIELDS, STATEMENT_PHRASES, TITLE_PHRASES, TITLES, company_name, names_company, split_page
from app.timeline import PageVersion

log = logging.getLogger("dossier.research")

NIMBLE = "nimble"
KERNEL = "kernel"
TAVILY = "tavily"
LIVE_HOST = "sdk.nimbleway.com"
COST_SEARCH_LITE = 1
COST_TAVILY_SEARCH_LITE = 8
COST_RENDER = 3
COST_EXTRACT = 1  # a plain Nimble extract: the served text, header included, for an original's lineage
COST_KERNEL_PAGE = 1
COST_RESEARCH = 25
MAX_RESULTS = 10
RENDER_EXTRA_SEARCHES = 4  # searches beyond the domain search on the render path (D-58, D-59)

CALL_TIMEOUT = 45.0  # per request; never below the 30 s stage-1.md requires against live providers
RESEARCH_TIMEOUT = 150.0
# (allowance, least time left to start a call): live calls may take tens of seconds and must get 30 s;
# against the mock, calls that answer within a second leave the build done within 10 s.
LIVE_ALLOWANCE, LIVE_MIN_WINDOW = 285.0, 30.0
MOCK_ALLOWANCE, MOCK_MIN_WINDOW = 9.0, 1.0
MAX_RETRIES = 3
RETRY_DELAY = 1.1  # a call repeated within a second of a 429 is refused again
RESEARCH_FIELD_TYPES = {
    "legal_name": "string", "hq_city": "string", "ceo": "string", "founded_year": "integer",
    "headcount_range": "string", "funding_total": "integer",
}

T = TypeVar("T")


def tavily_configured() -> bool:
    """Tavily is the search failover only when its key is set (D-93)."""
    return bool(os.environ.get("TAVILY_API_KEY"))


def is_live() -> bool:
    """Whether Nimble is the live endpoint: ``NIMBLE_BASE_URL`` unset or pointing at the live host."""
    base = os.environ.get("NIMBLE_BASE_URL")
    return base is None or urlparse(base).hostname == LIVE_HOST


def research_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {name: {"type": [kind, "null"]} for name, kind in RESEARCH_FIELD_TYPES.items()},
    }


def research_query(domain: str) -> str:
    return (f"Company profile of {domain}: its registered legal name, headquarters city, chief executive, "
            f"founding year, headcount range and total equity funding raised in US dollars.")


def field_queries(prefix: str) -> list[str]:
    return [f"{prefix} {' '.join(STATEMENT_PHRASES[field])}" for field in FIELDS]


def executive_queries(prefix: str) -> list[str]:
    """The executives' search (D-73): one query with every title's statement phrases."""
    return [f"{prefix} {' '.join(phrase for title in TITLES for phrase in TITLE_PHRASES[title])}"]


class WebResearcher:
    """Researches companies through Nimble (and Kernel sessions when configured), called through WebRouter."""

    def __init__(self) -> None:
        self._router: AsyncWebRouter | None = None
        self._kernel: KernelPages | None = None

    def _client(self) -> AsyncWebRouter:
        if self._router is None:
            config: dict[str, dict[str, Any]] = {NIMBLE: {"max_retries": 0, "timeout": CALL_TIMEOUT}}
            if kernel_configured():
                config[KERNEL] = {"base_url": os.environ["KERNEL_BASE_URL"], "timeout": CALL_TIMEOUT}
            if tavily_configured():
                base = os.environ.get("TAVILY_BASE_URL")
                config[TAVILY] = {"timeout": CALL_TIMEOUT, **({"api_base_url": base} if base else {})}
            self._router = AsyncWebRouter(NIMBLE, provider_config=config, router=None)
            if kernel_configured():
                self._kernel = KernelPages(self._router)
        return self._router

    async def research(self, domain: str, spending: Spending, retrieved_at: str) -> BuildOutcome:
        router = self._client()
        return await _Build(router, self._kernel, domain, spending, retrieved_at, live=is_live(),
                            tavily=tavily_configured()).run()


@dataclass
class _Result:
    """A search result worth reading, in the order the build met it."""

    url: str
    order: int
    priority: int  # 0: research-cited or on the company's host; 1: elsewhere


class _Build:
    def __init__(self, router: AsyncWebRouter, kernel: KernelPages | None, domain: str,
                 spending: Spending, retrieved_at: str, live: bool, tavily: bool = False) -> None:
        self.router = router
        self.kernel = kernel
        self.domain = domain
        self.name = company_name(domain)
        self.spending = spending
        self.tavily = tavily
        self.retrieved_at = retrieved_at
        self.live = live
        self.started = time.monotonic()
        self.allowance, self.min_window = (LIVE_ALLOWANCE, LIVE_MIN_WINDOW) if live else (MOCK_ALLOWANCE,
                                                                                          MOCK_MIN_WINDOW)
        self.units = 0  # units reserved and kept
        self.succeeded = False  # some provider call succeeded (or answered that a URL has no page)
        self.attempted = False  # some provider call was sent
        self.budget_blocked = False  # some call was not made because the build's or batch's budget had no room
        self.nimble_search_refused = False  # a Nimble search was refused after its retries (D-93)
        self.kernel_path = kernel is not None and kernel.available()
        self.searches = 0
        self.seen: set[str] = set()  # every URL queued for reading
        self.to_read: list[_Result] = []
        self.read: set[str] = set()  # every URL read (or tried) in browser text
        self.read_ok: set[str] = set()  # every URL whose browser text was obtained
        self.versions: dict[str, PageVersion] = {}  # what was gathered from each URL, in reading order
        self.texts: dict[object, str] = {}  # served text obtained in this build, by URL key (D-80)
        self.originals: dict[object, asyncio.Future[str | None]] = {}  # each original obtained once (D-82)
        self.origins: dict[str, str] = {}  # the origin of every page read that gave candidates
        self.original_fetches = 0
        self.cited: list[tuple[str, Any, str, str]] = []  # research claims: (field, value, url, excerpt)
        self.names: set[str] = set()
        # 429 waits do not count toward the allowance: (waits in progress, when they began, total waited)
        self._waiting = 0
        self._wait_began = 0.0
        self._waited = 0.0

    # --- phases ---------------------------------------------------------------------------------------

    async def run(self) -> BuildOutcome:
        # The research run is reserved first and runs beside the searches, on both paths (D-43, D-59).
        research = asyncio.ensure_future(self.research_run())
        try:
            name_phase = await (self.search_all() if self.kernel_path else self.search_capped())
            await research
            await self.read_pending()
            if name_phase:
                # The name finds pages the domain does not: other sites naming the company.
                await self.search_each(field_queries(self.name))
                await self.read_pending()
        finally:
            if not research.done():
                research.cancel()
        self.add_claims()
        log.info("build of %s: %d searches, %d originals fetched, %d units, %s path", self.domain,
                 self.searches, self.original_fetches, self.units, "kernel" if self.kernel_path else "render")
        # A build that could make no call for want of budget completes with what it has: nothing (D-91).
        blocked_only = not self.attempted and self.budget_blocked
        return BuildOutcome(succeeded=self.succeeded or blocked_only, versions=list(self.versions.values()))

    async def search_all(self) -> bool:
        """Kernel path (D-59): the domain, the name, and the domain with each field's phrases and every
        executive title's phrases. No investors search: on the cost workload it spent 11 units and gained
        no correct field (D-88).

        Returns whether the name search found pages the domain searches did not, which calls for the
        name with each field's phrases as well.
        """
        domain_urls, name_urls = await self.search_each([self.domain, self.name])
        for urls in await self.search_each([*field_queries(self.domain), *executive_queries(self.domain)]):
            domain_urls |= urls
        return bool(name_urls - domain_urls)

    async def search_capped(self) -> bool:
        """Render path (D-59): the same queries in the same order, at most RENDER_EXTRA_SEARCHES beyond the
        domain search, one at a time, stopping at the first that finds nothing an earlier one had not."""
        queries = [self.domain, self.name, *field_queries(self.domain), *executive_queries(self.domain),
                   *field_queries(self.name)]
        found: set[str] = set()
        for query in queries[:1 + RENDER_EXTRA_SEARCHES]:
            urls = self.take_results(await self.search(query))
            if not urls - found:
                break
            found |= urls
        return False

    async def search_each(self, queries: list[str]) -> list[set[str]]:
        """Run the searches at once; the URLs worth reading each returned."""
        return [self.take_results(response) for response in await asyncio.gather(*map(self.search, queries))]

    def take_results(self, response: Any) -> set[str]:
        """Queue the new results worth reading; return the URLs of every result worth reading."""
        worth = set()
        for result in getattr(response, "results", None) or []:
            url = result.url
            if not url or not self.worth_reading(url, f"{result.title or ''}\n{result.content or ''}"):
                continue
            worth.add(url)
            if url not in self.seen:
                self.seen.add(url)
                self.to_read.append(_Result(url, len(self.to_read), 0 if self.on_company_host(url) else 1))
        return worth

    def on_company_host(self, url: str) -> bool:
        try:
            return normalise_host(urlsplit(url).hostname or "") == self.domain
        except ValueError:
            return False

    def worth_reading(self, url: str, title_and_snippet: str) -> bool:
        """On the company's host, or naming the company (by domain, name or a legal name learnt) where it shows."""
        if self.on_company_host(url) or names_company(title_and_snippet, self.domain):
            return True
        return any(name in title_and_snippet for name in self.names)

    async def read_pending(self) -> None:
        """Read every queued page not read yet, research-cited and company pages first, as the budget allows;
        then resolve the origin of every page that gave candidates."""
        pending = sorted((r for r in self.to_read if r.url not in self.read), key=lambda r: (r.priority, r.order))
        await self.read_results(pending)
        await self.resolve_origins()

    async def read_results(self, results: list[_Result]) -> None:
        for result in results:
            self.read.add(result.url)
        texts = await asyncio.gather(*(self.read_page(r.url) for r in results))
        for result, served in zip(results, texts):
            if served is None:
                continue
            provider, text = served
            self.read_ok.add(result.url)
            self.texts[url_key(result.url)] = text
            found = page_candidates(result.url, text, self.domain, provider, self.retrieved_at)
            true_from = page_meta(text, result.url, self.domain).true_from
            self.versions[result.url] = PageVersion(result.url, true_from, tuple(found))
            self.names.update(c.value for c in found if c.field == "legal_name" and isinstance(c.value, str))

    async def resolve_origins(self) -> None:
        """Give every candidate of every page read its page's origin (D-82), obtaining originals as needed.

        Reading a queued page as an original can add pages with candidates, so this repeats until none is
        left without an origin.
        """
        while True:
            todo = [url for url, version in self.versions.items()
                    if url in self.read_ok and url not in self.origins and version.candidates]
            if not todo:
                return
            found = await asyncio.gather(*(resolve_origin(url, split_page(self.texts[url_key(url)])[0], self.domain,
                                                          self.original) for url in todo))
            for url, origin in zip(todo, found):
                self.origins[url] = origin
                version = self.versions[url]
                self.versions[url] = replace(version, candidates=tuple(replace(c, origin=origin)
                                                                       for c in version.candidates))

    async def original(self, url: str) -> str | None:
        """The served text of an original, obtained at most once per build (D-82, D-83)."""
        key = url_key(url)
        if key not in self.originals:
            self.originals[key] = asyncio.ensure_future(self._obtain_original(url, key))
        return await self.originals[key]

    async def _obtain_original(self, url: str, key: object) -> str | None:
        """A page already read in this build is its own original; a queued page not yet read is read now in
        browser text (no URL is read twice, D-73); any other URL by a plain extract, 1 unit (D-83)."""
        if key in self.texts:
            return self.texts[key]
        queued = next((r for r in self.to_read if url_key(r.url) == key), None)
        if queued is not None:
            if queued.url not in self.read:
                await self.read_results([queued])
            return self.texts.get(key)
        self.original_fetches += 1
        response = await self.call(COST_EXTRACT, lambda: self.router.extract([url], data_apis=False), retry_lost=True)
        text = response.documents[0].content if response not in (None, REFUSED) and response.documents else None
        if text:
            self.texts[key] = text
        return text or None

    def add_claims(self) -> None:
        """Research claims whose cited page was not read in browser text become candidates when they hold alone;
        the candidates from one such URL are that URL's version, with no ``true_from`` (D-61, D-65)."""
        for field, raw_value, url, excerpt in self.cited:
            if url in self.read_ok:
                continue
            found = claim_candidate(field, raw_value, url, excerpt, self.domain, self.retrieved_at)
            if found is None:
                continue
            gathered = self.versions.get(url)
            if gathered is None or found not in gathered.candidates:
                self.versions[url] = PageVersion(url, None, (*(gathered.candidates if gathered else ()), found))

    # --- provider calls -----------------------------------------------------------------------------------

    async def search(self, query: str) -> Any:
        """A lite Nimble search; refused after its retries, the same query once through Tavily (D-93). Once a
        Nimble search has been refused after its retries, the build's later searches go straight to Tavily, so
        the retries do not use up the build's time."""
        self.searches += 1
        if not self.nimble_search_refused:
            result = await self.call(COST_SEARCH_LITE, lambda: self.router.search(
                query, search_depth="lite", max_results=MAX_RESULTS, data_apis=False), retry_lost=True,
                domain_search=query == self.domain)
            if result is not REFUSED:
                return result
            self.nimble_search_refused = True
        if not self.tavily:
            return None
        log.info("search for %s refused by nimble: through tavily", self.domain)
        result = await self.call(COST_TAVILY_SEARCH_LITE, lambda: self.router.search(
            query, provider=TAVILY, search_depth="lite", max_results=MAX_RESULTS, data_apis=False),
            retry_lost=False, retries=0)
        return None if result is REFUSED else result

    async def read_page(self, url: str) -> tuple[str, str] | None:
        """The page's browser text and the provider that served it, or None when it could not be read.

        Through a Kernel session when one can be had, else Nimble's rendered extract; a rendered extract
        refused after its retries goes to Kernel when it is available (D-93).
        """
        if self.kernel is not None and self.kernel.available():
            served = await self.kernel_read(url)
            if served is not REFUSED:
                return served  # type: ignore[return-value]
        response = await self.call(COST_RENDER, lambda: self.router.extract(
            [url], data_apis=False, provider_options={"render": True}), retry_lost=True)
        if response is REFUSED:
            if self.kernel is not None and self.kernel.available():
                served = await self.kernel_read(url)
                return None if served is REFUSED else served  # type: ignore[return-value]
            return None
        if response is None or not response.documents:
            return None
        text = response.documents[0].content
        return (NIMBLE, text) if text else None

    async def kernel_read(self, url: str) -> tuple[str, str] | None | object:
        """The page loaded in a Kernel session (1 unit): its text, ``None`` when the URL has no page (nothing
        charged), or REFUSED when no session could serve it."""
        reservation = self._reserve(COST_KERNEL_PAGE)
        if reservation is None:
            return None
        self.attempted = True
        try:
            text = await self.kernel.load(url, timeout=self.call_timeout())  # type: ignore[union-attr]
        except KernelUnavailable as error:
            if not error.charged:
                self._release(reservation)
            return REFUSED
        self.succeeded = True
        if text is None:  # no page at this URL: nothing served, nothing charged
            self._release(reservation)
            return None
        return KERNEL, text

    async def research_run(self) -> None:
        timeout = min(RESEARCH_TIMEOUT, LIVE_ALLOWANCE - self.elapsed())
        response = await self.call(COST_RESEARCH, lambda: asyncio.wait_for(self.router.research(
            research_query(self.domain), output_schema=research_schema(), timeout=None), timeout), retry_lost=False)
        if response is None or response is REFUSED:
            return  # the build continues without it (D-93)
        structured = response.structured if isinstance(response.structured, dict) else {}
        for citation in response.citations or []:
            field = (citation.field or "").removeprefix("$.").strip()
            if field not in FIELDS or not citation.url:
                continue
            extra = citation.extra if isinstance(citation.extra, dict) else {}
            for excerpt in extra.get("excerpts") or [citation.snippet]:
                if isinstance(excerpt, str):
                    self.cited.append((field, structured.get(field), citation.url, excerpt))
            if citation.url not in self.seen:
                self.seen.add(citation.url)
                self.to_read.append(_Result(citation.url, len(self.to_read), 0))

    # --- time and budget ----------------------------------------------------------------------------------

    def elapsed(self) -> float:
        """Time since the build started, not counting time spent waiting to retry a 429."""
        now = time.monotonic()
        waiting = now - self._wait_began if self._waiting else 0.0
        return now - self.started - self._waited - waiting

    def call_timeout(self) -> float:
        return CALL_TIMEOUT if self.live else max(self.allowance - self.elapsed(), self.min_window)

    def _time_for_call(self, after: float = 0.0) -> bool:
        """Whether a call started ``after`` seconds from now still fits the allowance."""
        return self.allowance - self.elapsed() - after >= self.min_window

    def _reserve(self, cost: int, domain_search: bool = False) -> Reservation | None:
        """Reserve a call's units (durably, D-94) when the allowance and the budgets leave room for it."""
        if not self._time_for_call():
            return None
        reservation = self.spending.reserve(cost, domain_search)
        if reservation is None:
            self.budget_blocked = True
            return None
        self.units += cost
        return reservation

    def _release(self, reservation: Reservation) -> None:
        self.spending.release(reservation)
        self.units -= reservation.cost

    async def _wait_after_429(self) -> None:
        if self._waiting == 0:
            self._wait_began = time.monotonic()
        self._waiting += 1
        try:
            await asyncio.sleep(RETRY_DELAY)
        finally:
            self._waiting -= 1
            if self._waiting == 0:
                self._waited += time.monotonic() - self._wait_began

    async def call(self, cost: int, make: Callable[[], Awaitable[T]], retry_lost: bool, retries: int = MAX_RETRIES,
                   domain_search: bool = False) -> T | None | object:
        """One provider call with retries: its result; ``None`` when it was not made, was lost or found no page;
        REFUSED when the provider refused it (error status) on its last attempt.

        Every attempt reserves the call's units first. A refusal releases them (it cost nothing) and is retried
        when it is a 429 or 5xx, after waiting. A lost call (timeout, connection failure) keeps them, and is
        retried only when ``retry_lost``. An extract answered with no page keeps them and is not retried.
        """
        reservation = self._reserve(cost, domain_search)
        if reservation is None:
            return None
        for attempt in range(retries + 1):
            if attempt and (reservation := self._reserve(cost, domain_search)) is None:
                return None
            self.attempted = True
            try:
                result = await make()
            except asyncio.CancelledError:
                raise
            except Exception as error:  # noqa: BLE001 -- every provider failure ends here, never in the request
                outcome, status = _classify(error)
                log.info("call for %s: %s (attempt %d): %s", self.domain, outcome, attempt + 1, error)
                last = attempt == retries
                if outcome == _NO_PAGE:
                    self.succeeded = True
                    return None
                if outcome == _LOST:
                    if last or not retry_lost:
                        return None
                    continue
                self._release(reservation)
                if outcome == _REFUSED or last:
                    return REFUSED
                if status == 429:
                    await self._wait_after_429()  # not counted toward the allowance
                    if not self._time_for_call():
                        return REFUSED
                    continue
                if not self._time_for_call(after=RETRY_DELAY):
                    return REFUSED
                await asyncio.sleep(RETRY_DELAY)
                continue
            self.succeeded = True
            return result
        return None


REFUSED = object()  # what call() gives for a call the provider refused on its last attempt
_NO_PAGE, _LOST, _REFUSED, _RETRYABLE = "no page", "lost", "refused", "refused, retryable"


def _classify(error: Exception) -> tuple[str, int | None]:
    """What a failed call was -- refused with an error status (retryable for 429 and 5xx), lost, or no page --
    and its status.

    A refusal carries the provider's error status; a timeout or connection failure carries none.
    """
    if isinstance(error, ProviderError):
        status = getattr(error, "status_code", None)
        if status == 429 or (status is not None and status >= 500):
            return _RETRYABLE, status
        if isinstance(error, ExtractFailedError):
            return _NO_PAGE, status
        return (_LOST if status is None else _REFUSED), status
    if isinstance(error, WebRouterError):
        return _REFUSED, None  # configuration or parameter errors: nothing was sent
    return _LOST, None
