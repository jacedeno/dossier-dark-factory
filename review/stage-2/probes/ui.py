"""Reviewer's stage-2 browser probes (ledger S-50..S-75, S-81, S-83), Playwright in review/.venv.

Preconditions: env.sh up <stage-2 dir> (sample corpus). Run: review/stage-2/py ui.py <out-dir> [names]
Screenshots of every screen and state at 375 px and 1280 px go to <out-dir>/shots/ for the
reviewer's own product-quality read (ledger V rows).
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "oracle"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "stage-1", "probes"))
from playwright.sync_api import Route, sync_playwright  # noqa: E402

from client import SVC, Mock, Svc, dump  # noqa: E402
from evidence2 import load_corpus  # noqa: E402

SAMPLE = "/home/geekendzone/repos/sf-buildathon-2026/challenges/dossier/web/corpus/sample"
FIELDS = ("legal_name", "hq_city", "ceo", "founded_year", "headcount_range", "funding_total")
WIDTHS = (375, 1280)
EMAIL, PW, NAME = "rev@example.com", "correct horse", "Rev"


class Res:
    def __init__(self):
        self.rows = []

    def check(self, name, ok, detail=""):
        self.rows.append({"probe": name, "ok": bool(ok), "detail": str(detail)[:1500]})
        print(f"{'PASS' if ok else 'FAIL'} {name} {'' if ok and not detail else detail}"[:1800])
        return ok


def tid(page, t):
    return page.locator(f'[data-testid="{t}"]')


def present(page, t):
    return tid(page, t).count() > 0


def visible(page, t):
    loc = tid(page, t)
    return loc.count() > 0 and loc.first.is_visible()


def wait_tid(page, t, timeout=15000):
    page.wait_for_selector(f'[data-testid="{t}"]', timeout=timeout)


def no_hscroll(page):
    return page.evaluate("() => document.documentElement.scrollWidth <= document.documentElement.clientWidth")


class UI:
    def __init__(self, pw, out):
        self.b = pw.chromium.launch()
        self.out = out
        os.makedirs(os.path.join(out, "shots"), exist_ok=True)
        self.svc, self.mock = Svc(), Mock()

    def ctx(self, width=1280):
        c = self.b.new_context(viewport={"width": width, "height": 900 if width > 500 else 812})
        c.set_default_timeout(15000)
        return c

    def shot(self, page, name):
        page.screenshot(path=os.path.join(self.out, "shots", f"{name}-{page.viewport_size['width']}.png"),
                        full_page=True)

    def login(self, page, email=EMAIL, pw=PW):
        page.goto(f"{SVC}/login")
        tid(page, "login-email").fill(email)
        tid(page, "login-password").fill(pw)
        tid(page, "login-submit").click()
        wait_tid(page, "current-user")


def fresh():
    svc, mock = Svc(), Mock()
    mock.reset(0)
    svc.reset()
    return svc, mock, svc.login()


def builds(mock):
    """Number of builds in the mock log: successful domain-query searches."""
    return sum(1 for c in mock.log() if c["method"] == "search" and c.get("status") == 200
               and c.get("query") and "." in c["query"] and " " not in c["query"])


# ---------------------------------------------------------------- Q-33 auth

def q33(ui: UI, r: Res):
    fresh()
    for w in WIDTHS:
        c = ui.ctx(w)
        p = c.new_page()
        p.goto(f"{SVC}/")
        p.wait_for_load_state("networkidle")
        r.check(f"Q-33 {w} signed out / goes to login", "/login" in p.url or present(p, "login-email"), p.url)
        p.goto(f"{SVC}/signup")
        for t in ("signup-email", "signup-password", "signup-display-name", "signup-submit"):
            r.check(f"Q-33 {w} {t}", visible(p, t))
        r.check(f"Q-33 {w} no auth-error initially", not present(p, "auth-error"))
        ui.shot(p, "signup")
        tid(p, "signup-email").fill(EMAIL)
        tid(p, "signup-password").fill("short")
        tid(p, "signup-display-name").fill("X")
        tid(p, "signup-submit").click()
        p.wait_for_timeout(800)
        r.check(f"Q-33 {w} short password -> auth-error", visible(p, "auth-error"))
        ui.shot(p, "signup-error")
        mail = f"u{uuid.uuid4().hex[:8]}@example.com"
        tid(p, "signup-email").fill(mail)
        tid(p, "signup-password").fill("long enough pw")
        tid(p, "signup-display-name").fill("Mara Q")
        tid(p, "signup-submit").click()
        wait_tid(p, "current-user")
        r.check(f"Q-33 {w} signup -> current-user has display name", "Mara Q" in tid(p, "current-user").inner_text())
        r.check(f"Q-33 {w} auth-error gone after success", not present(p, "auth-error"))
        for route in ("/", "/contested", "/dossiers/brightwater-labs.test", "/dossiers/brightwater-labs.test/evidence"):
            p.goto(f"{SVC}{route}")
            p.wait_for_load_state("networkidle")
            r.check(f"Q-33 {w} current-user on {route}", visible(p, "current-user") and "Mara Q" in tid(p, "current-user").inner_text())
            r.check(f"Q-33 {w} logout-button on {route}", visible(p, "logout-button"))
        tid(p, "logout-button").click()
        p.wait_for_timeout(800)
        r.check(f"Q-33 {w} logout removes current-user", not visible(p, "current-user"))
        p.goto(f"{SVC}/login")
        tid(p, "login-email").fill(mail)
        tid(p, "login-password").fill("wrong password")
        tid(p, "login-submit").click()
        p.wait_for_timeout(800)
        r.check(f"Q-33 {w} wrong password -> auth-error", visible(p, "auth-error"))
        ui.shot(p, "login-error")
        tid(p, "login-password").fill("long enough pw")
        tid(p, "login-submit").click()
        wait_tid(p, "current-user")
        r.check(f"Q-33 {w} login ok, auth-error gone", not present(p, "auth-error"))
        c.close()


# ---------------------------------------------------------------- Q-34/35 list and research

def q34(ui: UI, r: Res):
    svc, mock, t = fresh()
    c = ui.ctx(375)
    p = c.new_page()
    ui.login(p)
    p.goto(f"{SVC}/")
    p.wait_for_load_state("networkidle")
    r.check("Q-34 empty-dossiers on empty list", visible(p, "empty-dossiers"))
    ui.shot(p, "list-empty")
    for t_ in ("research-domain", "research-submit", "dossier-search"):
        r.check(f"Q-34 {t_} visible", visible(p, t_))
    tid(p, "research-domain").fill("https://not a domain/")
    tid(p, "research-submit").click()
    p.wait_for_timeout(1000)
    r.check("Q-34 invalid domain -> research-error", visible(p, "research-error") and not present(p, "research-uncertain"))
    ui.shot(p, "list-refused")
    tid(p, "research-domain").fill("  WWW.Brightwater-Labs.TEST. ")
    tid(p, "research-submit").click()
    p.wait_for_url(re.compile(r".*/dossiers/brightwater-labs\.test$"), timeout=15000)
    r.check("Q-35 research opens /dossiers/{normalised}", True, p.url)
    wait_tid(p, "dossier-state")
    ui.shot(p, "dossier-building")
    # another client creates a dossier after this browser read the list
    p.goto(f"{SVC}/")
    p.wait_for_load_state("networkidle")
    svc.create(t, "corvid-security.test")
    svc.wait(t, "corvid-security.test")
    svc.wait(t, "brightwater-labs.test")
    n = builds(mock)
    tid(p, "research-domain").fill("corvid-security.test")
    tid(p, "research-submit").click()
    p.wait_for_url(re.compile(r".*/dossiers/corvid-security\.test$"), timeout=15000)
    p.wait_for_timeout(1500)
    r.check("Q-35 existing dossier (created elsewhere) opens, no build", builds(mock) == n, (builds(mock), n))
    p.goto(f"{SVC}/")
    wait_tid(p, "dossier-list")
    items = p.locator('[data-testid^="dossier-item-"]')
    doms = [items.nth(i).get_attribute("data-testid")[len("dossier-item-"):] for i in range(items.count())]
    r.check("Q-34 list ordered by domain", doms == sorted(doms) and len(doms) == 2, doms)
    for d in doms:
        it = tid(p, f"dossier-item-{d}")
        api = svc.req("GET", f"/dossiers/{d}", token=t).json()
        ln = api["fields"]["legal_name"]["value"]
        txt = it.inner_text()
        r.check(f"Q-34 item {d} data-state, domain, legal name",
                it.get_attribute("data-state") == api["state"] and d in txt and (ln is None or ln in txt),
                (it.get_attribute("data-state"), txt[:120]))
        href = it.get_attribute("href") or it.locator("a").first.get_attribute("href")
        r.check(f"Q-34 item {d} links to dossier", href is not None and href.rstrip("/").endswith(f"/dossiers/{d}"), href)
    ui.shot(p, "list")
    tid(p, "dossier-search").fill("CORVID")
    p.wait_for_timeout(1200)
    items = p.locator('[data-testid^="dossier-item-"]')
    r.check("Q-34 search filters (case-insensitive)", items.count() == 1, items.count())
    ln = svc.req("GET", "/dossiers/brightwater-labs.test", token=t).json()["fields"]["legal_name"]["value"]
    if ln:
        tid(p, "dossier-search").fill(ln.split()[-1].lower())
        p.wait_for_timeout(1200)
        r.check("Q-34 search matches legal name", present(p, "dossier-item-brightwater-labs.test"))
    tid(p, "dossier-search").fill("zzz-no-match")
    p.wait_for_timeout(1200)
    r.check("Q-34 empty-dossiers when nothing matches", visible(p, "empty-dossiers") and not p.locator('[data-testid^="dossier-item-"]').count())
    ui.shot(p, "list-nomatch")
    c.close()


# ---------------------------------------------------------------- Q-36/38/39 screens vs API

def fmt_ok(api_v, el_text):
    return el_text.strip() != ""


def q36(ui: UI, r: Res):
    svc, mock, t = fresh()
    corpus = sorted(load_corpus(SAMPLE))
    for d in corpus:
        svc.create(t, d)
    for d in corpus:
        svc.wait(t, d)
    for w in WIDTHS:
        c = ui.ctx(w)
        p = c.new_page()
        ui.login(p)
        for d in corpus:
            api = svc.req("GET", f"/dossiers/{d}", token=t).json()
            p.goto(f"{SVC}/dossiers/{d}")
            wait_tid(p, "field-funding_total")
            p.wait_for_timeout(300)
            r.check(f"Q-36 {w} {d} no h-scroll", no_hscroll(p))
            if w == 375 and d not in corpus[:3]:
                continue
            r.check(f"Q-36 {w} {d} dossier-domain exact", tid(p, "dossier-domain").inner_text().strip() == d)
            r.check(f"Q-36 {w} {d} dossier-state exact", tid(p, "dossier-state").inner_text().strip() == api["state"])
            r.check(f"Q-36 {w} {d} dossier-spent data-units",
                    tid(p, "dossier-spent").get_attribute("data-units") == str(api["spent_units"]))
            ra = present(p, "dossier-researched-at")
            r.check(f"Q-36 {w} {d} researched-at presence", ra == (api["researched_at"] is not None))
            order = [p.locator('[data-testid^="field-"][data-status]').nth(i).get_attribute("data-testid")
                     for i in range(p.locator('[data-testid^="field-"][data-status]').count())]
            r.check(f"Q-36 {w} {d} six fields in §4 order", order == [f"field-{f}" for f in FIELDS], order)
            for f in FIELDS:
                fd = api["fields"][f]
                el = tid(p, f"field-{f}")
                ok = el.get_attribute("data-status") == fd["status"]
                val = tid(p, f"field-value-{f}")
                if fd["value"] is None:
                    ok &= val.count() == 0
                else:
                    ok &= val.count() == 1 and val.get_attribute("data-value") == str(fd["value"]) and val.inner_text().strip() != ""
                ok &= present(p, f"field-contested-{f}") == (fd["status"] == "contested")
                ok &= present(p, f"field-citations-{f}")
                cits = p.locator(f'[data-testid^="citation-{f}-"]')
                ok &= cits.count() == len(fd["citations"])
                for n, cit in enumerate(fd["citations"], 1):
                    ce = tid(p, f"citation-{f}-{n}")
                    txt = " ".join(ce.inner_text().split())
                    hrefs = [ce.locator("a").nth(i).get_attribute("href") for i in range(ce.locator("a").count())]
                    if ce.evaluate("e => e.tagName") == "A":
                        hrefs.append(ce.get_attribute("href"))
                    ok &= " ".join(cit["excerpt"].split()) in txt and cit["url"] in hrefs \
                        and ce.get_attribute("data-provider") == cit["provider"]
                r.check(f"Q-36 {w} {d} field {f} testids match API", ok,
                        {"status": fd["status"], "value": fd["value"], "ncit": len(fd["citations"])})
            for t_ in ("dossier-evidence-link", "dossier-refresh", "dossier-reload"):
                r.check(f"Q-36 {w} {d} {t_}", visible(p, t_))
            href = tid(p, "dossier-evidence-link").get_attribute("href") or ""
            r.check(f"Q-36 {w} {d} evidence link", href.endswith(f"/dossiers/{d}/evidence"), href)
            for t_ in ("refresh-error", "refresh-uncertain", "dossier-not-found"):
                r.check(f"Q-36 {w} {d} no {t_}", not visible(p, t_))
            if d == corpus[0] or any(api["fields"][f]["status"] == "contested" for f in FIELDS) and d == corpus[3]:
                ui.shot(p, f"dossier-{d}")
            # evidence
            p.goto(f"{SVC}/dossiers/{d}/evidence")
            wait_tid(p, "evidence-funding_total")
            p.wait_for_timeout(300)
            r.check(f"Q-38 {w} {d} evidence no h-scroll", no_hscroll(p))
            for f in FIELDS:
                cands = api["fields"][f]["candidates"]
                ok = present(p, f"evidence-{f}")
                ok &= present(p, f"evidence-empty-{f}") == (not cands)
                ok &= p.locator(f'[data-testid^="candidate-{f}-"]').count() == len(cands)
                for n, cd in enumerate(cands, 1):
                    ce = tid(p, f"candidate-{f}-{n}")
                    txt = " ".join(ce.inner_text().split())
                    ok &= (ce.get_attribute("data-value") == str(cd["value"])
                           and ce.get_attribute("data-provider") == cd["provider"]
                           and ce.get_attribute("data-kind") == (cd["kind"] or "")
                           and ce.get_attribute("data-url") == cd["url"]
                           and ce.get_attribute("data-published-at") == (cd["published_at"] or "")
                           and ce.get_attribute("data-selected") == ("true" if cd["selected"] else "false")
                           and " ".join(cd["excerpt"].split()) in txt)
                r.check(f"Q-38 {w} {d} evidence {f} ({len(cands)})", ok)
            if d == corpus[3]:
                ui.shot(p, f"evidence-{d}")
        # contested
        p.goto(f"{SVC}/contested")
        p.wait_for_load_state("networkidle")
        p.wait_for_timeout(1500)
        want = []
        for d in corpus:
            api = svc.req("GET", f"/dossiers/{d}", token=t).json()
            for f in FIELDS:
                if api["fields"][f]["status"] == "contested":
                    want.append((d, f, api["fields"][f]))
        items = p.locator('[data-testid^="contested-item-"]')
        got = [items.nth(i).get_attribute("data-testid") for i in range(items.count())]
        r.check(f"Q-39 {w} contested items in domain/field order",
                got == [f"contested-item-{d}-{f}" for d, f, _ in want], {"got": got[:5], "n": len(got), "want": len(want)})
        for d, f, fd in want:
            it = tid(p, f"contested-item-{d}-{f}")
            if not it.count():
                continue
            txt = it.inner_text()
            vals = {str(c_["value"]) for c_ in fd["candidates"]}
            href = it.get_attribute("href") or (it.locator("a").first.get_attribute("href") if it.locator("a").count() else "")
            r.check(f"Q-39 {w} {d} {f} item", it.get_attribute("data-value") == str(fd["value"]) and d in txt
                    and (f in txt or f.replace("_", " ") in txt.lower()) and (href or "").endswith(f"/dossiers/{d}/evidence"),
                    {"txt": txt[:150], "href": href})
            r.check(f"Q-39 {w} {d} {f} item shows every candidate value (formatted?)", all(
                v in txt or v in txt.replace(",", "") for v in vals), {"vals": vals, "txt": txt[:200]})
        r.check(f"Q-39 {w} contested no h-scroll", no_hscroll(p))
        ui.shot(p, "contested")
        c.close()
    # empty contested + not found + domain normalisation
    svc.reset()
    c = ui.ctx(375)
    p = c.new_page()
    ui.login(p)
    p.goto(f"{SVC}/contested")
    p.wait_for_load_state("networkidle")
    p.wait_for_timeout(1000)
    r.check("Q-39 empty-contested", visible(p, "empty-contested"))
    ui.shot(p, "contested-empty")
    p.goto(f"{SVC}/dossiers/WWW.Nosuch-Company.TEST.")
    p.wait_for_timeout(1500)
    r.check("Q-32 not-found dossier", visible(p, "dossier-not-found"))
    r.check("Q-32 domain shown normalised", (not present(p, "dossier-domain")) or
            tid(p, "dossier-domain").inner_text().strip() == "nosuch-company.test")
    ui.shot(p, "dossier-not-found")
    p.goto(f"{SVC}/dossiers/not_a..domain")
    p.wait_for_timeout(1500)
    r.check("Q-32 invalid domain -> not-found state", visible(p, "dossier-not-found"))
    c.close()


# ---------------------------------------------------------------- Q-37 polling, Q-40 navigation waits

def q37(ui: UI, r: Res):
    svc, mock, t = fresh()
    mock.fault("nimble", ["search", "extract", "research"], "delay", 3)
    c = ui.ctx(1280)
    p = c.new_page()
    ui.login(p)
    reads = []
    p.on("request", lambda q: reads.append(time.monotonic()) if q.method == "GET" and
         re.search(r"/dossiers/[^/]+$", q.url) and q.resource_type in ("fetch", "xhr") else None)
    p.goto(f"{SVC}/")
    wait_tid(p, "research-domain")
    tid(p, "research-domain").fill("ferncliff-foods.test")
    # Q-40: hold the POST response 3 s; navigation must wait for it
    def hold(route: Route):
        resp = route.fetch()
        time.sleep(3)
        route.fulfill(response=resp)
    p.route(re.compile(r".*/dossiers$"), lambda route: hold(route) if route.request.method == "POST" else route.continue_())
    tid(p, "research-submit").click()
    p.wait_for_timeout(1500)
    r.check("Q-40 navigation waits for the write", "/dossiers/" not in p.url, p.url)
    ui.shot(p, "list-loading")
    p.wait_for_url(re.compile(r".*/dossiers/ferncliff-foods\.test$"), timeout=15000)
    p.unroute(re.compile(r".*/dossiers$"))
    wait_tid(p, "dossier-state")
    r.check("Q-37 shows building", tid(p, "dossier-state").inner_text().strip() == "building")
    ui.shot(p, "dossier-building")
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and tid(p, "dossier-state").inner_text().strip() == "building":
        p.wait_for_timeout(250)
    state = tid(p, "dossier-state").inner_text().strip()
    api = svc.req("GET", "/dossiers/ferncliff-foods.test", token=t).json()
    r.check("Q-37 reaches ready without manual reload", state == api["state"] == "ready", state)
    gaps = [b - a for a, b in zip(reads, reads[1:])]
    r.check("Q-37 reads at least every 2 s while building", reads and max(gaps or [0]) <= 2.2,
            {"n": len(reads), "max_gap": round(max(gaps or [0]), 2)})
    p.wait_for_timeout(300)
    r.check("Q-37 new fields shown", all(tid(p, f"field-{f}").get_attribute("data-status") == api["fields"][f]["status"]
                                        for f in FIELDS))
    n = len(reads)
    p.wait_for_timeout(5000)
    r.check("Q-37 no background polling after ready", len(reads) - n <= 0, len(reads) - n)
    mock.fault("nimble", ["search", "extract", "research"], "none")
    c.close()


# ---------------------------------------------------------------- Q-41 latest read wins

def q41(ui: UI, r: Res):
    svc, mock, t = fresh()
    d = "halvorsen-robotics.test"
    svc.create(t, d)
    real, _ = svc.wait(t, d)
    c = ui.ctx(1280)
    p = c.new_page()
    ui.login(p)
    p.goto(f"{SVC}/dossiers/{d}")
    wait_tid(p, "dossier-spent")
    calls = {"n": 0}

    def handler(route: Route):
        if route.request.resource_type not in ("fetch", "xhr") or route.request.method != "GET":
            return route.continue_()
        calls["n"] += 1
        resp = route.fetch()
        body = resp.json()
        if calls["n"] == 1:  # the earlier read: delayed and stale
            body["spent_units"] = 111111
            body["fields"]["ceo"] = {"value": "Stale Person", "status": "known", "citations": [], "candidates": []}
            time.sleep(3)
        route.fulfill(response=resp, body=json.dumps(body))
    p.route(re.compile(rf".*/dossiers/{re.escape(d)}$"), handler)
    tid(p, "dossier-reload").click()
    p.wait_for_timeout(200)
    tid(p, "dossier-reload").click()
    p.wait_for_timeout(5000)
    units = tid(p, "dossier-spent").get_attribute("data-units")
    r.check("Q-41 latest read wins (stale delayed response not applied)",
            units == str(real["spent_units"]) and "Stale Person" not in p.content(), {"units": units, "reads": calls["n"]})
    p.unroute(re.compile(rf".*/dossiers/{re.escape(d)}$"))
    n = builds(mock)
    tid(p, "dossier-reload").click()
    p.wait_for_timeout(1000)
    r.check("Q-41 reload starts no build", builds(mock) == n)
    c.close()


# ---------------------------------------------------------------- Q-42 refresh during another build, Q-43 lost responses

def q42(ui: UI, r: Res):
    svc, mock, t = fresh()
    d = "larkspur-health.test"
    svc.create(t, d)
    svc.wait(t, d)
    c = ui.ctx(1280)
    p = c.new_page()
    ui.login(p)
    p.goto(f"{SVC}/dossiers/{d}")
    wait_tid(p, "dossier-refresh")
    mock.fault("nimble", ["search", "extract", "research"], "delay", 3)
    svc.req("POST", f"/dossiers/{d}/refresh", token=t, key=uuid.uuid4().hex)  # another client
    n = builds(mock)
    tid(p, "dossier-refresh").click()
    p.wait_for_timeout(800)
    r.check("Q-42 screen follows the running build", tid(p, "dossier-state").inner_text().strip() == "building")
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and tid(p, "dossier-state").inner_text().strip() == "building":
        p.wait_for_timeout(250)
    r.check("Q-42 ends ready, no second build", tid(p, "dossier-state").inner_text().strip() == "ready"
            and builds(mock) <= n + 1, (builds(mock), n))
    mock.fault("nimble", ["search", "extract", "research"], "none")
    c.close()


def _lose(page, pattern, keys, mode):
    """Route POSTs matching pattern: the request reaches the server (commits), then the
    response is lost (abort). Later attempts pass. Records Idempotency-Key and body."""
    state = {"n": 0}

    def handler(route: Route):
        if route.request.method != "POST":
            return route.continue_()
        state["n"] += 1
        keys.append((route.request.headers.get("idempotency-key"), route.request.post_data))
        if state["n"] == 1:
            if mode == "after-commit":
                route.fetch()
            route.abort("failed")
        else:
            route.continue_()
    page.route(pattern, handler)


def q43(ui: UI, r: Res, across_import=False):
    svc, mock, t = fresh()
    label = "Q-52 (across import)" if across_import else "Q-43"
    c = ui.ctx(375)
    p = c.new_page()
    ui.login(p)
    p.goto(f"{SVC}/")
    wait_tid(p, "research-domain")
    keys = []
    _lose(p, re.compile(r".*/dossiers$"), keys, "after-commit")
    tid(p, "research-domain").fill("mosaic-freight.test")
    tid(p, "research-submit").click()
    p.wait_for_timeout(1500)
    txt = tid(p, "research-uncertain").inner_text().strip() if present(p, "research-uncertain") else ""
    r.check(f"{label} lost research response -> research-uncertain with text", visible(p, "research-uncertain") and txt
            and not visible(p, "research-error"), txt)
    ui.shot(p, "list-uncertain")
    svc.wait(t, "mosaic-freight.test")
    if across_import:
        doc = svc.req("GET", "/_test/export").json()
        svc.reset()
        rr = svc.req("POST", "/_test/import", json_body=doc)
        r.check(f"{label} export/import 204", rr.status_code == 204, rr.status_code)
    n = builds(mock)
    tid(p, "research-submit").click()
    p.wait_for_url(re.compile(r".*/dossiers/mosaic-freight\.test$"), timeout=15000)
    wait_tid(p, "dossier-state")
    r.check(f"{label} retry reused key and body", len(keys) == 2 and keys[0] == keys[1], keys)
    r.check(f"{label} retry started no build", builds(mock) == n, (builds(mock), n))
    r.check(f"{label} uncertainty and error gone", not visible(p, "research-uncertain") and not visible(p, "research-error"))
    if across_import:
        r.check(f"{label} still signed in after import", visible(p, "current-user"))
        c.close()
        return
    # refresh: lost before commit and after commit
    for mode in ("before-commit", "after-commit"):
        keys = []
        _lose(p, re.compile(r".*/refresh$"), keys, mode)
        n = builds(mock)
        tid(p, "dossier-refresh").click()
        p.wait_for_timeout(1500)
        r.check(f"Q-43 refresh lost {mode} -> refresh-uncertain", visible(p, "refresh-uncertain")
                and tid(p, "refresh-uncertain").inner_text().strip() != "" and not visible(p, "refresh-error"))
        ui.shot(p, f"dossier-uncertain-{mode}")
        svc.wait(t, "mosaic-freight.test")
        tid(p, "dossier-refresh").click()
        p.wait_for_timeout(1500)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and tid(p, "dossier-state").inner_text().strip() == "building":
            p.wait_for_timeout(250)
        r.check(f"Q-43 refresh retry ({mode}) same key, one build at most",
                len(keys) == 2 and keys[0][0] == keys[1][0] and builds(mock) - n <= 1, (keys, builds(mock) - n))
        r.check(f"Q-43 refresh retry ({mode}) clears uncertainty", not visible(p, "refresh-uncertain") and not visible(p, "refresh-error"))
        p.unroute(re.compile(r".*/refresh$"))
    # refused refresh (dossier removed by reset) -> refresh-error, not uncertain
    svc.reset()
    tid(p, "dossier-refresh").click()
    p.wait_for_timeout(1500)
    r.check("Q-43 refused refresh -> refresh-error or sign-in (401 after reset)",
            visible(p, "refresh-error") or "/login" in p.url, p.url)
    c.close()


def q52(ui: UI, r: Res):
    q43(ui, r, across_import=True)


# ---------------------------------------------------------------- Q-44/45 layout, labels, focus, contrast

CONTRAST_JS = """() => {
  const lum = c => { const m = c.match(/[\\d.]+/g).map(Number); const [r,g,b] = m.slice(0,3).map(v => { v/=255; return v<=0.03928? v/12.92 : Math.pow((v+0.055)/1.055, 2.4); }); return [0.2126*r+0.7152*g+0.0722*b, m.length > 3 ? m[3] : 1]; };
  const bg = el => { while (el) { const c = getComputedStyle(el).backgroundColor; const a = c.match(/[\\d.]+/g).map(Number); if (a.length < 4 || a[3] > 0.5) return c; el = el.parentElement; } return 'rgb(255,255,255)'; };
  const out = [];
  for (const el of document.querySelectorAll('body *')) {
    if (!el.offsetParent && getComputedStyle(el).position !== 'fixed') continue;
    const own = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    if (!own) continue;
    const st = getComputedStyle(el);
    const [lf, af] = lum(st.color); const [lb] = lum(bg(el));
    const ratio = (Math.max(lf, lb) + 0.05) / (Math.min(lf, lb) + 0.05);
    const size = parseFloat(st.fontSize); const bold = parseInt(st.fontWeight) >= 700;
    const need = (size >= 24 || (bold && size >= 18.66)) ? 3 : 4.5;
    if (ratio < need) out.push({t: el.textContent.trim().slice(0, 40), ratio: Math.round(ratio*100)/100, need, color: st.color, bg: bg(el)});
  }
  return out;
}"""

LABEL_JS = """() => [...document.querySelectorAll('input:not([type=hidden]), select, textarea')].map(i => ({
  id: i.getAttribute('data-testid') || i.name || i.id,
  label: [...(i.labels || [])].map(l => l.innerText.trim()).filter(Boolean).join(' | '),
  visible: [...(i.labels || [])].some(l => l.offsetParent !== null && l.innerText.trim())
}))"""

FOCUS_JS = """() => { const e = document.activeElement; if (!e || e === document.body) return null;
  const s = getComputedStyle(e); return {tag: e.tagName, tid: e.getAttribute('data-testid'),
  outline: s.outlineStyle + ' ' + s.outlineWidth + ' ' + s.outlineColor, shadow: s.boxShadow}; }"""


def q44(ui: UI, r: Res):
    svc, mock, t = fresh()
    corpus = sorted(load_corpus(SAMPLE))
    svc.create(t, corpus[0])
    svc.wait(t, corpus[0])
    for w in WIDTHS:
        c = ui.ctx(w)
        p = c.new_page()
        for route in ("/signup", "/login"):
            p.goto(f"{SVC}{route}")
            p.wait_for_load_state("networkidle")
            r.check(f"Q-44 {w} {route} no h-scroll", no_hscroll(p))
            labels = p.evaluate(LABEL_JS)
            r.check(f"Q-45 {w} {route} inputs have visible labels", all(x["visible"] for x in labels), labels)
            bad = p.evaluate(CONTRAST_JS)
            r.check(f"Q-45 {w} {route} contrast AA", not bad, bad[:5])
        ui.login(p)
        for route in ("/", f"/dossiers/{corpus[0]}", f"/dossiers/{corpus[0]}/evidence", "/contested"):
            p.goto(f"{SVC}{route}")
            p.wait_for_load_state("networkidle")
            p.wait_for_timeout(800)
            r.check(f"Q-44 {w} {route} no h-scroll", no_hscroll(p))
            labels = p.evaluate(LABEL_JS)
            r.check(f"Q-45 {w} {route} inputs have visible labels", all(x["visible"] for x in labels), labels)
            bad = p.evaluate(CONTRAST_JS)
            r.check(f"Q-45 {w} {route} contrast AA", not bad, bad[:5])
            # keyboard focus: Tab through the first 8 stops, each must show a visible indicator
            p.locator("body").click(position={"x": 1, "y": 1})
            stops = []
            for _ in range(8):
                p.keyboard.press("Tab")
                f = p.evaluate(FOCUS_JS)
                if f:
                    stops.append(f)
            nofocus = [s for s in stops if s["outline"].startswith("none") and s["shadow"] == "none"]
            r.check(f"Q-45 {w} {route} focus indicator on every Tab stop", stops and not nofocus,
                    {"stops": len(stops), "without": nofocus[:3]})
        c.close()


PROBES = {"Q-33": q33, "Q-34": q34, "Q-36": q36, "Q-37": q37, "Q-41": q41, "Q-42": q42,
          "Q-43": q43, "Q-52": q52, "Q-44": q44}


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    names = sys.argv[2:] or list(PROBES)
    r = Res()
    with sync_playwright() as pw:
        ui = UI(pw, out)
        for n in names:
            print(f"== {n}")
            try:
                PROBES[n](ui, r)
            except Exception as e:  # noqa: BLE001
                r.check(f"{n} crashed", False, repr(e)[:800])
        ui.b.close()
    dump(os.path.join(out, "ui.json"), r.rows)
    fails = [x for x in r.rows if not x["ok"]]
    print(f"{len(r.rows) - len(fails)} pass, {len(fails)} fail")


if __name__ == "__main__":
    main()
