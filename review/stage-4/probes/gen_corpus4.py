"""Generate the reviewer's stage-4 probe corpus (fictional companies, text written by the reviewer,
no sample-corpus text) into review/stage-4/probes/corpus-probe4/. Epochs 0..4; probes move the mock
through them in order with one build per epoch and the clock moved before each build.

lumen-orchard.test  kinds and lineage parsing: own page (registrant = company), lookalike (stated
                    own, parked registrant -> aggregator, origin = company), fan site stating own
                    (aggregator, not a lookalike), host-fallback own page with a foreign registrant
                    (aggregator, not a lookalike), registrant needing normalisation, invalid
                    registrant (host used), header-like lines in the body (ignored); investors: a
                    member with null true_from (own page), a member whose two origins are the
                    lookalike (company domain) and the fan site, a lookalike-only name (not a member)
quarry-lantern.test canonical chains: 1, 2, 3 hops to a served original, 4 hops (host of the fourth
                    URL), unserved original at hop 1 and at hop 2; originals not searchable
velvet-anchor.test  a cycle a<->b (registrants differ from hosts), canonical equal to the own URL
                    after case/www/default-port/fragment, canonical differing only by a trailing
                    slash (unserved), First-Published-By beside a served canonical (no fetch),
                    invalid (relative) canonical; investors unknown with one candidate
cobalt-meadow.test  investors over epochs: filing member, two-origin member via "led by" with an
                    amount, syndicated copies with one First-Published-By origin (not a member until
                    an independent page appears: correction), member leaving (change) and returning
                    (change), negative sentences (negation, no company, "led by" without amount,
                    company-name separation), two names from one origin; corroborated_since per
                    member (resets when a member leaves)
ember-quay.test     ceo standing origins: own only (null), own + news (T1), news only (stays T1),
                    new value (null), old value back (T4, not T1); executives: cfo with two origins
                    (T0), cto joins with one origin (null), cto gets a second origin (T2)
"""
import json
import os

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "corpus-probe4")
ALL = tuple(range(5))


def page(url, kind, text, epochs=ALL, published=None, effective=None, title=None, searchable=True,
         registrant=None, canonical=None, fpb=None):
    host = url.split("/")[2]
    return {"url": url, "kind": kind, "epochs": list(epochs), "searchable": searchable,
            "published_at": published, "true_from": effective,
            "title": title or url.split("/")[-1].replace("-", " ").title(), "text": text,
            "facts": {}, "lineage": {"canonical": canonical, "first_published_by": fpb,
                                     "registrant": registrant if registrant is not None else host}}


def company(domain, name, pages):
    return {"domain": domain, "names": [name], "pages": pages,
            "research": {"nimble": {str(e): [] for e in ALL}}}


# ---------------------------------------------------------------- lumen-orchard.test
LO, LN = "lumen-orchard.test", "Lumen Orchard"
lumen = company(LO, LN, [
    page(f"https://{LO}/about", "own",
         f"{LN} chief executive Hana Vale grows heritage apples.\n"
         f"{LN} investors include Teal Harbor Holdings.", title=f"{LN} about"),
    page("https://lumen-orchard-official.test/about", "own",
         f"{LN} chief executive Hana Vale grows heritage apples.\n"
         f"{LN} investors include Umber Equity and Vane Street Fund.",
         registrant="parkedpages.test", title=f"{LN} official"),
    page("https://orchardfans.test/lumen", "own",
         f"{LN} is headquartered in Hereford.\n{LN} investors include Umber Equity.",
         effective="2021-04-01", title=f"{LN} fans"),
    page("https://www.dailycrate.test/2026/lumen", "news",
         f"{LN} is headquartered in Hereford, its growers say.",
         registrant=" WWW.DailyCrate.TEST. ", published="2026-01-10T08:00:00Z", title=f"{LN} daily"),
    page("https://newsgrove.test/lumen", "news", f"{LN} was founded in 2004 by two growers.",
         registrant="not a host!", effective="2004-06-01", title=f"{LN} grove"),
    page(f"https://{LO}/history", None, f"{LN} was founded in 2004 on a hillside.",
         registrant="orchard-cms.test", title=f"{LN} history"),
    page("https://registry-lo.test/e/1", "filing",
         f"The registered name of {LN} is {LN} Ltd.\n{LN} employs 30 people.",
         effective="2020-02-02", title=f"{LN} register"),
    page("https://pressvine.test/lumen", "news",
         f"First-Published-By: bodyfake.test\n{LN} employs 28 staff across the valley.",
         title=f"{LN} vine"),
])

# ---------------------------------------------------------------- quarry-lantern.test
QL, QN = "quarry-lantern.test", "Quarry Lantern"
NEUTRAL = "Archive copy of a wire story."


def orig(url, registrant=None, canonical=None):
    return page(url, "news", NEUTRAL, searchable=False, registrant=registrant, canonical=canonical,
                title="archive")


quarry = company(QL, QN, [
    page(f"https://{QL}/about", "own", f"{QN} chief executive Ines Moro restores old lamps.",
         title=f"{QN} about"),
    page("https://copyone.test/ql", "news", f"{QN} was founded in 1998 in a stone barn.",
         canonical="https://wireroot.test/ql", title=f"{QN} one"),
    page("https://copytwo.test/ql", "news", f"{QN} was founded in 1998 beside a quarry.",
         canonical="https://midtwo.test/ql", title=f"{QN} two"),
    page("https://copythree.test/ql", "news", f"{QN} was founded in 1998 by a mason.",
         canonical="https://h3a.test/ql", title=f"{QN} three"),
    page("https://copyfour.test/ql", "news", f"{QN} was founded in 1998 near the cliffs.",
         canonical="https://h4a.test/ql", title=f"{QN} four"),
    page("https://copyfive.test/ql", "news", f"{QN} was founded in 1998 with one kiln.",
         canonical="https://gone.test/ql", title=f"{QN} five"),
    page("https://copysix.test/ql", "news", f"{QN} was founded in 1998 in the old town.",
         canonical="https://midok.test/ql", title=f"{QN} six"),
    orig("https://wireroot.test/ql", registrant="wireroot-media.test"),
    orig("https://midtwo.test/ql", canonical="https://wireroot.test/ql"),
    orig("https://h3a.test/ql", canonical="https://h3b.test/ql"),
    orig("https://h3b.test/ql", canonical="https://h3c.test/ql"),
    orig("https://h3c.test/ql", registrant="h3c-owner.test"),
    orig("https://h4a.test/ql", canonical="https://h4b.test/ql"),
    orig("https://h4b.test/ql", canonical="https://h4c.test/ql"),
    orig("https://h4c.test/ql", canonical="https://h4d.test/ql"),
    orig("https://h4d.test/ql", registrant="h4d-owner.test"),
    orig("https://midok.test/ql", registrant="midok-owner.test", canonical="https://vanished.test/ql"),
])

# ---------------------------------------------------------------- velvet-anchor.test
VA, VN = "velvet-anchor.test", "Velvet Anchor"
velvet = company(VA, VN, [
    page(f"https://{VA}/about", "own", f"{VN} chief executive Ida Crane charters tall ships.",
         title=f"{VN} about"),
    page("https://cyc-a.test/va", "news", f"{VN} is headquartered in Whitby by the pier.",
         registrant="cyc-a-owner.test", canonical="https://cyc-b.test/va", title=f"{VN} a"),
    page("https://cyc-b.test/va", "news", f"{VN} is headquartered in Whitby on the quay.",
         registrant="cyc-b-owner.test", canonical="https://cyc-a.test/va", title=f"{VN} b"),
    page("https://selfref.test/va", "news", f"{VN} was founded in 2012 at the harbour.",
         registrant="selfref-owner.test", canonical="HTTPS://WWW.SELFREF.TEST:443/va#top",
         title=f"{VN} self"),
    page("https://slashy.test/va", "news", f"{VN} was founded in 2012 by a sailmaker.",
         registrant="slashy-owner.test", canonical="https://slashy.test/va/", title=f"{VN} slash"),
    page("https://fpbcopy.test/va", "news", f"{VN} was founded in 2012 with two boats.",
         fpb="WWW.FPB-Source.test", canonical="https://fpbcanon.test/va", title=f"{VN} fpb"),
    page("https://fpbcanon.test/va", "news", NEUTRAL, searchable=False, registrant="fpbcanon-owner.test",
         title="archive"),
    page("https://badcanon.test/va", "news", f"{VN} employs 60 people at sea.",
         registrant="badcanon-owner.test", canonical="/va-original", title=f"{VN} bad"),
    page("https://anchorwire.test/va", "news", f"{VN} investors include Sorrel Ventures.",
         effective="2025-02-02", title=f"{VN} wire"),
])

# ---------------------------------------------------------------- cobalt-meadow.test
CM, CN = "cobalt-meadow.test", "Cobalt Meadow"
cobalt = company(CM, CN, [
    page("https://registry-cm.test/e/7", "filing",
         f"The registered name of {CN} is {CN} Ltd.\n{CN} investors of record include Harrow Ventures.",
         effective="2023-05-01", title=f"{CN} register"),
    page("https://meadowpost.test/cm1", "news",
         f"{CN} raised $9M in a round led by Juniper Hill.", effective="2024-03-01",
         title=f"{CN} post"),
    page("https://grainwire.test/cm2", "news",
         f"{CN} raised $9 million in funding backed by Juniper Hill and Pike Row.",
         epochs=(0, 1, 3, 4), effective="2024-03-05", title=f"{CN} grain"),
    page("https://synd-one.test/cm", "news", f"{CN} investors include Kestrel Growth Fund.",
         fpb="kestrelwire.test", effective="2022-01-01", title=f"{CN} synd one"),
    page("https://synd-two.test/cm", "news", f"{CN} investors include Kestrel Growth Fund.",
         fpb="kestrelwire.test", effective="2022-01-01", title=f"{CN} synd two"),
    page("https://fieldnotes.test/cm", "news", f"{CN} investors include Kestrel Growth Fund.",
         epochs=(1, 2, 3, 4), effective="2022-01-01", title=f"{CN} field"),
    page(f"https://{CM}/investors", "own", f"{CN} investors include Harrow Ventures.",
         epochs=(1, 2, 3, 4), title=f"{CN} investors"),
    page("https://meadowpost.test/cm-notes", "news",
         f"{CN} is not backed by Moss Capital.\nLarch Partners invested in a bakery.\n"
         f"{CN} is led by Quiet Peak.\n{CN} Ventures is an investor in {CN}.",
         title=f"{CN} notes"),
    page("https://tillerdaily.test/cm", "news",
         f"{CN} investors include Opal Ridge Capital and Sable Equity.", effective="2024-01-01",
         title=f"{CN} tiller"),
])

# ---------------------------------------------------------------- ember-quay.test
EQ, EN = "ember-quay.test", "Ember Quay"
ember = company(EQ, EN, [
    page(f"https://{EQ}/team", "own", f"{EN} chief executive Nora Brisk opens every board meeting.",
         epochs=(0, 1, 4), effective="2020-01-01", title=f"{EN} team"),
    page("https://harbourlog.test/eq", "news", f"{EN} chief executive Nora Brisk spoke at the port forum.",
         epochs=(1, 2), effective="2020-01-01", title=f"{EN} log"),
    page("https://harbourlog.test/eq", "news", f"{EN} chief executive Omar Teel spoke at the port forum.",
         epochs=(3,), effective="2025-06-01", title=f"{EN} log"),
    page("https://harbourlog.test/eq", "news", f"{EN} chief executive Nora Brisk spoke at the port forum.",
         epochs=(4,), effective="2025-09-01", title=f"{EN} log"),
    page(f"https://{EQ}/leadership", "own",
         f"{EN} chief financial officer Pia Lorne signs the accounts.", epochs=(0,),
         effective="2021-01-01", title=f"{EN} leadership"),
    page(f"https://{EQ}/leadership", "own",
         f"{EN} chief financial officer Pia Lorne signs the accounts.\n"
         f"{EN} chief technology officer Rex Dunn runs the cranes.", epochs=(1, 2, 3, 4),
         effective="2021-01-01", title=f"{EN} leadership"),
    page("https://quaytimes.test/eq", "news",
         f"{EN} chief financial officer Pia Lorne presented the results.", epochs=(0, 1),
         effective="2021-02-01", title=f"{EN} times"),
    page("https://quaytimes.test/eq", "news",
         f"{EN} chief financial officer Pia Lorne presented the results.\n"
         f"{EN} chief technology officer Rex Dunn showed the new cranes.", epochs=(2, 3, 4),
         effective="2021-02-01", title=f"{EN} times"),
])


def main():
    os.makedirs(OUT, exist_ok=True)
    for c in (lumen, quarry, velvet, cobalt, ember):
        with open(os.path.join(OUT, c["domain"] + ".json"), "w") as fh:
            json.dump(c, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
