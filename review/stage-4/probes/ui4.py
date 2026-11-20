"""Reviewer's stage-4 browser probes (ledger F-100, F-101, F-61), Playwright in review/.venv.

Builds the probe corpus through epochs 0..4 (probes4.run_pc), then reads the dossier screens of the
probe companies and /contested at 375 px and 1280 px. Screenshots go to <out-dir>/shots/ for the
reviewer's own read (V rows).
Usage: review/stage-2/py ui4.py <out-dir>
"""
from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "stage-2", "probes"))
import probes4 as P  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
import ui as UI2  # noqa: E402  (stage-2 helpers: login, contrast, focus, no_hscroll)
from client import SVC, Mock, Svc, dump  # noqa: E402

WIDTHS = (375, 1280)
SCREENS = ("cobalt-meadow.test", "lumen-orchard.test", "ember-quay.test", "velvet-anchor.test")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December", "Jan", "Feb", "Mar", "Apr", "Jun", "Jul", "Aug", "Sep",
          "Oct", "Nov", "Dec")


def run(out):
    r = P.Res()
    svc, mock = Svc(), Mock()
    token, snaps, calls = P.run_pc(svc, mock)
    with sync_playwright() as pw:
        ui = UI2.UI(pw, out)
        for w in WIDTHS:
            c = ui.ctx(w)
            p = c.new_page()
            ui.login(p)
            for d in SCREENS:
                p.goto(f"{SVC}/dossiers/{d}")
                p.wait_for_load_state("networkidle")
                p.wait_for_timeout(800)
                ui.shot(p, f"dossier-{d}")
                text = p.inner_text("body")
                cur = snaps[d][-1]["fields"]
                inv = cur["investors"]
                r.check(f"U-01 {w} {d} investors section labelled", re.search(r"investors", text, re.I), text[:200])
                if inv["value"]:
                    miss = [n for n in inv["value"] if n not in text]
                    r.check(f"U-01 {w} {d} investor names listed", not miss, miss)
                    cits = [x["excerpt"] for x in inv["citations"]]
                    r.check(f"U-01 {w} {d} investors citations shown", all(x in text or x[:60] in text for x in cits),
                            [x for x in cits if x not in text][:3])
                r.check(f"U-01 {w} {d} investors status visible ({inv['status']})", inv["status"] in text.lower(), inv["status"])
                origins = sorted({o for f in P.FIELDS8 for o in cur[f]["origins"]})
                miss = [o for o in origins if o not in text]
                r.check(f"U-01 {w} {d} every field's origins shown", not miss, miss)
                corr = [f for f in P.FIELDS8 if cur[f]["corroborated"]]
                if corr:
                    r.check(f"U-01 {w} {d} corroboration shown ('corroborated')", re.search(r"corroborated", text, re.I), corr)
                cands = sorted({c_["origin"] for f in P.FIELDS8 for c_ in cur[f]["candidates"]})
                hidden = [o for o in cands if o not in text]
                r.check(f"U-01 {w} {d} each candidate's origin shown (after expanding, if collapsed)", not hidden, hidden)
                raw = re.findall(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", text)
                r.check(f"U-02 {w} {d} no raw RFC 3339 timestamps in visible text", not raw, raw[:3])
                if any(cur[f]["corroborated_since"] for f in P.FIELDS8):
                    r.check(f"U-02 {w} {d} corroborated-since date people-first", any(m in text for m in MONTHS), text[:300])
                bad_ids = p.evaluate("() => [...document.querySelectorAll('[data-testid]')].map(e => e.dataset.testid)"
                                     ".filter(t => /investor/i.test(t))")
                r.check(f"U-03 {w} {d} no stage-2 testid names investors", not bad_ids, bad_ids)
                r.check(f"U-04 {w} {d} no horizontal scroll", UI2.no_hscroll(p))
                bad = p.evaluate(UI2.CONTRAST_JS)
                r.check(f"U-04 {w} {d} contrast AA", not bad, bad[:5])
                p.locator("body").click(position={"x": 1, "y": 1})
                stops = []
                for _ in range(12):
                    p.keyboard.press("Tab")
                    f = p.evaluate(UI2.FOCUS_JS)
                    if f:
                        stops.append(f)
                nof = [s for s in stops if s["outline"].startswith("none") and s["shadow"] == "none"]
                r.check(f"U-04 {w} {d} focus indicator on every Tab stop", stops and not nof, nof[:3])
            p.goto(f"{SVC}/contested")
            p.wait_for_load_state("networkidle")
            p.wait_for_timeout(800)
            ui.shot(p, "contested")
            ids = p.evaluate("() => [...document.querySelectorAll('[data-testid^=\"contested-item-\"]')].map(e => e.dataset.testid)")
            r.check(f"U-03 {w} /contested has no investors or executives item", not any(
                "investors" in i or "executives" in i for i in ids), ids)
            r.check(f"U-04 {w} /contested no horizontal scroll", UI2.no_hscroll(p))
            c.close()
        ui.b.close()
    dump(os.path.join(out, "ui4.json"), r.rows)
    fails = [x for x in r.rows if not x["ok"]]
    print(f"{len(r.rows) - len(fails)} pass, {len(fails)} fail")


if __name__ == "__main__":
    run(sys.argv[1])
