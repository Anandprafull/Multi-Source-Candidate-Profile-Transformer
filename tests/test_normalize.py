"""Tests for deterministic normalization functions."""
from src import normalize


def test_normalize_date_variants():
    assert normalize.normalize_date("Jan 2020").value == "2020-01"
    assert normalize.normalize_date("2020-03").value == "2020-03"
    assert normalize.normalize_date("03/2019").value == "2019-03"
    assert normalize.normalize_date("2018").value == "2018"
    assert normalize.normalize_date("present").value == "present"
    assert normalize.normalize_date("Current").value == "present"


def test_normalize_date_failure_keeps_raw():
    res = normalize.normalize_date("not a date at all")
    assert res.ok is False
    assert res.value is None
    assert res.raw == "not a date at all"


def test_normalize_phone_e164_with_plus():
    res = normalize.normalize_phone("+1 (415) 555-0101")
    assert res.ok and res.value == "+14155550101"


def test_normalize_phone_uses_country_hint():
    res = normalize.normalize_phone("07700 900123", default_region="GB")
    assert res.ok and res.value.startswith("+44")


def test_normalize_phone_ambiguous_fails_rather_than_guessing():
    res = normalize.normalize_phone("12345")
    assert res.ok is False and res.value is None


def test_normalize_country_names_and_codes():
    assert normalize.normalize_country("United States").value == "US"
    assert normalize.normalize_country("USA").value == "US"
    assert normalize.normalize_country("uk").value == "GB"
    assert normalize.normalize_country("India").value == "IN"
    assert normalize.normalize_country("DE").value == "DE"


def test_normalize_country_fuzzy():
    res = normalize.normalize_country("Untied States")  # typo
    assert res.ok and res.value == "US" and res.fuzzy


def test_normalize_country_unknown_fails():
    res = normalize.normalize_country("Atlantis")
    assert res.ok is False


def test_normalize_skill_alias_and_fuzzy():
    assert normalize.normalize_skill("py").value == "Python"
    assert normalize.normalize_skill("reactjs").value == "React"
    res = normalize.normalize_skill("javascrpt")  # typo
    assert res.value == "JavaScript" and res.fuzzy


def test_normalize_skill_unknown_kept_uncanonicalized():
    res = normalize.normalize_skill("Underwater Basket Weaving")
    assert res.ok and res.method == "direct"
    assert res.value == "Underwater Basket Weaving"


def test_normalize_name():
    assert normalize.normalize_name("john smith").value == "John Smith"
    assert normalize.normalize_name("ADA LOVELACE").value == "Ada Lovelace"
    assert normalize.normalize_name("ronald mcdonald").value == "Ronald McDonald"
    assert normalize.normalize_name("ludwig van beethoven").value == "Ludwig van Beethoven"
    assert normalize.normalize_name("jean-luc picard").value == "Jean-Luc Picard"
    assert normalize.normalize_name("conan o'brien").value == "Conan O'Brien"


def test_normalize_url():
    assert normalize.normalize_url("linkedin.com/in/prafull").value == "https://linkedin.com/in/prafull"
    assert normalize.normalize_url("http://GitHub.com/octocat/").value == "http://github.com/octocat"
    assert normalize.normalize_url("https://www.google.com").value == "https://www.google.com"


def test_normalize_country_pycountry():
    # Test lookup of country names not in the static mapping
    assert normalize.normalize_country("Sweden").value == "SE"
    assert normalize.normalize_country("Singapore").value == "SG"
    assert normalize.normalize_country("SWE").value == "SE"

