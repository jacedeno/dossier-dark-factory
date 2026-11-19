"""Reading pages as a browser shows them through Kernel sessions (decisions D-40, D-41).

One process-wide pool of at most :data:`MAX_SESSIONS` Kernel sessions, opened through WebRouter's
``open_browser("kernel")`` and driven with Playwright over the session's CDP URL (no browser runs in
this container). Each session loads several pages at once; a page's text is the loaded page's
``document.body.innerText``, with nothing clicked. Sessions are reused across builds and released
after :data:`IDLE_RELEASE` seconds unused.

The pool never makes a build wait long: when no session can be had quickly (the provider's cap,
an open answered with an error, every slot busy) :meth:`KernelPages.load` raises
:class:`KernelUnavailable` and the build reads the page another way. An open answered with an error
keeps the pool closed for :data:`ERROR_PAUSE` seconds, a 429 for :data:`RATE_LIMIT_PAUSE`, so a
provider that cannot open sessions costs builds no time.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any

from web_router import AsyncWebRouter

log = logging.getLogger("dossier.browsers")

PROVIDER = "kernel"
MAX_SESSIONS = 2
PAGES_PER_SESSION = 4
IDLE_RELEASE = 30.0
REAP_EVERY = 5.0
SLOT_WAIT = 3.0  # a cold start (driver, two opens) can hold every slot for about a second
OPEN_TIMEOUT = 10.0
CONNECT_TIMEOUT_MS = 10_000
ERROR_PAUSE = 60.0
RATE_LIMIT_PAUSE = 2.0
MISSING_PAGE_ERRORS = ("ERR_NAME_NOT_RESOLVED", "ERR_NAME_RESOLUTION_FAILED", "ERR_ADDRESS_UNREACHABLE")


class KernelUnavailable(Exception):
    """No Kernel session could serve this page now; read it another way.

    ``charged`` is set when the page may have been served (and billed) before the load was given up.
    """

    def __init__(self, message: str, charged: bool = False) -> None:
        super().__init__(message)
        self.charged = charged


@dataclass
class _Session:
    handle: Any  # web_router AsyncBrowserHandle
    browser: Any  # playwright Browser
    context: Any  # playwright BrowserContext
    active: int = 0
    last_used: float = field(default_factory=time.monotonic)


def kernel_configured() -> bool:
    """Kernel is used only when both its key and its base URL are set (D-40)."""
    return bool(os.environ.get("KERNEL_API_KEY")) and bool(os.environ.get("KERNEL_BASE_URL"))


class KernelPages:
    """The process-wide Kernel session pool."""

    def __init__(self, router: AsyncWebRouter) -> None:
        self._router = router
        self._playwright: Any = None
        self._sessions: list[_Session] = []
        self._slots = asyncio.Semaphore(MAX_SESSIONS * PAGES_PER_SESSION)
        self._open_lock = asyncio.Lock()
        self._closed_until = 0.0
        self._reaper: asyncio.Task[None] | None = None

    def available(self) -> bool:
        return time.monotonic() >= self._closed_until

    async def load(self, url: str, timeout: float) -> str | None:
        """The text of ``url`` loaded in a session (1 unit), or None when the URL has no page (nothing charged).

        Raises :class:`KernelUnavailable` when no session can serve it.
        """
        if not self.available():
            raise KernelUnavailable("kernel sessions paused")
        try:
            await asyncio.wait_for(self._slots.acquire(), SLOT_WAIT)
        except asyncio.TimeoutError:
            log.info("kernel: every slot busy, reading %s another way", url)
            raise KernelUnavailable("every kernel slot is busy") from None
        try:
            for _ in range(2):  # a session that vanished is replaced once
                session = await self._session_with_room()
                session.active += 1
                try:
                    return await self._load_in(session, url, timeout)
                except _SessionLost:
                    await self._drop(session)
                finally:
                    session.active -= 1
                    session.last_used = time.monotonic()
            raise KernelUnavailable("kernel sessions keep vanishing")
        finally:
            self._slots.release()

    # --- sessions -------------------------------------------------------------------------------------

    async def _session_with_room(self) -> _Session:
        """A session with a free page slot: an idle one, else a new one while under the cap, else the least busy."""
        async with self._open_lock:
            usable = [s for s in self._sessions if s.active < PAGES_PER_SESSION]
            least_busy = min(usable, key=lambda s: s.active) if usable else None
            if least_busy is not None and (least_busy.active == 0 or len(self._sessions) >= MAX_SESSIONS):
                return least_busy
            try:
                session = await self._open()
            except KernelUnavailable:
                if least_busy is not None:
                    return least_busy
                raise
            self._sessions.append(session)
            self._start_reaper()
            return session

    async def _open(self) -> _Session:
        if not self.available():
            raise KernelUnavailable("kernel sessions paused")
        try:
            handle = await asyncio.wait_for(self._router.open_browser(PROVIDER), OPEN_TIMEOUT)
        except Exception as error:  # noqa: BLE001 -- every failed open sends the build to the fallback
            status = getattr(error, "status_code", None)
            self._closed_until = time.monotonic() + (RATE_LIMIT_PAUSE if status == 429 else ERROR_PAUSE)
            log.info("kernel open failed (%s): %s", status, error)
            raise KernelUnavailable(f"kernel open failed: {error}") from None
        try:
            await self._start_playwright()
            browser = await self._playwright.chromium.connect_over_cdp(handle.cdp_url, timeout=CONNECT_TIMEOUT_MS)
            context = browser.contexts[0] if browser.contexts else await browser.new_context()
        except Exception as error:  # noqa: BLE001
            self._closed_until = max(self._closed_until, time.monotonic() + ERROR_PAUSE)
            log.info("kernel connect failed: %s", error)
            await _quietly(handle.release())
            raise KernelUnavailable(f"kernel connect failed: {error}") from None
        return _Session(handle=handle, browser=browser, context=context)

    async def _start_playwright(self) -> None:
        """Start the Playwright driver once; a driver that cannot start keeps Kernel closed for good."""
        if self._playwright is not None:
            return
        from playwright.async_api import async_playwright

        try:
            self._playwright = await async_playwright().start()
        except Exception:
            self._closed_until = float("inf")
            raise

    async def _drop(self, session: _Session) -> None:
        if session in self._sessions:
            self._sessions.remove(session)
        await _quietly(session.browser.close())
        await _quietly(session.handle.release())

    def _start_reaper(self) -> None:
        if self._reaper is None or self._reaper.done():
            self._reaper = asyncio.get_running_loop().create_task(self._reap())

    async def _reap(self) -> None:
        """Release sessions unused for IDLE_RELEASE seconds; stop once none is left."""
        while self._sessions:
            await asyncio.sleep(REAP_EVERY)
            now = time.monotonic()
            for session in list(self._sessions):
                if session.active == 0 and now - session.last_used > IDLE_RELEASE:
                    await self._drop(session)

    # --- pages ----------------------------------------------------------------------------------------

    async def _load_in(self, session: _Session, url: str, timeout: float) -> str | None:
        try:
            page = await session.context.new_page()
        except Exception as error:  # noqa: BLE001 -- the browser or its connection is gone
            raise _SessionLost(str(error)) from None
        try:
            try:
                response = await page.goto(url, wait_until="load", timeout=max(timeout, 1.0) * 1000)
            except Exception as error:  # noqa: BLE001
                message = str(error)
                if any(code in message for code in MISSING_PAGE_ERRORS):
                    return None
                if "Timeout" in type(error).__name__ or "Timeout" in message:
                    raise KernelUnavailable(f"page load timed out: {message}", charged=True) from None
                raise _SessionLost(message) from None
            status = response.status if response is not None else 0
            if status == 404:
                return None
            if status != 200:
                raise KernelUnavailable(f"page answered {status}")
            text = await page.evaluate("() => document.body ? document.body.innerText : ''")
            return text if isinstance(text, str) else ""
        finally:
            await _quietly(page.close())


class _SessionLost(Exception):
    pass


async def _quietly(awaitable: Any) -> None:
    try:
        await awaitable
    except Exception:  # noqa: BLE001 -- cleanup of something already gone
        pass
