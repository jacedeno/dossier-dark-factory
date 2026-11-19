"""Unit tests for the reviewer oracle. Cases are the specification's own examples plus sentences
constructed by the reviewer (none copied from the sample corpus)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from appendix_a import (amounts, is_single_sentence, numbers, sentences, split_header,  # noqa: E402
                        supported_value, supports)

D = "acme-robotics.test"


def sv(s, f):
    return supported_value(s, f, D)


# ---- spec table A.2
def test_spec_examples():
    assert sv("Dana Ruiz has led Acme Robotics as chief executive since 2021.", "ceo") == "Dana Ruiz"
    assert sv("Acme Robotics CEO: Sam Ortiz.", "ceo") == "Sam Ortiz"
    assert sv("Acme Robotics was founded in 2014.", "founded_year") == 2014
    assert sv("Acme Robotics employs about 120 people.", "headcount_range") == "51-200"
    for f in ("funding_total", "legal_name", "hq_city", "ceo", "founded_year", "headcount_range"):
        assert sv("Acme Robotics is reportedly in talks to raise $40M.", f) is None
        assert sv("Acme Robotics opened a sales office in Porto.", f) is None


def test_spec_funding_forms():
    assert sv("Acme Robotics has raised $12M.", "funding_total") == 12000000
    assert sv("Acme Robotics has raised 12 million dollars.", "funding_total") == 12000000
    for t in ("$12.5 million", "US$12 million", "USD 12 million", "$12m", "$12,000,000",
              "12,000,000 US dollars"):
        a = amounts("x " + t + " y")
        assert len(a) == 1, t
    assert amounts("x $12.5 million y")[0].dollars == 12500000
    assert amounts("x USD 12 million y")[0].dollars == 12000000
    assert amounts("raised EUR 12 million") == []
    assert sv("Acme Robotics raised EUR 12 million.", "funding_total") is None
    assert sv("Acme Robotics raised $1.2345k in funding.", "funding_total") is None  # not whole
    assert sv("Acme Robotics raised $2bn in funding.", "funding_total") == 2000000000
    assert sv("Acme Robotics raised $3 thousand.", "funding_total") == 3000


def test_legal_name():
    assert sv("Acme Robotics, Inc. is the legal name of the firm.", "legal_name") == "Acme Robotics, Inc."
    assert sv("The registered name is Acme Robotics Holdings GmbH today.", "legal_name") == \
        "Acme Robotics Holdings GmbH"
    assert sv("The legal entity is ACME ROBOTICS AB.", "legal_name") == "ACME ROBOTICS AB"
    # lowercase word between name and suffix breaks it
    assert sv("The legal entity is Acme Robotics group Ltd.", "legal_name") is None
    # no suffix at all
    assert sv("The legal name is Acme Robotics.", "legal_name") is None
    # shortest wins: Acme Robotics AS rather than ... ASA
    assert sv("The registered company Acme Robotics AS Oy exists.", "legal_name") == "Acme Robotics AS"
    # two different legal names
    assert sv("Acme Robotics Ltd is the legal name, not Acme Robotics LLC.", "legal_name") is None
    assert sv("Acme Robotics Pty Ltd is its registered name.", "legal_name") == "Acme Robotics Pty Ltd"
    # suffix glued to a letter is not a suffix
    assert sv("The registered name is Acme Robotics Ltda.", "legal_name") is None


def test_hq_city():
    assert sv("Acme Robotics is headquartered in Lisbon, Portugal.", "hq_city") == "Lisbon"
    assert sv("Acme Robotics is based in San Francisco.", "hq_city") == "San Francisco"
    assert sv("Acme Robotics has its head office in Zürich.", "hq_city") == "Zürich"
    assert sv("Acme Robotics is based in Stratford-Upon-Avon.", "hq_city") == "Stratford-Upon-Avon"
    assert sv("Acme Robotics is based in the north.", "hq_city") is None
    assert sv("Acme Robotics is based in Lisbon and has headquarters in Porto.", "hq_city") is None


def test_ceo():
    assert sv("Acme Robotics chief executive officer Ana María Soto spoke.", "ceo") == "Ana María Soto"
    assert sv("The CEO of Acme Robotics is Jean Müller.", "ceo") == "Jean Müller"
    # four capitalised words in a row are not a person's name
    assert sv("Acme Robotics CEO Ana Bela Costa Dias spoke.", "ceo") is None
    # a single word is not a name
    assert sv("Acme Robotics CEO Ana spoke.", "ceo") is None
    assert sv("Acme Robotics named Dana Ruiz CEO, replacing Sam Ortiz.", "ceo") is None
    assert sv("Dana Ruiz is the former CEO of Acme Robotics.", "ceo") is None


def test_founded_and_headcount():
    assert sv("Acme Robotics was incorporated in 1999 and employs 40 staff.", "founded_year") == 1999
    assert sv("Acme Robotics was incorporated in 1999 and employs 40 staff.", "headcount_range") is None
    assert sv("Acme Robotics has 51-200 employees.", "headcount_range") == "51-200"
    assert sv("Acme Robotics has 50-100 employees.", "headcount_range") is None
    assert sv("Acme Robotics employs 12,500 people.", "headcount_range") == "10001+"
    assert sv("Acme Robotics employs 10,000 people.", "headcount_range") == "5001-10000"
    assert sv("Acme Robotics employs 1,575 people.", "headcount_range") == "1001-5000"
    assert sv("Acme Robotics raised $2014 in funding.", "founded_year") is None
    assert sv("Acme Robotics was founded in 1799.", "founded_year") is None
    assert sv("Acme Robotics was founded in 2100.", "founded_year") is None
    assert sv("Acme Robotics was founded in Q2014.", "founded_year") is None
    assert [n.text for n in numbers("a 1,200 b 12,00 c 1.2.3 d 12.5 e")] == ["1,200", "12.5"]


def test_name_and_domain_matching():
    assert sv("acme-robotics.test was founded in 2014.", "founded_year") == 2014
    assert sv("ACME ROBOTICS was founded in 2014.", "founded_year") == 2014
    assert sv("AcmeRobotics was founded in 2014.", "founded_year") is None
    assert sv("Acme Robotix was founded in 2014.", "founded_year") is None
    assert sv("Acme  Robotics was founded in 2014.", "founded_year") == 2014  # whitespace run


def test_negations_whole_word():
    assert sv("Acme Robotics was founded in 2014 and cannot stop.", "founded_year") == 2014
    assert sv("Acme Robotics was not founded in 2014.", "founded_year") is None
    assert sv("Acme Robotics, formerly Acme Labs, was founded in 2014.", "founded_year") is None


def test_sentences():
    p = "Acme Robotics, Inc. makes arms. It is big!  Really? \"Yes.\" Then (so.) end\nNext line"
    assert sentences(p) == ["Acme Robotics, Inc. makes arms.", "It is big!", "Really?", "\"Yes.\"",
                            "Then (so.)", "end", "Next line"]
    assert is_single_sentence("Acme Robotics, Inc. makes arms.")
    assert not is_single_sentence("Acme makes arms. It is big.")
    assert sentences("Version 2.5 is out.") == ["Version 2.5 is out."]
    assert sv("Acme Robotics was founded in 2014. It employs 120 people.", "founded_year") is None


def test_header():
    h, p = split_header("Kind: news\nFacts: {\"ceo\": \"X\"}\n\nAcme Robotics text.\n\nMore.")
    assert h == ["Kind: news", "Facts: {\"ceo\": \"X\"}"]
    assert p == "Acme Robotics text.\n\nMore."
    h, p = split_header("Acme Robotics text.\nKind: x")
    assert h == [] and p == "Acme Robotics text.\nKind: x"
    h, p = split_header("First-Published-By: wire.test\n\nBody")
    assert p == "Body"


def test_supports_type():
    assert supports("Acme Robotics was founded in 2014.", "founded_year", 2014, D)
    assert not supports("Acme Robotics was founded in 2014.", "founded_year", "2014", D)


def test_ruling_d26_non_whole_amounts():
    # D-26: a non-whole amount is not a value and does not block support
    assert sv("Acme Robotics raised $12M at $0.5 per share.", "funding_total") == 12000000
    assert sv("Acme Robotics raised $0.5 in funding.", "funding_total") is None
