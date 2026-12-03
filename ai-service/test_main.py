# Run from ai-service/:  pip install -r requirements-dev.txt && pytest
import os
from types import SimpleNamespace
from unittest.mock import patch

# main.py refuses to start without a key; tests never call the real API.
os.environ.setdefault("OPENAI_API_KEY", "test-key")

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

client = TestClient(main.app)

WATER_BOTTLE = {
    "product_name": "Spring Water",
    "brands": "AquaBrand",
    "packaging": "Plastic bottle",
}


def fake_ai_reply(text):
    """Build an object shaped like an OpenAI chat completion response."""
    message = SimpleNamespace(content=text)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def analyze(barcode, city, product, ai_text):
    with patch.object(main, "lookup_barcode", return_value=product), \
         patch.object(main.client.chat.completions, "create", return_value=fake_ai_reply(ai_text)):
        response = client.post("/analyze", json={"barcode": barcode, "city": city})
    assert response.status_code == 200
    return response.json()


# --- parse_json ---------------------------------------------------------------

def test_parse_json_plain():
    assert main.parse_json('{"a": 1}') == {"a": 1}


def test_parse_json_strips_code_fences():
    assert main.parse_json('```json\n{"a": 1}\n```') == {"a": 1}


def test_parse_json_rejects_non_json():
    try:
        main.parse_json("Sorry, I can't help with that.")
    except ValueError:
        pass
    else:
        raise AssertionError("Expected parse_json to reject non-JSON input")


# --- find_city_rules ----------------------------------------------------------

def test_find_city_rules_is_case_and_space_insensitive():
    name, rules = main.find_city_rules("  toronto ")
    assert name == "Toronto"
    assert rules["organic"] == "Green Bin"


def test_find_city_rules_unknown_city():
    assert main.find_city_rules("Atlantis") == (None, None)


# --- lookup_barcode -----------------------------------------------------------

def test_lookup_barcode_skips_non_numeric_without_network():
    with patch.object(main.urllib.request, "urlopen") as urlopen:
        assert main.lookup_barcode("abc123") is None
        urlopen.assert_not_called()


# --- /analyze -----------------------------------------------------------------

def test_city_rules_override_ai_category():
    # The AI says Garbage, but Toronto's rules say organic goes in the Green Bin.
    data = analyze(
        "123", "Toronto", WATER_BOTTLE,
        '{"product_type": "Banana", "material": "Organic", "category": "Garbage", "explanation": "x"}',
    )
    assert data["material"] == "organic"
    assert data["category"] == "Green Bin"
    assert data["category_source"] == "Toronto rules"
    assert data["found_in_database"] is True
    assert data["product_name"] == "Spring Water"


def test_same_material_different_city_gives_different_bin():
    data = analyze(
        "123", "Mississauga", WATER_BOTTLE,
        '{"product_type": "Banana", "material": "organic", "category": "Green Bin", "explanation": "x"}',
    )
    assert data["category"] == "Garbage"
    assert data["category_source"] == "Mississauga rules"


def test_unknown_city_falls_back_to_ai_estimate():
    data = analyze(
        "123", "Atlantis", WATER_BOTTLE,
        '{"product_type": "Bottle", "material": "PET plastic", "category": "Recycling", "explanation": "x"}',
    )
    assert data["category"] == "Recycling"
    assert data["category_source"] == "AI estimate"


def test_product_not_in_database_is_flagged():
    data = analyze(
        "999", "Toronto", None,
        '{"product_type": "Unknown", "material": "unknown material", "category": "Garbage", "explanation": "x"}',
    )
    assert data["found_in_database"] is False
    assert data["product_name"] is None
    assert data["category"] == "Garbage"


def test_unparseable_ai_reply_returns_unknown():
    data = analyze("123", "Toronto", WATER_BOTTLE, "I think it's a bottle?")
    assert data["category"] == "Unknown"
    assert data["found_in_database"] is True


def test_ai_error_returns_unknown_instead_of_500():
    with patch.object(main, "lookup_barcode", return_value=None), \
         patch.object(main.client.chat.completions, "create", side_effect=RuntimeError("API down")):
        response = client.post("/analyze", json={"barcode": "123", "city": "Toronto"})
    assert response.status_code == 200
    assert response.json()["category"] == "Unknown"
    assert "API down" in response.json()["explanation"]
