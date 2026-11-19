"""Generate the reviewer's stage-2 probe corpus (fictional companies written by the reviewer, no
sample-corpus text) into review/stage-2/probes/corpus-probe/.

quorvane-tiles.test   header edge cases (missing/unlisted Kind, host fallback incl. www. and a
                      subdomain, invalid Published forms, offsets, fractions) and every
                      selection-rule tie (authority, recency, missing time, same instant in two
                      offsets, URL by code point, same-URL value order)
brennick-audio.test   browser-only text (static text states another value), research-cited
                      non-searchable pages (one whose claim excerpt does not support its claim
                      but whose page supports a value), a claim that never supports, and more
                      than 10 searchable company pages
calloway-mills.test   epoch transitions known -> contested -> known, and a contested legal name
"""
import json
import os

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "corpus-probe")


def page(url, kind, text, epochs=(0, 1, 2), published=None, searchable=True, title=None,
         static=None, registrant=None):
    p = {"url": url, "kind": kind, "epochs": list(epochs), "searchable": searchable,
         "published_at": published, "true_from": None, "title": title or url.split("/")[-1].title(),
         "text": text, "facts": {},
         "lineage": {"canonical": None, "first_published_by": None,
                     "registrant": registrant or url.split("/")[2]}}
    if static is not None:
        p["static_text"] = static
    return p


Q = "quorvane-tiles.test"
quorvane = {"domain": Q, "names": ["Quorvane Tiles"], "pages": [
    # no Kind line, company host -> own; no Published -> none
    page(f"https://{Q}/about", None, "Quorvane Tiles makes ceramic floor tiles.\n"
         "Quorvane Tiles has been led by chief executive Ilse Marrow since 2019.",
         title="About Quorvane Tiles"),
    # no Kind, www. host -> own; Published with a space instead of T -> none
    page(f"https://www.{Q}/leadership", None,
         "Quorvane Tiles chief executive Ilse Marrow opened a second kiln.",
         published="2026-01-05 10:00:00Z", title="Quorvane Tiles leadership"),
    # no Kind, subdomain -> aggregator; newest of all, must lose to own
    page(f"https://blog.{Q}/ceo-note", None,
         "Quorvane Tiles chief executive Bram Oduya wrote this note.",
         published="2026-02-27T08:00:00Z", title="A note from the Quorvane Tiles CEO"),
    # unlisted Kind case variant on a third-party host -> aggregator
    page("https://tileweekly-q.test/quorvane-profile", "News",
         "Quorvane Tiles is headquartered in Gdynia, according to the profile.",
         published="2026-02-20T00:00:00Z", title="Quorvane Tiles profile"),
    # unlisted Kind on the company host -> own; same instant in two offsets, URL decides
    page(f"https://{Q}/offices-b", "blog", "Quorvane Tiles is headquartered in Tarnow.",
         published="2026-01-01T01:00:00+01:00", title="Quorvane Tiles offices B"),
    page(f"https://{Q}/offices-a", "own", "Quorvane Tiles is headquartered in Lubin.",
         published="2026-01-01T00:00:00Z", title="Quorvane Tiles offices A"),
    # URL code point order: 'Z' (0x5A) < 'a' (0x61); both own without time
    page(f"https://{Q}/Zeta-history", "own", "Quorvane Tiles was founded in 2004 in a garage.",
         title="Quorvane Tiles history Z"),
    page(f"https://{Q}/alpha-history", "own", "Quorvane Tiles was founded in 2001 by potters.",
         title="Quorvane Tiles history A"),
    # authority: older own beats newer aggregator and a news page; offset and fraction output
    page(f"https://{Q}/investors", "own", "Quorvane Tiles has raised $7 million from its founders.",
         published="2024-03-01T15:30:00+05:30", title="Quorvane Tiles investors"),
    page("https://bizdir-q.test/quorvane-tiles", "aggregator",
         "Quorvane Tiles has raised $9 million in total.",
         published="2026-02-25T10:00:00.250Z", title="Quorvane Tiles company data"),
    page("https://wire-q.test/quorvane-round", "news",
         "Quorvane Tiles raised $8 million last spring.", title="Quorvane Tiles round"),
    # recency within authority; invalid Published values rank as no time
    page("https://wire-q.test/quorvane-staff-2025", "news",
         "Quorvane Tiles employs 120 people at two plants.",
         published="2025-06-01T09:00:00-04:00", title="Quorvane Tiles hiring"),
    page("https://wire-q.test/quorvane-staff-undated", "news",
         "Quorvane Tiles employs 40 people in its studio.",
         published="2026-02-30T00:00:00Z", title="Quorvane Tiles studio"),
    page("https://wire-q.test/quorvane-staff-leap", "news",
         "Quorvane Tiles employs 30 people in Gdansk.",
         published="2016-12-31T23:59:60Z", title="Quorvane Tiles leap"),
    page("https://wire-q.test/quorvane-staff-noseconds", "news",
         "Quorvane Tiles employs 25 people on weekends.",
         published="2026-01-10T10:00Z", title="Quorvane Tiles weekends"),
    page("https://wire-q.test/quorvane-staff-nooffset", "news",
         "Quorvane Tiles employs 3000 people across Europe.",
         published="2026-01-10T10:00:00", title="Quorvane Tiles europe"),
    # same URL, two values: value order (code point) among same URL and provider
    page("https://registry-q.test/entity/q-17", "filing",
         "The registered name of Quorvane Tiles is Quorvane Tiles Oy.\n"
         "The register also lists Quorvane Tiles AB as the legal entity.",
         published="2025-11-11T11:11:11Z", title="Register entity q-17"),
], "research": {"nimble": {"0": [], "1": [], "2": []}}}

B = "brennick-audio.test"
filler = [page(f"https://{B}/products/{n:02d}", "own",
               f"Brennick Audio sells speaker model {n} through dealers.\n"
               f"Each Brennick Audio speaker model {n} is tested by hand.",
               title=f"Brennick Audio speaker {n}") for n in range(1, 12)]
brennick = {"domain": B, "names": ["Brennick Audio"], "pages": filler + [
    # browser-only: the static extract says another CEO; only the browser text counts
    page(f"https://{B}/leadership", "own",
         "Brennick Audio leadership is listed below.\n"
         "Brennick Audio is led by chief executive Corin Vale.",
         static="Brennick Audio leadership is listed below.\n"
                "Brennick Audio chief executive Pell Arden signs every speaker.",
         title="Brennick Audio leadership"),
    page(f"https://{B}/contact", "own", "Brennick Audio is headquartered in York.",
         title="Brennick Audio contact"),
    # a page found only deep in the results
    page("https://speakerdb-b.test/brennick-audio", "aggregator",
         "Brennick Audio employs 64 people according to its listing.",
         published="2025-09-09T09:09:09Z", title="Brennick Audio listing"),
    # research-cited, not searchable: supports its claim (hq Leeds) -> contested hq_city
    page("https://archive-b.test/brennick-1999", "news", "Brennick Audio is headquartered in Leeds.",
         searchable=False, published="2025-01-01T00:00:00Z", title="Brennick Audio archive"),
    # research-cited, not searchable: the claim's excerpt does not support its claim, but another
    # sentence of the page supports founded_year 2011 -> a candidate from the page
    page("https://ledger-b.test/brennick-audio", "filing",
         "Brennick Audio filed its yearly accounts on time.\n"
         "Brennick Audio was founded in 2011 as a repair shop.",
         searchable=False, published="2025-05-05T05:05:05Z", title="Brennick Audio ledger"),
    # research-cited searchable page whose cited excerpt does not support the claim
    page("https://events-b.test/brennick-launch", "news",
         "Pell Arden spoke at the launch of the new range.",
         published="2025-07-07T07:07:07Z", title="Brennick Audio launch"),
], "research": {"nimble": {e: [
    {"field": "hq_city", "value": "Leeds", "url": "https://archive-b.test/brennick-1999",
     "excerpt": "Brennick Audio is headquartered in Leeds."},
    {"field": "founded_year", "value": 1999, "url": "https://ledger-b.test/brennick-audio",
     "excerpt": "Brennick Audio filed its yearly accounts on time."},
    {"field": "ceo", "value": "Pell Arden", "url": "https://events-b.test/brennick-launch",
     "excerpt": "Pell Arden spoke at the launch of the new range."},
] for e in ("0", "1", "2")}}}

C = "calloway-mills.test"
calloway = {"domain": C, "names": ["Calloway Mills"], "pages": [
    page(f"https://{C}/about", "own", "Calloway Mills chief executive Ada Fenn joined in 2015.",
         epochs=(0, 1), title="About Calloway Mills"),
    page(f"https://{C}/about", "own", "Calloway Mills chief executive Rob Tull joined in 2026.",
         epochs=(2,), published="2026-02-01T00:00:00Z", title="About Calloway Mills"),
    page("https://millnews-c.test/calloway-ceo", "news",
         "Calloway Mills chief executive Rob Tull toured the plant.",
         epochs=(1, 2), published="2026-01-15T00:00:00Z", title="Calloway Mills CEO"),
    page(f"https://{C}/legal", "own", "The registered name of Calloway Mills is Calloway Mills Ltd.",
         title="Calloway Mills legal"),
    page(f"https://{C}/imprint", "own", "Calloway Mills is registered as Calloway Mills Limited.",
         published="2026-01-20T00:00:00Z", title="Calloway Mills imprint"),
], "research": {"nimble": {"0": [], "1": [], "2": []}}}


def main():
    os.makedirs(OUT, exist_ok=True)
    for d in (quorvane, brennick, calloway):
        with open(os.path.join(OUT, d["domain"] + ".json"), "w") as fh:
            json.dump(d, fh, indent=1, ensure_ascii=False)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
