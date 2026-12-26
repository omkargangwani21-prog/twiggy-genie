import re
from decimal import Decimal
from typing import Annotated, Literal, get_args

from pydantic import Field

from backend.app.contract import Allergen, City, Diet, Quantity, Rupees, SearchText, Spice, StrictModel, normalize_allergen, to_paise


class Rules(StrictModel):
    allergens: list[Allergen] = Field(default_factory=list, max_length=7)
    excluded_dishes: list[SearchText] = Field(default_factory=list, max_length=20)
    unresolved: bool = False
    diet: Diet | None = None
    requested_city: City | None = None
    cuisine: SearchText | None = None
    budget_paise: Annotated[int, Field(ge=-1, le=99_999_900)] | None = None
    unit_max_paise: Annotated[int, Field(ge=-1, le=99_999_900)] | None = None
    min_spice: Spice | None = None
    max_spice: Spice | None = None
    max_eta_minutes: Annotated[int, Field(ge=1, le=300)] | None = None


class Intent(StrictModel):
    action: Literal["search", "add", "view_cart", "set_quantity", "remove", "replace", "preview", "stop", "clarify"]
    dish: SearchText | None = None
    target: SearchText | None = None
    cuisine: SearchText | None = None
    city: City | None = None
    quantity: Quantity | None = None
    price_limit: Rupees | None = None
    price_scope: Literal["total", "each", "unclear"] = "unclear"
    price_exclusive: bool = False
    diet: Diet | None = None
    allergens: list[Allergen] = Field(default_factory=list, max_length=7)
    excluded_dishes: list[SearchText] = Field(default_factory=list, max_length=12)
    unknown_allergy: bool = False
    min_spice: Spice | None = None
    max_spice: Spice | None = None
    max_eta_minutes: Annotated[int, Field(ge=1, le=300)] | None = None


# Order from least to most restrictive. Jain further narrows vegetarian food.
DIETS = ("nonveg", "eggetarian", "veg", "jain")
CITIES = {city.casefold(): city for city in get_args(City)}
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
                "ek": 1, "do": 2, "teen": 3, "chaar": 4, "paanch": 5}
QUANTITY_PATTERN = r"\b(\d+|" + "|".join(NUMBER_WORDS) + r")\b"
LIMIT = re.compile(r"\b(under|below|less than|up to|at most|within|budget is)\s*(?:₹|rs\.?\s*)?\s*(\d{1,6}(?:\.\d{1,2})?)(?!\d|\.\d)")
EXCLUSION = re.compile(r"\b(?:no|without|avoid|exclude|allergic\s+to|(?:cannot|can['’]t)\s+(?:have|eat))\s+([a-z][a-z _-]{0,80})")


def minimum(*values):
    available = [value for value in values if value is not None]
    return min(available, default=None)


def strongest_diet(*values):
    return max((value for value in values if value is not None), key=DIETS.index, default=None)


def dish_terms(text):
    """Catalogue words that indicate a dish family or named ingredient."""
    return set(re.findall(r"\b[a-z]+\b", text.casefold())) & {
        "paneer", "chicken", "mutton", "mushroom", "potato", "corn", "tofu",
        "fish", "prawn", "rice", "dosa", "biryani", "noodles", "paratha",
    }


def contains_phrase(value, phrase):
    return bool(re.search(r"(?<!\w)" + re.escape(phrase.casefold()) + r"(?!\w)", value.casefold()))


def stop_requested(text):
    return bool(re.fullmatch(r"\s*(?:nahi\s+ruk(?:o)?|stop|never mind|nevermind|wait|do not order|don't order)[.!\s]*", text.casefold()))


def city_from_text(text):
    return next((city for term, city in CITIES.items() if contains_phrase(text, term)), None)


# Capture the same amount slot as LIMIT, but only for explicit currency.
SUFFIX_LIMIT = re.compile(
    r"(?<![\w.,])((?:₹|rs\.?)\s*|(?=\d+(?:\.\d{1,2})?\s*rupees?\b))"
    r"(\d{1,6}(?:\.\d{1,2})?)\s*(?:rupees?\s+)?(?:or less|or below|max(?:imum)?|tak)\b"
)


HINDI_LIMIT = re.compile(
    r"(?<![\w.,])((?:₹|rs\.?)?\s*)(\d{1,6}(?:\.\d{1,2})?)\s*(?:rupees?\s+)?"
    r"(ke andar|se kam|se (?:zyada|jyada) nahi|tak)\b"
)


def exclusive_limit(match):
    return match[1] in {"under", "below", "less than"} or (
        match.re is HINDI_LIMIT and match[3] == "se kam"
    )


NAMED_BUDGET = re.compile(
    r"(?<![\w.,])((?:₹|rs\.?)?\s*)(\d{1,6}(?:\.\d{1,2})?)(?:[ -]rupees?|[ -]inr)?\s+(?:total )?budget\b"
)


def monetary_limit(text):
    for match in LIMIT.finditer(text):
        if not re.match(r"\s*(?:min(?:ute)?s?|hours?)\b", text[match.end():]):
            return match
    return SUFFIX_LIMIT.search(text) or HINDI_LIMIT.search(text) or NAMED_BUDGET.search(text)


def safety_rules(text):
    clean = text.casefold()
    # Names and Jain tags cannot certify individual ingredient exclusions.
    clean = re.sub(r"\bbina\b", "without", clean)
    clean = re.sub(r"\baur\b", "and", clean)
    known_tags = set(get_args(Allergen))
    tags, excluded, unresolved = set(), set(), False
    for match in re.finditer(r"\b(tree[ -]nuts?|[a-z]+)[ -]free\b", clean):
        tag = normalize_allergen(match[1])
        if tag in known_tags:
            tags.add(tag)
        elif match[1] not in {"delivery", "get", "for", "is", "a"}:
            unresolved = True
    # Handle noun-first allergy declarations too. A second, unknown allergen
    # must remain unresolved even when another recognized tag was supplied.
    noun = r"(?:tree[ -]nuts?|[a-z]+)"
    joiner = r"(?:,\s*(?:and )?| (?:and|or) |/)"
    for declaration in re.finditer(rf"\b({noun}(?:{joiner}{noun})*) allerg(?:y|ies)\b", clean):
        for part in re.split(joiner, declaration[1]):
            tag = normalize_allergen(part)
            if tag in known_tags:
                tags.add(tag)
            else:
                unresolved = True
    for match in EXCLUSION.finditer(clean):
        for part in re.split(r"\b(?:and|or)\b", match.group(1)):
            term = re.split(r"\b(?:please|under|for|in|from|today|thanks|but)\b", part, maxsplit=1)[0].strip()
            if not term or term in {"thanks", "spice", "spicy", "heat"}:
                continue
            if re.search(r"\b(?:onions?|garlic|pya+[zj]|lehsun|lahsun)\b", term):
                unresolved = True
                continue
            normalized = normalize_allergen(term)
            if normalized in known_tags:
                tags.add(normalized)
            elif match.group(0).startswith(("allergic", "can")) or term in {"sesame", "mustard", "fish", "nuts", "legumes"}:
                unresolved = True
            else:
                excluded.add(term)
    if re.search(r"\ballerg(?:y|ies|ic)\b", clean) and not tags:
        unresolved = True
    cap = monetary_limit(clean)
    deadlines = []
    for match in LIMIT.finditer(clean):
        unit = re.match(r"\s*(min(?:ute)?s?|hours?)\b", clean[match.end():])
        if unit:
            minutes = Decimal(match[2]) * (60 if unit[1].startswith("hour") else 1)
            strict = match[1] in {"under", "below", "less than"}
            deadlines.append(int(minutes) - int(strict and minutes == int(minutes)))
    for value in re.findall(r"\b(?:arrive[s]?|delivered|deliver|delivery) (?:in|within) (\d{1,3}) min(?:ute)?s?\b", clean):
        deadlines.append(int(value))
    deadline = min(deadlines, default=None)
    if deadline is not None and deadline < 1:
        unresolved = True
    budget = None
    if cap:
        value = Decimal(cap.group(2))
        if value <= 999_999:
            budget = to_paise(value) - exclusive_limit(cap)
    diet = None
    if contains_phrase(clean, "jain"):
        diet = "jain"
    elif (contains_phrase(clean, "vegetarian") or contains_phrase(clean, "veg")) and not re.search(
        r"\bnon[ -]veg(?:etarian)?\b", clean,
    ):
        diet = "veg"
    elif contains_phrase(clean, "eggetarian"):
        diet = "eggetarian"
    no_heat = bool(re.search(r"\b(?:no spice|no heat|not spicy|zero spice|non[ -]?spicy|no spicy|avoid spicy)\b", clean))
    # Keep explicit heat preferences even when the extractor treats them as a dish name.
    mild = bool(re.search(r"\b(?:mildly|less|lightly|not too|not very|slightly|kam) (?:spicy|teekha|tikha)\b", clean))
    spicy = not (mild or no_heat) and bool(re.search(r"\b(?:spicy|teekha|tikha)\b", clean))
    per_item = bool(re.search(r"\b(?:each|per dish|per item|per person)\b", clean))
    return Rules(allergens=sorted(tags), excluded_dishes=sorted(excluded)[:20], unresolved=unresolved,
                 max_eta_minutes=deadline if deadline and 1 <= deadline <= 300 else None,
                 requested_city=city_from_text(text), budget_paise=None if per_item else budget,
                 unit_max_paise=budget if per_item else None, diet=diet,
                 min_spice=3 if spicy else None, max_spice=0 if no_heat else 2 if mild else None)


def intent_rules(intent, message):
    cap = to_paise(intent.price_limit) - intent.price_exclusive if intent.price_limit is not None else None
    return Rules(
        allergens=intent.allergens, excluded_dishes=intent.excluded_dishes, unresolved=intent.unknown_allergy,
        diet=intent.diet, requested_city=city_from_text(message),
        cuisine=intent.cuisine if intent.cuisine and (
            contains_phrase(message, intent.cuisine) or
            (intent.cuisine.endswith("s") and len(intent.cuisine) > 2 and contains_phrase(message, intent.cuisine[:-1]))
        ) else None,
        budget_paise=cap if intent.price_scope == "total" else None,
        unit_max_paise=cap if intent.price_scope == "each" else None,
        min_spice=intent.min_spice, max_spice=intent.max_spice,
        max_eta_minutes=intent.max_eta_minutes,
    )


def merge_rules(previous, incoming):
    names = sorted(set(previous.excluded_dishes) | {name.casefold().strip() for name in incoming.excluded_dishes if name.strip()})
    min_values = [value for value in (previous.min_spice, incoming.min_spice) if value is not None]
    return Rules(
        allergens=sorted(set(previous.allergens) | set(incoming.allergens)),
        excluded_dishes=names[:20], unresolved=previous.unresolved or incoming.unresolved or len(names) > 20,
        diet=strongest_diet(previous.diet, incoming.diet),
        requested_city=incoming.requested_city or previous.requested_city,
        cuisine=incoming.cuisine or previous.cuisine,
        budget_paise=minimum(previous.budget_paise, incoming.budget_paise),
        unit_max_paise=minimum(previous.unit_max_paise, incoming.unit_max_paise),
        min_spice=max(min_values, default=None), max_spice=minimum(previous.max_spice, incoming.max_spice),
        max_eta_minutes=minimum(previous.max_eta_minutes, incoming.max_eta_minutes),
    )
