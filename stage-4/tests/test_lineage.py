"""Lineage header lines, kind for a company, lookalikes and origins (stage-4.md; D-79 to D-82)."""

from __future__ import annotations

import asyncio

import pytest

from app.lineage import is_lookalike, parse_lineage, resolve_origin, same_url, url_host
from app.pages import page_meta
from app.support import split_page

DOMAIN = "acme-robotics.test"


def header(text: str) -> list[str]:
    return split_page(text)[0]


def page(*lines: str) -> str:
    return "\n".join([*lines, "", "Prose."])


# --- D-79 header lines ------------------------------------------------------------------------------------


def test_registrant_normalised_and_first_occurrence_wins():
    lineage = parse_lineage(header(page("Registrant:  WWW.Wire.TEST. ", "Registrant: other.test")), "https://x.test/")
    assert lineage.registrant == "wire.test"


@pytest.mark.parametrize("raw", ["not a domain", "single", "-bad-.test", "", "a..test"])
def test_invalid_registrant_falls_back_to_own_host(raw):
    lineage = parse_lineage(header(page("Kind: news", f"Registrant: {raw}")), "https://WWW.Mirror.test./a")
    assert lineage.registrant == "mirror.test"


def test_no_registrant_line_is_own_host():
    assert parse_lineage(header(page("Kind: news")), "https://www.wire.test/a").registrant == "wire.test"
    assert parse_lineage([], "https://wire.test/a").registrant == "wire.test"


def test_lineage_lines_in_the_prose_are_not_read():
    text = "Kind: news\n\nRegistrant: wire.test\nFirst-Published-By: wire.test"
    lineage = parse_lineage(header(text), "https://mirror.test/")
    assert (lineage.registrant, lineage.first_published_by) == ("mirror.test", None)


@pytest.mark.parametrize("raw, valid", [
    ("https://wire.test/story", True),
    ("HTTP://Wire.TEST/story?x=1#frag", True),
    ("ftp://wire.test/story", False),
    ("/relative/path", False),
    ("wire.test/story", False),
    ("https://localhost/story", False),
    ("https://wire.test:notaport/", False),
    ("https:///nohost", False),
])
def test_canonical_validity(raw, valid):
    lineage = parse_lineage(header(page(f"Canonical: {raw}")), "https://mirror.test/")
    assert (lineage.canonical is not None) == valid


def test_first_published_by_normalised_or_absent():
    assert parse_lineage(header(page("First-Published-By: Www.Wire.Test")), "https://m.test/").first_published_by == "wire.test"
    assert parse_lineage(header(page("First-Published-By: nope")), "https://m.test/").first_published_by is None


# --- D-80 URL equality --------------------------------------------------------------------------------------


@pytest.mark.parametrize("a, b, same", [
    ("https://wire.test/a", "HTTPS://WWW.Wire.Test./a", True),
    ("https://wire.test", "https://wire.test/", True),
    ("https://wire.test:443/a", "https://wire.test/a", True),
    ("http://wire.test:80/a", "http://wire.test/a", True),
    ("https://wire.test/a#x", "https://wire.test/a", True),
    ("https://wire.test/a", "http://wire.test/a", False),
    ("https://wire.test:8443/a", "https://wire.test/a", False),
    ("https://wire.test/a/", "https://wire.test/a", False),
    ("https://wire.test/A", "https://wire.test/a", False),
    ("https://wire.test/a?x=1", "https://wire.test/a", False),
    ("https://wire.test/a%20b", "https://wire.test/a b", False),
])
def test_same_url(a, b, same):
    assert same_url(a, b) is same


# --- D-81 kind and lookalike -----------------------------------------------------------------------------


@pytest.mark.parametrize("text, url, kind", [
    (page("Kind: own", "Registrant: acme-robotics.test"), "https://acme-robotics.test/", "own"),
    (page("Kind: own"), "https://acme-robotics.test/", "own"),                       # registrant = own host
    (page("Kind: own"), "https://acme-robotics-inc.test/", "aggregator"),            # registrant = its host
    (page("Kind: own", "Registrant: squatter.test"), "https://acme-robotics.test/", "aggregator"),
    (page("Kind: own", "Registrant: acme-robotics.test"), "https://mirror.test/", "own"),
    (page("Registrant: other.test"), "https://acme-robotics.test/", "aggregator"),   # host fallback, not registered
    (page("Kind: filing", "Registrant: registry.test"), "https://registry.test/", "filing"),
    (page("Kind: news", "Registrant: acme-robotics.test"), "https://wire.test/", "news"),
    (page("Kind: aggregator", "Registrant: acme-robotics.test"), "https://acme-robotics.test/", "aggregator"),
])
def test_kind_for_the_company(text, url, kind):
    assert page_meta(text, url, DOMAIN).kind == kind


@pytest.mark.parametrize("text, url, lookalike", [
    (page("Kind: own"), "https://acme-robotics-inc.test/", False),             # registrant is its own host
    (page("Kind: own", "Registrant: squatter.test"), "https://acme-robotics.test/", True),
    (page("Kind: own", "Registrant: acme-robotics.test"), "https://acme-robotics.co.test/", True),
    (page("Kind: news", "Registrant: squatter.test"), "https://acme-robotics.test/", False),  # does not state own
    (page("Registrant: squatter.test"), "https://acme-robotics.test/", False),  # own only by host fallback
    (page("Kind: Own", "Registrant: squatter.test"), "https://acme-robotics.test/", False),   # stated exactly
    (page("Kind: own", "Registrant: Www.Acme-Robotics.Test"), "https://acme-robotics.test/", False),
])
def test_lookalike(text, url, lookalike):
    assert page_meta(text, url, DOMAIN).lookalike is lookalike
    assert is_lookalike(parse_lineage(header(text), url), url) is lookalike


# --- D-82 origins ------------------------------------------------------------------------------------------


class Web:
    """A fake provider: served texts by URL, and every URL fetched."""

    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages
        self.fetched: list[str] = []

    async def fetch(self, url: str) -> str | None:
        self.fetched.append(url)
        return self.pages.get(url)


def origin(text: str, url: str, web: Web | None = None) -> str:
    web = web or Web({})
    return asyncio.run(resolve_origin(url, header(text), DOMAIN, web.fetch))


def test_rule_1_first_published_by_wins_and_fetches_nothing():
    web = Web({})
    text = page("Kind: news", "Registrant: daily.test", "Canonical: https://other.test/x", "First-Published-By: wire.test")
    assert origin(text, "https://daily.test/a", web) == "wire.test"
    assert web.fetched == []


def test_rule_4_registrant():
    assert origin(page("Kind: news", "Registrant: daily.test"), "https://mirror.test/a") == "daily.test"
    assert origin(page("Kind: news"), "https://www.mirror.test/a") == "mirror.test"


def test_rule_3_lookalike_is_the_company():
    assert origin(page("Kind: own", "Registrant: squatter.test"), "https://acme-robotics.test/") == DOMAIN


def test_canonical_to_itself_is_not_followed():
    web = Web({})
    text = page("Kind: news", "Registrant: daily.test", "Canonical: HTTPS://WWW.daily.test/a#top")
    assert origin(text, "https://daily.test/a", web) == "daily.test"
    assert web.fetched == []


def test_rule_2_one_hop_takes_the_originals_origin():
    web = Web({"https://wire.test/story": page("Kind: news", "Registrant: wire.test")})
    text = page("Kind: news", "Registrant: daily.test", "Canonical: https://wire.test/story")
    assert origin(text, "https://daily.test/a", web) == "wire.test"
    assert web.fetched == ["https://wire.test/story"]


def test_rule_2_original_with_first_published_by():
    web = Web({"https://wire.test/story": page("Registrant: wire.test", "First-Published-By: agency.test")})
    assert origin(page("Canonical: https://wire.test/story"), "https://daily.test/a", web) == "agency.test"


def test_rule_2_original_that_is_a_lookalike():
    web = Web({"https://acme-robotics.co.test/": page("Kind: own", "Registrant: squatter.test")})
    assert origin(page("Canonical: https://acme-robotics.co.test/"), "https://daily.test/a", web) == DOMAIN


def test_unserved_original_takes_the_host_of_its_url():
    web = Web({})
    text = page("Kind: news", "Registrant: daily.test", "Canonical: https://WWW.Gone.test/story")
    assert origin(text, "https://daily.test/a", web) == "gone.test"


def chain(n: int, last: str) -> dict[str, str]:
    """Pages h1 ... hn on hosts h1.test ... hn.test, each canonical to the next; hn is ``last``."""
    pages = {f"https://h{i}.test/": page(f"Registrant: r{i}.test", f"Canonical: https://h{i + 1}.test/")
             for i in range(1, n)}
    pages[f"https://h{n}.test/"] = last
    return pages


@pytest.mark.parametrize("hops", [1, 2, 3])
def test_chains_up_to_three_hops_are_followed(hops):
    web = Web(chain(hops, page("Registrant: end.test")))
    start = page("Registrant: start.test", "Canonical: https://h1.test/")
    assert origin(start, "https://start.test/", web) == "end.test"
    assert len(web.fetched) == hops


def test_a_fourth_hop_takes_the_host_of_its_url():
    web = Web(chain(4, page("Registrant: end.test")))
    start = page("Registrant: start.test", "Canonical: https://h1.test/")
    assert origin(start, "https://start.test/", web) == "h4.test"
    assert web.fetched == ["https://h1.test/", "https://h2.test/", "https://h3.test/"]


def test_third_original_with_first_published_by_needs_no_fourth_hop():
    pages = chain(3, page("Registrant: r3.test", "Canonical: https://h4.test/", "First-Published-By: fp.test"))
    web = Web(pages)
    assert origin(page("Canonical: https://h1.test/"), "https://start.test/", web) == "fp.test"


def test_a_cycle_ends_at_the_hop_limit():
    a = page("Registrant: a.test", "Canonical: https://b.test/")
    b = page("Registrant: b.test", "Canonical: https://a.test/")
    web = Web({"https://a.test/": a, "https://b.test/": b})
    # a -> b (1) -> a (2) -> b (3) -> a would be a fourth hop: the host of a's URL
    assert origin(a, "https://a.test/", web) == "a.test"
    assert len(web.fetched) == 3


def test_url_host():
    assert url_host("https://WWW.Acme.Test./x") == "acme.test"
    assert url_host("not a url") == ""
