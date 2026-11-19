"""Appendix A support rules: the spec's own examples plus constructed sentences."""

from __future__ import annotations

import pytest

from app.support import (
    company_name,
    headcount_range,
    is_single_sentence,
    sentences,
    split_page,
    supported_values,
    supports,
)

ACME = "acme-robotics.test"


# --- §4 Pages ----------------------------------------------------------------------------------


def test_header_and_prose_split():
    text = ("Kind: news\nFirst-Published-By: wire.test\nFacts: {\"ceo\": \"X\"}\n\n"
            "Acme Robotics was founded in 2014.\nSecond line.")
    header, prose = split_page(text)
    assert header == ["Kind: news", "First-Published-By: wire.test", 'Facts: {"ceo": "X"}']
    assert prose == "Acme Robotics was founded in 2014.\nSecond line."


def test_text_without_header_is_all_prose():
    text = "Acme Robotics: a history.\n\nMore."
    assert split_page(text) == ([], text)


def test_lowercase_or_spaced_name_is_not_a_header():
    assert split_page("kind: news\n\nx")[0] == []
    assert split_page("Two Words: value\n\nx")[0] == []


# --- A.1 sentences -------------------------------------------------------------------------------


def test_sentence_split_on_terminators_followed_by_whitespace():
    assert sentences("One. Two! Three? Four") == ["One.", "Two!", "Three?", "Four"]


def test_closing_marks_stay_with_their_sentence():
    assert sentences('He said "go." Then (it ended.) Done.') == ['He said "go."', "Then (it ended.)", "Done."]


def test_no_split_without_following_whitespace():
    assert sentences("Visit acme-robotics.test now. Version 1.5 shipped.") == [
        "Visit acme-robotics.test now.", "Version 1.5 shipped."]


def test_legal_suffix_dot_does_not_end_a_sentence():
    assert sentences("Acme Robotics, Inc. was founded in 2014. Next.") == [
        "Acme Robotics, Inc. was founded in 2014.", "Next."]
    assert sentences("Owned by Foo S.A. since 2001.") == ["Owned by Foo S.A. since 2001."]


def test_suffix_inside_a_longer_word_still_ends_a_sentence():
    assert sentences("It is BigInc. Then more.") == ["It is BigInc.", "Then more."]


def test_lines_split_sentences_and_empty_ones_are_dropped():
    assert sentences("First line\n\n  Second.  \nThird") == ["First line", "Second.", "Third"]


def test_single_sentence():
    assert is_single_sentence("Acme Robotics was founded in 2014.")
    assert is_single_sentence("Acme Robotics was\n founded in 2014.")
    assert not is_single_sentence("One. Two.")
    assert not is_single_sentence("   ")


# --- A.2 spec examples -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("excerpt", "expected"),
    [
        ("Dana Ruiz has led Acme Robotics as chief executive since 2021.", {"ceo": "Dana Ruiz"}),
        ("Acme Robotics CEO: Sam Ortiz.", {"ceo": "Sam Ortiz"}),
        ("Acme Robotics was founded in 2014.", {"founded_year": 2014}),
        ("Acme Robotics employs about 120 people.", {"headcount_range": "51-200"}),
        ("Acme Robotics is reportedly in talks to raise $40M.", {}),
        ("Acme Robotics opened a sales office in Porto.", {}),
        ("Acme Robotics has raised $12M.", {"funding_total": 12_000_000}),
        ("Acme Robotics has raised 12 million dollars.", {"funding_total": 12_000_000}),
    ],
)
def test_spec_examples(excerpt, expected):
    assert supported_values(excerpt, ACME) == expected


def test_company_name_from_domain():
    assert company_name("acme-robotics.test") == "acme robotics"
    assert company_name("globex.co.uk") == "globex"


def test_must_name_the_company():
    assert supported_values("The firm was founded in 2014.", ACME) == {}
    assert supported_values("acme-robotics.test was founded in 2014.", ACME) == {"founded_year": 2014}
    assert supported_values("ACME ROBOTICS was founded in 2014.", ACME) == {"founded_year": 2014}


def test_name_matched_as_whole_word():
    assert supported_values("Acme Roboticsx was founded in 2014.", ACME) == {}
    assert supported_values("MegaAcme Robotics was founded in 2014.", ACME) == {}


def test_phrases_are_whole_words():
    assert supported_values("Acme Robotics was cofounded in 2014.", ACME) == {}
    assert supported_values("Acme Robotics was co-founded in 2014.", ACME) == {"founded_year": 2014}


@pytest.mark.parametrize("negation", ["not", "could", "former", "formerly", "plans to", "seeking", "will become"])
def test_negating_phrases(negation):
    assert supported_values(f"Acme Robotics {negation} was founded in 2014.", ACME) == {}


def test_negation_matched_as_whole_word():
    assert supported_values("Acme Robotics, notable for drones, was founded in 2014.", ACME) == {
        "founded_year": 2014}


def test_more_than_one_sentence_supports_nothing():
    assert supported_values("Acme Robotics was founded in 2014. It grew.", ACME) == {}


# --- legal_name ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("excerpt", "value"),
    [
        ("The legal name of Acme Robotics is Acme Robotics, Inc.", "Acme Robotics, Inc."),
        ("Acme Robotics Holdings GmbH is the registered name.", "Acme Robotics Holdings GmbH"),
        ("Acme Robotics is registered as Acme Robotics Pty Ltd today.", "Acme Robotics Pty Ltd"),
        ("Acme Robotics is registered as Acme Robotics AI Labs LLC.", "Acme Robotics AI Labs LLC"),
        ("The legal entity is acme robotics S.A.S. in France.", "acme robotics S.A.S."),
        ("Acme Robotics AG Ltd is its legal name.", "Acme Robotics AG"),
    ],
)
def test_legal_name_values(excerpt, value):
    assert supported_values(excerpt, ACME).get("legal_name") == value


def test_legal_name_suffix_needs_boundary_and_exact_case():
    assert "legal_name" not in supported_values("The legal name is Acme Robotics Incorporated.", ACME)
    assert "legal_name" not in supported_values("The legal name is Acme Robotics inc. now.", ACME)
    assert supported_values("The legal name is Acme Robotics ASA.", ACME)["legal_name"] == "Acme Robotics ASA"


def test_legal_name_two_different_values_support_nothing():
    excerpt = "The registered name of Acme Robotics Ltd is Acme Robotics Group Ltd."
    assert "legal_name" not in supported_values(excerpt, ACME)


# --- hq_city ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("excerpt", "value"),
    [
        ("Acme Robotics is headquartered in Lisbon, Portugal.", "Lisbon"),
        ("Acme Robotics is based in New York City.", "New York City"),
        ("Acme Robotics has its head office in Saint-Denis.", "Saint-Denis"),
        ("Acme Robotics is based in Zürich.", "Zürich"),
        ("Acme Robotics is based in Rio de Janeiro.", "Rio"),
    ],
)
def test_hq_city_values(excerpt, value):
    assert supported_values(excerpt, ACME).get("hq_city") == value


def test_hq_city_needs_a_place_directly_after_the_phrase():
    assert "hq_city" not in supported_values("Acme Robotics is based in the capital.", ACME)


def test_hq_city_part_of_a_longer_run():
    assert "hq_city" not in supported_values("Acme Robotics Is Based In Lisbon.", ACME)


def test_hq_city_two_cities_support_nothing():
    assert "hq_city" not in supported_values(
        "Acme Robotics, based in Porto, is headquartered in Lisbon.", ACME)


# --- ceo --------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("excerpt", "value"),
    [
        ("Acme Robotics Chief Executive Officer Mia Lund spoke.", "Mia Lund"),
        ("The CEO of Acme Robotics is Jean Paul Morel.", "Jean Paul Morel"),
        ("Acme Robotics named Åsa Öberg as CEO.", "Åsa Öberg"),
    ],
)
def test_ceo_values(excerpt, value):
    assert supported_values(excerpt, ACME).get("ceo") == value


def test_ceo_run_too_long_or_short():
    assert "ceo" not in supported_values("Acme Robotics CEO Anna Maria Lisa Berg spoke.", ACME)
    assert "ceo" not in supported_values("Acme Robotics hired Berg as CEO.", ACME)


def test_ceo_two_names_support_nothing():
    assert "ceo" not in supported_values("Acme Robotics CEO Mia Lund met Tom Berg.", ACME)


# --- founded_year -----------------------------------------------------------------------------------------------


def test_founded_year_ignores_amounts_and_needs_four_digits():
    assert supported_values("Acme Robotics was founded in 2014 with $2,000 dollars.", ACME)[
        "founded_year"] == 2014
    assert "founded_year" not in supported_values("Acme Robotics was founded in 1799.", ACME)
    assert "founded_year" not in supported_values("Acme Robotics was founded in 2014 or 2015.", ACME)


def test_founded_year_letter_adjacent_digits_are_not_numbers():
    assert supported_values("Acme Robotics was founded in 2014 by the B52 team.", ACME)["founded_year"] == 2014


# --- headcount_range --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("count", "label"),
    [(1, "1-10"), (10, "1-10"), (11, "11-50"), (200, "51-200"), (201, "201-500"), (1000, "501-1000"),
     (5000, "1001-5000"), (10000, "5001-10000"), (10001, "10001+")],
)
def test_headcount_buckets(count, label):
    assert headcount_range(count) == label


def test_headcount_values():
    assert supported_values("Acme Robotics has 1,200 employees.", ACME)["headcount_range"] == "1001-5000"
    assert supported_values("Acme Robotics has 51-200 employees.", ACME)["headcount_range"] == "51-200"
    assert "headcount_range" not in supported_values("Acme Robotics has 40-60 employees.", ACME)
    assert "headcount_range" not in supported_values("Acme Robotics has 12.5 staff.", ACME)


def test_headcount_with_a_year_in_the_same_sentence():
    assert "headcount_range" not in supported_values("In 2020 Acme Robotics had 120 employees.", ACME)


# --- funding_total ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("amount", "value"),
    [
        ("$12M", 12_000_000), ("$12.5 million", 12_500_000), ("US$12 million", 12_000_000),
        ("USD 12 million", 12_000_000), ("$12m", 12_000_000), ("$12,000,000", 12_000_000),
        ("$3mn", 3_000_000), ("$1.2bn", 1_200_000_000), ("$750k", 750_000), ("$2 billion", 2_000_000_000),
        ("12,000,000 US dollars", 12_000_000), ("12 million dollars", 12_000_000), ("usd12M", 12_000_000),
    ],
)
def test_funding_amount_forms(amount, value):
    assert supported_values(f"Acme Robotics has raised {amount} so far.", ACME)["funding_total"] == value


@pytest.mark.parametrize("amount", ["€12M", "12 million euros", "AU$12M", "$12Mx", "$1,2345", "$12.5"])
def test_not_dollar_amounts(amount):
    assert "funding_total" not in supported_values(f"Acme Robotics has raised {amount} so far.", ACME)


def test_non_whole_amount_is_ignored_but_still_masks_numbers():
    assert supported_values("Acme Robotics raised $12M at $0.5 per share.", ACME)["funding_total"] == 12_000_000
    assert supported_values("Acme Robotics was founded in 2014 and raised $1999.5 in fees.", ACME)[
        "founded_year"] == 2014
    assert "headcount_range" not in supported_values("Acme Robotics staff raised $12.5 each.", ACME)


def test_two_different_amounts_support_nothing():
    assert "funding_total" not in supported_values("Acme Robotics raised $12M after $3M.", ACME)


def test_same_amount_written_twice_supports_it():
    assert supported_values("Acme Robotics raised $12M (12 million dollars).", ACME)["funding_total"] == 12_000_000


def test_supports_checks_value_and_type():
    excerpt = "Acme Robotics was founded in 2014."
    assert supports(excerpt, "founded_year", 2014, ACME)
    assert not supports(excerpt, "founded_year", 2015, ACME)
    assert not supports(excerpt, "founded_year", "2014", ACME)
