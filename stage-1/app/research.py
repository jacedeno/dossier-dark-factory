"""The research pipeline: provider calls through WebRouter, cost accounting and gathering (spec §8, §9).

One build, in rounds:

1. Search (``lite``) for the normalised domain -- the build's one domain search -- and for the
   company's name, concurrently.
2. Extract the full text of every result page whose snippet names the company but may have been
   cut short.
3. For each field still unknown (and when a first-round search answered), search for the domain with
   the field's statement phrases, then extract as in 2.
4. When fields are still unknown, start one Nimble research run asking for all six fields and keep
   the claims whose excerpt supports the claimed value.

Every call reserves its full table cost first and is not started when it would take the build above
the budget. A refused call (error status) costs nothing and is retried; a call that times out or loses
its connection costs its units.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any, Awaitable, Callable, TypeVar
from urllib.parse import urlparse

from web_router import AsyncWebRouter, ExtractFailedError, ProviderError, WebRouterError

from app.builds import BuildOutcome
from app.evidence import Support, claim_supports, decide_fields, known_fields, page_supports, snippet_supports
from app.support import FIELDS, STATEMENT_PHRASES, company_name, names_company

log = logging.getLogger("dossier.research")

PROVIDER = "nimble"
LIVE_HOST = "sdk.nimbleway.com"
BUDGET_UNITS = 80
COST_SEARCH_LITE = 1
COST_EXTRACT = 1
COST_RESEARCH = 25
MAX_RESULTS = 10
# Nimble's lite search returns the first 300 characters of a page's prose; a shorter snippet is the whole prose.
LITE_SNIPPET_LIMIT = 300

CALL_TIMEOUT = 45.0  # per request; never below the 30 s the spec requires against live providers
BUILD_DEADLINE = 285.0  # a build ends within 300 s
RESEARCH_TIMEOUT = 150.0
MIN_CALL_WINDOW = 30.0
MAX_RETRIES = 3
RETRY_DELAY = 1.1  # a call repeated within a second of a 429 is refused again
RESEARCH_FIELD_TYPES = {
    "legal_name": "string", "hq_city": "string", "ceo": "string", "founded_year": "integer",
    "headcount_range": "string", "funding_total": "integer",
}

T = TypeVar("T")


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


class WebResearcher:
    """Researches companies through Nimble, called through WebRouter."""

    def __init__(self) -> None:
        self._router: AsyncWebRouter | None = None

    def _client(self) -> AsyncWebRouter:
        if self._router is None:
            self._router = AsyncWebRouter(
                PROVIDER,
                provider_config={PROVIDER: {"max_retries": 0, "timeout": CALL_TIMEOUT}},
                router=None,
            )
        return self._router

    async def research(self, domain: str, spend: Callable[[int], None]) -> BuildOutcome:
        return await _Build(self._client(), domain, spend, live=is_live()).run()


class _Build:
    def __init__(self, router: AsyncWebRouter, domain: str, spend: Callable[[int], None], live: bool) -> None:
        self.router = router
        self.domain = domain
        self.spend = spend
        self.live = live
        self.started = time.monotonic()
        self.reserved = 0
        self.succeeded = False
        self.supports: list[Support] = []
        self.seen_urls: set[str] = set()

    # --- rounds ---------------------------------------------------------------------------------------

    async def run(self) -> BuildOutcome:
        first = await asyncio.gather(self.search(self.domain), self.search(company_name(self.domain)))
        await self.absorb(first)
        missing = self.missing()
        searching = any(response is not None for response in first)  # a search that never answered stays down
        if missing and searching:
            queries = [f"{self.domain} {' '.join(STATEMENT_PHRASES[field])}" for field in missing]
            await self.absorb(await asyncio.gather(*(self.search(query) for query in queries)))
        if self.missing():
            await self.research_run()
        return BuildOutcome(succeeded=self.succeeded, fields=decide_fields(self.supports))

    def missing(self) -> list[str]:
        known = known_fields(self.supports)
        return [field for field in FIELDS if field not in known]

    async def absorb(self, responses: list[Any]) -> None:
        """Take supporting excerpts from new result pages, extracting those whose snippet may be cut."""
        to_extract = []
        for response in responses:
            for result in getattr(response, "results", None) or []:
                url = result.url
                if not url or url in self.seen_urls:
                    continue
                self.seen_urls.add(url)
                snippet = result.content or ""
                complete = not self.live and len(snippet) < LITE_SNIPPET_LIMIT
                self.supports.extend(snippet_supports(url, snippet, complete, self.domain, PROVIDER))
                if not complete and names_company(f"{result.title}\n{snippet}", self.domain):
                    to_extract.append(url)
        pages = await asyncio.gather(*(self.extract(url) for url in to_extract))
        for url, text in zip(to_extract, pages):
            if text:
                self.supports.extend(page_supports(url, text, self.domain, PROVIDER))

    # --- provider calls -----------------------------------------------------------------------------------

    async def search(self, query: str) -> Any:
        return await self.call(COST_SEARCH_LITE, lambda: self.router.search(
            query, search_depth="lite", max_results=MAX_RESULTS, data_apis=False), retry_lost=True)

    async def extract(self, url: str) -> str | None:
        response = await self.call(COST_EXTRACT, lambda: self.router.extract([url], data_apis=False),
                                   retry_lost=True)
        if response is None or not response.documents:
            return None
        return response.documents[0].content or None

    async def research_run(self) -> None:
        window = BUILD_DEADLINE - self.elapsed()
        if window < MIN_CALL_WINDOW + 10:
            return
        timeout = min(RESEARCH_TIMEOUT, window)
        response = await self.call(COST_RESEARCH, lambda: asyncio.wait_for(self.router.research(
            research_query(self.domain), output_schema=research_schema(), timeout=None), timeout), retry_lost=False)
        if response is None:
            return
        structured = response.structured if isinstance(response.structured, dict) else {}
        for citation in response.citations or []:
            field = (citation.field or "").removeprefix("$.").strip()
            if field not in FIELDS or not citation.url:
                continue
            extra = citation.extra if isinstance(citation.extra, dict) else {}
            excerpts = [e for e in (extra.get("excerpts") or [citation.snippet]) if isinstance(e, str)]
            self.supports.extend(claim_supports(field, structured.get(field), citation.url, excerpts, self.domain))

    def elapsed(self) -> float:
        return time.monotonic() - self.started

    def _reserve(self, cost: int) -> bool:
        if self.reserved + cost > BUDGET_UNITS:
            return False
        if BUILD_DEADLINE - self.elapsed() < MIN_CALL_WINDOW:
            return False
        self.reserved += cost
        return True

    async def call(self, cost: int, make: Callable[[], Awaitable[T]], retry_lost: bool) -> T | None:
        """One provider call with retries; ``None`` when it never succeeded.

        A refusal (error status) frees its reservation and is retried when it is a 429 or 5xx. A lost
        call (timeout, connection failure) is charged, and retried only when ``retry_lost`` and the
        budget allows another reservation. An extract answered with no page is charged and not retried.
        """
        if not self._reserve(cost):
            return None
        for attempt in range(MAX_RETRIES + 1):
            try:
                result = await make()
            except asyncio.CancelledError:
                raise
            except Exception as error:  # noqa: BLE001 -- every provider failure ends here, never in the request
                outcome = _classify(error)
                log.info("%s call for %s: %s (attempt %d): %s", PROVIDER, self.domain, outcome, attempt + 1, error)
                last = attempt == MAX_RETRIES
                if outcome == _NO_PAGE:
                    self.spend(cost)
                    self.succeeded = True
                    return None
                if outcome == _LOST:
                    self.spend(cost)
                    if last or not retry_lost or not self._reserve(cost):
                        return None
                    continue
                if outcome == _REFUSED or last:
                    self.reserved -= cost
                    return None
                await asyncio.sleep(RETRY_DELAY)
                continue
            self.spend(cost)
            self.succeeded = True
            return result
        return None


_NO_PAGE, _LOST, _REFUSED, _RETRYABLE = "no page", "lost", "refused", "refused, retryable"


def _classify(error: Exception) -> str:
    """What a failed call was: refused with an error status (retryable for 429 and 5xx), lost, or no page.

    A refusal carries the provider's error status; a timeout or connection failure carries none.
    """
    if isinstance(error, ProviderError):
        status = getattr(error, "status_code", None)
        if status == 429 or (status is not None and status >= 500):
            return _RETRYABLE
        if isinstance(error, ExtractFailedError):
            return _NO_PAGE
        return _LOST if status is None else _REFUSED
    if isinstance(error, WebRouterError):
        return _REFUSED  # configuration or parameter errors: nothing was sent
    return _LOST
