"""Tests for fuzzy header/key -> canonical field mapping."""
from src import field_mapper


def test_exact_aliases():
    assert field_mapper.map_field("Full Name").canonical == "full_name"
    assert field_mapper.map_field("e-mail").canonical == "emails"
    assert field_mapper.map_field("Mobile Number").canonical == "phones"
    assert field_mapper.map_field("Current Company").canonical == "current_company"


def test_fuzzy_close_match():
    m = field_mapper.map_field("Candiate Naem")  # typos
    assert m.canonical == "full_name"
    assert m.score > 0.5


def test_dotted_last_segment_match():
    assert field_mapper.map_field("location.state").canonical == "location.region"
    assert field_mapper.map_field("contact.home_country").canonical == "location.country"


def test_unknown_column_is_unmapped_not_dropped():
    m = field_mapper.map_field("Favorite Color")
    assert m.canonical is None
    assert m.method == "unmapped"


def test_map_headers_returns_all():
    headers = ["Name", "Email", "Weird Internal Code"]
    out = field_mapper.map_headers(headers)
    assert set(out.keys()) == set(headers)
    assert out["Name"].canonical == "full_name"
    assert out["Weird Internal Code"].canonical is None


def test_arbitrary_real_world_headers():
    assert field_mapper.map_field("applicant name").canonical == "full_name"
    assert field_mapper.map_field("employer").canonical == "current_company"
    assert field_mapper.map_field("tech stack").canonical == "skills"
    assert field_mapper.map_field("yoe").canonical == "years_experience"
