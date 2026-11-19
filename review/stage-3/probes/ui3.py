"""Reviewer's stage-3 browser probes (ledger T-100..T-104), Playwright in review/.venv.

Builds the probe corpus through epochs 0..6 (probes3.run_pc), then reads the dossier screens of
the three probe companies and /contested at 375 px and 1280 px. Screenshots go to
<out-dir>/shots/ for the reviewer's own read (V rows).
Usage: review/stage-2/py ui3.py <out-dir>
"""
from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "stage-2", "probes"))
from playwright.sync_api import sync_playwright  # noqa: E402

import probes3 as P  # noqa: E402
import ui as UI2  # noqa: E402  (stage-2 helpers: login, contrast, labels, focus)
from client import SVC, Mock, Svc, dump  # noqa: E402

WIDTHS = (375, 1280)
LABELS = {"cfo": "Chief Financial Officer", "coo": "Chief Operating Officer", "cto": "Chief Technology Officer"}
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December", "Jan", "Feb", "Mar", "Apr", "Jun", "Jul", "Aug", "Sep",
          "Oct", "Nov", "Dec")


def run(out):
    r = P.Res()
    svc, mock = Svc(), Mock()
    token, snaps = P.run_pc(svc, mock)
    with sync_playwright() as pw:
        ui = UI2.UI(pw, out)
        for w in WIDTHS:
            c = ui.ctx(w)
            p = c.new_page()
            ui.login(p)
            for d in P.DOMS:
                p.goto(f"{SVC}/dossiers/{d}")
                p.wait_for_load_state("networkidle")
                p.wait_for_timeout(800)
                ui.shot(p, f"dossier-{d}")
                text = p.inner_text("body")
                cur = snaps[d][-1]["fields"]
                ex = cur["executives"]
                if ex["value"]:
                    miss = [f"{LABELS[m['title']]} / {m['name']}" for m in ex["value"]
                            if LABELS[m["title"]] not in text or m["name"] not in text]
                    r.check(f"U-01 {w} {d} executives listed with spelled-out titles and names", not miss, miss)
                    cits = [c_["excerpt"] for c_ in ex["citations"]]
                    r.check(f"U-01 {w} {d} executives citations shown", all(x in text or x[:60] in text for x in cits),
                            [x for x in cits if x not in text][:3])
                    r.check(f"U-01 {w} {d} executives status visible ({ex['status']})", ex["status"] in text.lower(), ex["status"])
                bad_ids = p.evaluate("() => [...document.querySelectorAll('[data-testid]')].map(e => e.dataset.testid)"
                                     ".filter(t => /executives|cfo|coo|cto/i.test(t))")
                r.check(f"U-04 {w} {d} no stage-2 testid names executives", not bad_ids, bad_ids)
                raw = re.findall(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", text)
                r.check(f"U-02 {w} {d} no raw RFC 3339 timestamps in visible text", not raw, raw[:3])
                tfs = [f for f in P.FIELDS7 if cur[f].get("true_from")]
                r.check(f"U-02 {w} {d} 'true from' and 'learned' dates shown in people-first form",
                        re.search(r"true from", text, re.I) and re.search(r"learned", text, re.I)
                        and any(m in text for m in MONTHS), (tfs, text[:300]))
                st, h = P.get(svc, token, f"/dossiers/{d}/history")
                types = {e["type"] for f in P.FIELDS7 for e in h["fields"][f]}
                want = [t.capitalize() for t in sorted(types)]
                r.check(f"U-03 {w} {d} history section shows entry types {want}", all(t in text for t in want), want)
                r.check(f"U-05 {w} {d} no horizontal scroll", UI2.no_hscroll(p))
                bad = p.evaluate(UI2.CONTRAST_JS)
                r.check(f"U-05 {w} {d} contrast AA", not bad, bad[:5])
                p.locator("body").click(position={"x": 1, "y": 1})
                stops = []
                for _ in range(10):
                    p.keyboard.press("Tab")
                    f = p.evaluate(UI2.FOCUS_JS)
                    if f:
                        stops.append(f)
                nof = [s for s in stops if s["outline"].startswith("none") and s["shadow"] == "none"]
                r.check(f"U-05 {w} {d} focus indicator on every Tab stop", stops and not nof, nof[:3])
            p.goto(f"{SVC}/contested")
            p.wait_for_load_state("networkidle")
            p.wait_for_timeout(800)
            ui.shot(p, "contested")
            ids = p.evaluate("() => [...document.querySelectorAll('[data-testid^=\"contested-item-\"]')].map(e => e.dataset.testid)")
            r.check(f"U-04 {w} /contested ignores executives (no boardroom-ink item, none for executives)",
                    not any("boardroom-ink" in i or "executives" in i for i in ids), ids)
            r.check(f"U-04 {w} /contested still lists almanac-press headcount_range",
                    "contested-item-almanac-press.test-headcount_range" in ids, ids)
            r.check(f"U-05 {w} /contested no horizontal scroll", UI2.no_hscroll(p))
            c.close()
        ui.b.close()
    dump(os.path.join(out, "ui3.json"), r.rows)
    fails = [x for x in r.rows if not x["ok"]]
    print(f"{len(r.rows) - len(fails)} pass, {len(fails)} fail")


if __name__ == "__main__":
    run(sys.argv[1])
