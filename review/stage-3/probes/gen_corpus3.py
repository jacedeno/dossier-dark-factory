"""Generate the reviewer's stage-3 probe corpus (fictional companies written by the reviewer, no
sample-corpus text) into review/stage-3/probes/corpus-probe3/. Epochs 0..6; probes move the mock
through them in order with one refresh per epoch and the clock moved before each build.

chronos-kilns.test   six-field history typing and the D-66 version rule on one URL per field:
                     ceo  e0 Ada Pell (2020-01-01) initial, e1 Bo Wren (2024-01-01) change,
                          e2 Cy Lund (2022-06-01) correction, e3 Cy Lund (2021-01-01) no entry,
                          e4 Di Moss (null) change, e5 page without a ceo sentence (2025-01-01)
                          change to null, e6 Ed Hale (2025-01-01) change from null
                     hq_city  e0 Lublin, e1.. Opole, both 2020-01-01: correction on an equal date
                     founded_year  page with Published only (UTC date fallback across midnight),
                          served e0..e2, gone from e3: change to null, its version keeps holding
                     headcount_range  invalid Effective -> Published fallback; a second page with
                          the same bucket from e1 (same value, other citations: no entry)
                     funding_total  "Effective:" only in the prose: true_from null
                     legal_name  same value with an earlier date, then a new value dated between
                          the two: change (D-76, the current selected candidate's true_from)
almanac-press.test   Effective edge cases (one headcount page each) and executives sentence edges
boardroom-ink.test   executives typed per title across epochs; contested cto via an aggregator;
                     legal_name first appears in e3 (change); ceo page served e0, e1, gone e2-e3,
                     back e4 (candidate learned_at keeps e0, field learned_at e4)
"""
import json
import os

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "corpus-probe3")
ALL = tuple(range(7))


def page(url, kind, text, epochs=ALL, published=None, effective=None, title=None, searchable=True):
    return {"url": url, "kind": kind, "epochs": list(epochs), "searchable": searchable,
            "published_at": published, "true_from": effective,
            "title": title or url.split("/")[-1].replace("-", " ").title(), "text": text,
            "facts": {}, "lineage": {"canonical": None, "first_published_by": None,
                                     "registrant": url.split("/")[2]}}


C = "chronos-kilns.test"
CN = "Chronos Kilns"
L = f"https://{C}/leadership"
ceo_versions = [
    ((0,), "2020-01-01", f"{CN} chief executive Ada Pell lights the first kiln each morning."),
    ((1,), "2024-01-01", f"{CN} chief executive Bo Wren lights the first kiln each morning."),
    ((2,), "2022-06-01", f"{CN} chief executive Cy Lund lights the first kiln each morning."),
    ((3,), "2021-01-01", f"{CN} chief executive Cy Lund lights the first kiln each morning."),
    ((4,), None, f"{CN} chief executive Di Moss lights the first kiln each morning."),
    ((5,), "2025-01-01", f"{CN} is rewriting this leadership page."),
    ((6,), "2025-01-01", f"{CN} chief executive Ed Hale lights the first kiln each morning."),
]
chronos = {"domain": C, "names": [CN], "pages": [
    page(L, "own", t, epochs=e, effective=eff, title=f"{CN} leadership") for e, eff, t in ceo_versions
] + [
    page(f"https://{C}/offices", "own", f"{CN} is headquartered in Lublin near the river.",
         epochs=(0,), effective="2020-01-01", title=f"{CN} offices"),
    page(f"https://{C}/offices", "own", f"{CN} is headquartered in Opole near the river.",
         epochs=(1, 2, 3, 4, 5, 6), effective="2020-01-01", title=f"{CN} offices"),
    # Published only, -08:00 evening = next day in UTC
    page(f"https://{C}/story", "own", f"{CN} was founded in 1999 by two potters.",
         epochs=(0, 1, 2), published="2019-12-31T20:00:00-08:00", title=f"{CN} story"),
    # invalid Effective (no Feb 29 in 2021), Published +05:30 early morning = previous day UTC
    page(f"https://{C}/staff", "own", f"{CN} employs 40 people across two workshops.",
         published="2021-03-01T02:00:00+05:30", effective="2021-02-29", title=f"{CN} staff"),
    page(f"https://{C}/staff-update", "own", f"{CN} employs 45 people after the spring hiring.",
         epochs=(1, 2, 3, 4, 5, 6), effective="2021-06-01", title=f"{CN} staff update"),
    # D-76: e0 Ltd (2023-01-01) initial; e1 same value moved to 2021-01-01 (no entry);
    # e2.. Limited (2022-01-01): after 2021 -> change (a correction only against the stale 2023)
    page(f"https://{C}/legal", "own", f"The registered name of {CN} is {CN} Ltd.",
         epochs=(0,), effective="2023-01-01", title=f"{CN} legal"),
    page(f"https://{C}/legal", "own", f"The registered name of {CN} is {CN} Ltd.",
         epochs=(1,), effective="2021-01-01", title=f"{CN} legal"),
    page(f"https://{C}/legal", "own", f"The registered name of {CN} is {CN} Limited.",
         epochs=(2, 3, 4, 5, 6), effective="2022-01-01", title=f"{CN} legal"),
    page(f"https://{C}/investors", "own",
         f"Effective: 2019-05-05\n{CN} has raised $3 million from local investors.",
         title=f"{CN} investors"),
], "research": {"nimble": {str(e): [] for e in ALL}}}

A = "almanac-press.test"
AN = "Almanac Press"
edges = [  # (slug, Effective as served, Published, headcount number)
    ("valid", "2025-02-28", None, 12),
    ("leap", "2024-02-29", None, 60),
    ("not-leap", "2023-02-29", "2023-03-01T00:00:00+00:00", 300),
    ("short-month", "2026-2-5", None, 700),
    ("timestamp", "2026-02-15T00:00:00Z", "2026-02-15T23:30:00-01:00", 2000),
    ("padded", "  2025-07-04  ", None, 6000),
    ("fullwidth", "２０２５-01-01", "2025-01-01T03:00:00+05:00", 20000),
    ("twice", "2025-05-05\nEffective: 2026-06-06", None, 7),
]
almanac = {"domain": A, "names": [AN], "pages": [
    page(f"https://{A}/staff-{slug}", "own", f"{AN} employs {n} people in this report.",
         effective=eff, published=pub, title=f"{AN} staff {slug}") for slug, eff, pub, n in edges
] + [
    page(f"https://{A}/people", "own",
         f"{AN} cfo Mira Toll signs the accounts.\n"
         f"Rafe Dunn is the CTO and COO of {AN}.\n"
         f"{AN} CFOs Ola Brandt and Kit Ames attended.\n"
         f"{AN} former chief technology officer Lea Strand retired.\n"
         f"{AN} CFO Ivo Marsh and CTO Una Pike met.\n"
         f"Ivo Marsh is the CFO of Brightline Paper.\n"
         f"{AN} chief financial officer Mira Toll joined the board.",
         effective="2025-01-01", title=f"{AN} people"),
    page("https://execwatch-a.test/almanac-press", "aggregator", f"{AN} CFO: Noor Bale.",
         published="2026-01-01T00:00:00+00:00", title=f"{AN} executives"),
], "research": {"nimble": {str(e): [] for e in ALL}}}

B = "boardroom-ink.test"
BN = "Boardroom Ink"
boardroom = {"domain": B, "names": [BN], "pages": [
    page(f"https://{B}/team-cfo", "own", f"{BN} CFO Ana Vey keeps the ledgers.",
         epochs=(0,), effective="2023-01-01"),
    page(f"https://{B}/team-cfo", "own", f"{BN} CFO Ana Lorne keeps the ledgers.",
         epochs=(1, 2), effective="2022-06-01"),
    page(f"https://{B}/team-cfo", "own", f"{BN} CFO Ann Vale keeps the ledgers.",
         epochs=(3, 4, 5, 6)),
    page(f"https://{B}/team-cto", "own", f"{BN} chief technology officer Ben Ruel runs the press.",
         epochs=(0, 1), effective="2022-01-01"),
    page(f"https://{B}/team-cto", "own", f"{BN} chief technology officer Bea Frost runs the press.",
         epochs=(2, 3), effective="2021-01-01"),
    page(f"https://{B}/team-cto", "own", f"{BN} chief technology officer Bert Holm runs the press.",
         epochs=(4, 5, 6), effective="2020-06-01"),
    page(f"https://{B}/team-coo", "own", f"{BN} COO Cal Ost plans the print runs.",
         epochs=(2, 3, 4), effective="2020-01-01"),
    page("https://execlist-b.test/boardroom-ink", "aggregator", f"{BN} CTO: Bo Kade.",
         published="2026-01-01T00:00:00+00:00", title=f"{BN} listing"),
    # vanishes in e2/e3 and returns in e4: candidate learned_at stays the e0 time, the field's
    # learned_at is the e4 build that made it selected again
    page(f"https://{B}/press", "own", f"{BN} chief executive Gil Arno opened the new press hall.",
         epochs=(0, 1, 4, 5, 6), effective="2018-01-01"),
    page(f"https://{B}/legal", "own", f"The registered name of {BN} is {BN} Ltd.",
         epochs=(3, 4, 5, 6), effective="2019-01-01"),
], "research": {"nimble": {str(e): [] for e in ALL}}}


def main():
    os.makedirs(OUT, exist_ok=True)
    for d in (chronos, almanac, boardroom):
        with open(os.path.join(OUT, d["domain"] + ".json"), "w") as fh:
            json.dump(d, fh, indent=1, ensure_ascii=False)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
