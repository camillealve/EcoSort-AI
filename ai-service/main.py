# ai-service/main.py
from fastapi import FastAPI
from pydantic import BaseModel
import openai
import os
import json
import urllib.request
import urllib.error

from dotenv import load_dotenv

# Read OPENAI_API_KEY from ai-service/.env if present (a real env var wins).
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

# Make sure your OpenAI API key is set in environment
api_key = os.getenv("OPENAI_API_KEY")

if not api_key:
    raise ValueError("OpenAI API key not found! Set OPENAI_API_KEY environment variable.")

client = openai.OpenAI(api_key=api_key)

app = FastAPI()

# City disposal rules: { city: { material: bin } }
RULES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rules.json")
with open(RULES_PATH) as f:
    RULES = json.load(f)

UNKNOWN_MATERIAL = "unknown material"

# Open*Facts databases, tried in order. Food first, then general household products,
# then cosmetics/toiletries. They all share the same API shape.
PRODUCT_DATABASES = [
    "https://world.openfoodfacts.org",
    "https://world.openproductsfacts.org",
    "https://world.openbeautyfacts.org",
]
LOOKUP_FIELDS = "product_name,brands,categories,packaging,packaging_materials_tags,packagings"
LOOKUP_TIMEOUT_SECONDS = 5


class ProductRequest(BaseModel):
    barcode: str
    city: str


def lookup_barcode(barcode):
    """Return product info from the Open*Facts databases, or None if not found."""
    if not barcode.isdigit():
        return None

    for base_url in PRODUCT_DATABASES:
        url = f"{base_url}/api/v2/product/{barcode}.json?fields={LOOKUP_FIELDS}"
        req = urllib.request.Request(url, headers={"User-Agent": "barcode-disposal-lookup/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=LOOKUP_TIMEOUT_SECONDS) as resp:
                payload = json.load(resp)
        except (urllib.error.URLError, TimeoutError, ValueError):
            continue

        if payload.get("status") == 1 and payload.get("product"):
            product = payload["product"]
            if product.get("product_name"):
                return product
    return None


def find_city_rules(city):
    """Case-insensitive match of a city name against rules.json. Returns (name, rules) or (None, None)."""
    for name, rules in RULES.items():
        if name.lower() == city.strip().lower():
            return name, rules
    return None, None


def describe_product(product):
    """Turn an Open*Facts product record into plain text for the prompt."""
    lines = [f"Name: {product.get('product_name')}"]
    if product.get("brands"):
        lines.append(f"Brand: {product['brands']}")
    if product.get("categories"):
        lines.append(f"Categories: {product['categories']}")
    if product.get("packaging"):
        lines.append(f"Packaging: {product['packaging']}")
    if product.get("packaging_materials_tags"):
        lines.append(f"Packaging materials: {', '.join(product['packaging_materials_tags'])}")
    for part in product.get("packagings") or []:
        details = ", ".join(f"{k}: {v}" for k, v in part.items() if isinstance(v, str))
        if details:
            lines.append(f"Packaging part: {details}")
    return "\n".join(lines)


def build_prompt(barcode, city, product, materials):
    if product:
        product_section = (
            "The product was found in a product database:\n"
            f"{describe_product(product)}\n"
        )
    else:
        product_section = (
            f"Barcode: {barcode}\n"
            "The product was NOT found in any product database. Do not guess a specific "
            "product from the barcode digits; if you cannot tell what it is, say so.\n"
        )

    if materials:
        material_instruction = (
            "For \"material\", choose the single best match for the item being thrown away "
            f"(usually the packaging) from this list: {json.dumps(materials)}. "
            f"Use \"{UNKNOWN_MATERIAL}\" if you cannot tell what it is made of, or \"other\" "
            "if you can tell but it matches nothing in the list.\n"
        )
    else:
        material_instruction = "For \"material\", name the main material of the item being thrown away.\n"

    return (
        "You help people dispose of household products correctly.\n"
        f"City: {city}\n"
        f"{product_section}\n"
        f"{material_instruction}"
        "Also give the product type, the disposal category you would recommend for this city "
        "(e.g., Recycling, Green Bin, Garbage), and a short disposal explanation "
        "(e.g., rinse it, remove the cap).\n"
        "Return ONLY valid JSON with keys: product_type, material, category, explanation."
    )


def parse_json(text):
    """Parse the model's reply, tolerating ```json code fences."""
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    return json.loads(text)


def unknown_response(explanation, product=None):
    return {
        "product_type": "Unknown item",
        "product_name": product.get("product_name") if product else None,
        "material": "Unknown",
        "category": "Unknown",
        "category_source": None,
        "found_in_database": product is not None,
        "explanation": explanation,
    }


@app.post("/analyze")
def analyze(request: ProductRequest):
    barcode = request.barcode.strip()
    city = request.city

    product = lookup_barcode(barcode)
    city_name, city_rules = find_city_rules(city)
    materials = list(city_rules.keys()) if city_rules else []

    prompt = build_prompt(barcode, city, product, materials)

    try:
        response = client.chat.completions.create(
            model="gpt-4",
            messages=[{"role": "user", "content": prompt}],
            temperature=0
        )
        text = response.choices[0].message.content
    except Exception as e:
        return unknown_response(f"Error querying AI: {str(e)}", product)

    try:
        data = parse_json(text)
    except json.JSONDecodeError:
        return unknown_response(f"AI could not parse product info for barcode {barcode}.", product)

    material = str(data.get("material", "")).strip()

    # The city's rules decide the bin when they cover this material;
    # otherwise fall back to the AI's own recommendation.
    matched_material = next((m for m in materials if m.lower() == material.lower()), None)
    if city_rules and matched_material:
        data["material"] = matched_material
        data["category"] = city_rules[matched_material]
        data["category_source"] = f"{city_name} rules"
    else:
        data["category_source"] = "AI estimate"

    data["product_name"] = product.get("product_name") if product else None
    data["found_in_database"] = product is not None
    return data
