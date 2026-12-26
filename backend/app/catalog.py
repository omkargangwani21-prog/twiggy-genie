from collections import defaultdict
from math import asin, ceil, cos, radians, sin, sqrt

from sqlalchemy import or_, select

from backend.app.constraints import Rules, contains_phrase, dish_terms, minimum, strongest_diet
from backend.app.contract import (
    CommerceError, FindDishes, Menu, MenuDish, MenuPage, Recommendation, Recommendations, Restaurant,
    RestaurantPage, Search, from_paise, to_paise,
)
from backend.app.db import addresses, dishes, profiles, restaurants
from backend.app.web_tables import order_constraints


ALLOWED_DIETS = {
    "veg": {"veg"},
    "jain": {"veg"},
    "eggetarian": {"veg", "egg"},
    "nonveg": {"veg", "egg", "nonveg"},
}


def travel_minutes(restaurant, destination) -> int:
    lat1, lat2 = radians(restaurant["lat"]), radians(destination["lat"])
    delta_lng = radians(restaurant["lng"] - destination["lng"])
    haversine = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin(delta_lng / 2) ** 2
    distance_km = 2 * 6371 * asin(sqrt(min(1, haversine)))
    return ceil(distance_km * 60 / 20)


def eligibility(dish, restaurant, profile) -> tuple[str, str] | None:
    if restaurant["city"] != profile["city"]:
        return "WRONG_CITY", "The restaurant is outside your delivery city."
    if not restaurant["is_open"]:
        return "RESTAURANT_CLOSED", "The restaurant is closed."
    if dish["veg_type"] not in ALLOWED_DIETS[profile["diet"]] or (
        profile["diet"] == "jain" and not dish["jain_friendly"]
    ):
        return "DIET_CONFLICT", "The dish does not fit your diet."
    allergens = set(dish["allergens"])
    if dish["veg_type"] == "egg":
        allergens.add("egg")
    conflicts = allergens.intersection(profile["allergens"])
    if conflicts:
        return "ALLERGEN_CONFLICT", f"The dish contains a listed exclusion: {', '.join(sorted(conflicts))}."
    rules = profile["rules"]
    if rules.requested_city and rules.requested_city != profile["city"]:
        return "DESTINATION_UNCONFIRMED", "Confirm the requested delivery city before choosing food."
    if rules.unresolved:
        return "UNRESOLVED_EXCLUSION", "An exclusion needs clarification before choosing food."
    if rules.cuisine and not contains_phrase(restaurant["cuisine"], rules.cuisine):
        return "CUISINE_CONFLICT", "The restaurant is outside your current cuisine preference."
    if not within_budget(dish["price_paise"], rules.unit_max_paise):
        return "ITEM_BUDGET_EXCEEDED", "The dish exceeds the current per-item limit."
    if any(contains_phrase(dish["name"], term) for term in rules.excluded_dishes):
        return "DISH_EXCLUDED", "The dish matches a current exclusion."
    if ((rules.min_spice is not None and dish["spice_level"] < rules.min_spice)
        or (rules.max_spice is not None and dish["spice_level"] > rules.max_spice)):
        return "SPICE_CONFLICT", "The dish is outside your spice limits."
    return None


def within_budget(price_paise: int, budget: int | None) -> bool:
    return budget is None or price_paise <= budget


def load_customer(connection, user_id: str, *, lock=False):
    profile_query = select(profiles).where(profiles.c.user_id == user_id)
    if lock:
        profile_query = profile_query.with_for_update()
    profile = connection.execute(profile_query).mappings().one_or_none()
    if profile is None:
        raise CommerceError("PROFILE_UNAVAILABLE", "The evaluator profile is no longer available.", "Get a new evaluator token.")
    address = connection.execute(select(addresses).where(addresses.c.user_id == user_id)).mappings().one()
    stored = connection.scalar(select(order_constraints.c.rules).where(order_constraints.c.user_id == user_id))
    rules = Rules.model_validate(stored or {})
    effective = dict(profile, rules=rules, destination=address)
    effective["diet"] = strongest_diet(profile["diet"], rules.diet)
    effective["allergens"] = sorted(set(profile["allergens"]) | set(rules.allergens))
    effective["budget_paise"] = minimum(profile["budget_paise"], rules.budget_paise)
    return effective, address


def get_restaurant(connection, restaurant_id: str):
    venue = connection.execute(select(restaurants).where(restaurants.c.id == restaurant_id)).mappings().one_or_none()
    if venue is None:
        raise CommerceError("RESTAURANT_NOT_FOUND", "Restaurant not found.", "Search the catalogue for a current restaurant ID.")
    return venue


def get_dish(connection, dish_id: str):
    dish = connection.execute(select(dishes).where(dishes.c.id == dish_id)).mappings().one_or_none()
    if dish is None:
        raise CommerceError("DISH_NOT_FOUND", "Dish not found.", "Read the restaurant menu for a current dish ID.")
    return dish


def search_catalog(connection, profile, address, args: Search) -> RestaurantPage:
    if args.city is not None and args.city != profile["city"]:
        raise CommerceError("WRONG_CITY", "The requested city differs from your delivery city.",
                            "Confirm the new destination before searching there.")
    venue_query = select(restaurants).where(restaurants.c.city == profile["city"], restaurants.c.is_open.is_(True))
    if args.cuisine:
        venue_query = venue_query.where(restaurants.c.cuisine.icontains(args.cuisine, autoescape=True))
    if args.min_rating is not None:
        venue_query = venue_query.where(restaurants.c.rating >= args.min_rating)
    venues = list(connection.execute(venue_query).mappings())
    venues_by_id = {venue["id"]: venue for venue in venues}
    travel = {venue["id"]: travel_minutes(venue, address) for venue in venues}
    # Reduce rows transferred. Eligibility below still applies all live restrictions.
    allowed = ALLOWED_DIETS[profile["diet"]]
    dish_query = select(dishes).where(dishes.c.restaurant_id.in_(venues_by_id))
    if args.veg_only or profile["diet"] != "nonveg":
        dish_query = dish_query.where(dishes.c.veg_type.in_(["veg"] if args.veg_only else allowed))
    if profile["diet"] == "jain":
        dish_query = dish_query.where(dishes.c.jain_friendly.is_(True))
    max_price = minimum(to_paise(args.max_price), profile["budget_paise"], profile["rules"].unit_max_paise)
    if max_price is not None:
        dish_query = dish_query.where(dishes.c.price_paise <= max_price)
    eta_limit = minimum(args.max_eta_minutes, profile["rules"].max_eta_minutes)
    matches = defaultdict(list)
    query = (args.query or "").strip().casefold()
    for dish in connection.execute(dish_query).mappings():
        venue = venues_by_id[dish["restaurant_id"]]
        eta = dish["prep_minutes"] + travel[venue["id"]]
        match_priority = 0
        if query:
            terms = {value.casefold() for value in (venue["id"], venue["name"], dish["id"], dish["name"])}
            if not any(query in term for term in terms):
                continue
            match_priority = int(query not in terms)
        if eligibility(dish, venue, profile) or not within_budget(eta, eta_limit):
            continue
        matches[venue["id"]].append((match_priority, eta, dish["price_paise"], dish["id"]))
    ranked = []
    for venue in venues:
        if not matches[venue["id"]]:
            continue
        match, eta, price, dish_id = min(matches[venue["id"]])
        entry = Restaurant(
            restaurant_id=venue["id"], name=venue["name"], city=venue["city"], cuisine=venue["cuisine"],
            rating=venue["rating"], is_open=venue["is_open"], qualifying_price=from_paise(price), eta_minutes=eta,
        )
        ranked.append(((match, eta, price, -venue["rating"], dish_id), entry))
    results = [entry for _, entry in sorted(ranked, key=lambda match: match[0])]
    if args.cursor:
        offset = next((index + 1 for index, venue in enumerate(results) if venue.restaurant_id == args.cursor), None)
        if offset is None:
            raise CommerceError("INVALID_CURSOR", "This search cursor is no longer valid.", "Restart the search without a cursor.")
        results = results[offset:]
    return RestaurantPage(
        restaurants=results[:args.limit],
        next_cursor=results[args.limit - 1].restaurant_id if len(results) > args.limit else None,
    )


def read_menu(connection, profile, address, args: Menu) -> MenuPage:
    venue = get_restaurant(connection, args.restaurant_id)
    if venue["city"] != profile["city"]:
        raise CommerceError("WRONG_CITY", "The restaurant is outside your delivery city.",
                            "Search for a restaurant in your current city.")
    extra_minutes = travel_minutes(venue, address)
    query = select(dishes).where(dishes.c.restaurant_id == args.restaurant_id)
    if term := (args.query or "").strip():
        query = query.where(or_(dishes.c.id == term.upper(), dishes.c.name.icontains(term, autoescape=True)))
    if args.max_price is not None:
        query = query.where(dishes.c.price_paise <= to_paise(args.max_price))
    if args.min_spice is not None:
        query = query.where(dishes.c.spice_level >= args.min_spice)
    if args.max_spice is not None:
        query = query.where(dishes.c.spice_level <= args.max_spice)
    if args.cursor:
        query = query.where(dishes.c.id > args.cursor)
    page_size = 25
    result = []
    for dish in connection.execute(query.order_by(dishes.c.id).limit(page_size + 1)).mappings():
        conflict = eligibility(dish, venue, profile)
        reason = conflict[1] if conflict else None
        if reason is None and not within_budget(dish["price_paise"], profile["budget_paise"]):
            reason = "The dish exceeds your current budget."
        if reason is None and not within_budget(dish["prep_minutes"] + extra_minutes, profile["rules"].max_eta_minutes):
            reason = "The estimated delivery exceeds your current ETA limit."
        result.append(MenuDish(
            dish_id=dish["id"], name=dish["name"], price=from_paise(dish["price_paise"]),
            veg_type=dish["veg_type"], jain_friendly=dish["jain_friendly"], allergens=dish["allergens"],
            spice_level=dish["spice_level"], prep_minutes=dish["prep_minutes"],
            eta_minutes=dish["prep_minutes"] + extra_minutes, eligible=reason is None, reason=reason,
        ))
    return MenuPage(
        restaurant_id=venue["id"], restaurant_name=venue["name"], is_open=venue["is_open"],
        dishes=result[:page_size], next_cursor=result[page_size - 1].dish_id if len(result) > page_size else None,
    )


# Ranking preferences only. The catalogue has no time-specific opening hours.
MEAL_CUISINES = {
    "breakfast": {"South Indian", "Healthy"},
    "lunch": {"North Indian", "Biryani", "Healthy"},
    "snack": {"Street Food", "Desserts"},
    "dinner": {"North Indian", "Chinese", "Seafood", "Biryani"},
    "late": {"Street Food", "South Indian"},
}


def find_dishes(connection, profile, address, args: FindDishes, *, cart_venue, cart_lines) -> Recommendations:
    if args.city is not None and args.city != profile["city"]:
        raise CommerceError("WRONG_CITY", "The requested city differs from your delivery city.",
                            "Confirm the new destination in preferences before searching there.")
    original = None
    if args.swap:
        original = next((line for line in cart_lines if line["line_id"] == args.swap.line_id), None)
        if not original:
            raise CommerceError("CART_LINE_NOT_FOUND", "Choose an item from your bag.", "Refresh your bag.")
        cart_lines = [line for line in cart_lines if line != original]
        args = args.model_copy(update={"quantity": original["quantity"]})
    venues_query = select(restaurants).where(restaurants.c.city == profile["city"], restaurants.c.is_open.is_(True))
    if original:
        venues_query = venues_query.where(restaurants.c.id == cart_venue["id"])
    if args.exclude_restaurant_id:
        venues_query = venues_query.where(restaurants.c.id != args.exclude_restaurant_id)
    if args.restaurant_id:
        venue = get_restaurant(connection, args.restaurant_id)
        if venue["city"] != profile["city"]:
            raise CommerceError("WRONG_CITY", "This restaurant is outside your delivery city.",
                                "Choose another restaurant or change your destination.")
        if not venue["is_open"]:
            raise CommerceError("RESTAURANT_CLOSED", "This restaurant is closed.", "Choose an open restaurant.")
        venues_query = venues_query.where(restaurants.c.id == args.restaurant_id)
    if args.cuisine:
        venues_query = venues_query.where(restaurants.c.cuisine.icontains(args.cuisine, autoescape=True))
    venues = {row["id"]: row for row in connection.execute(venues_query).mappings()}
    travel = {key: travel_minutes(venue, address) for key, venue in venues.items()}
    dish_query = select(dishes).where(dishes.c.restaurant_id.in_(venues))
    unit_cap = to_paise(args.max_price)
    budget, eta_cap = profile["budget_paise"], profile["rules"].max_eta_minutes
    current = sum(line["price_paise"] * line["quantity"] for line in cart_lines)
    current_prep = max((line["prep_minutes"] for line in cart_lines), default=0)
    matches, budget_gaps, eta_gaps = [], [], []
    term = (args.query or "").strip()
    listing_found = False
    for dish in connection.execute(dish_query).mappings():
        if original:
            if dish["id"] == original["id"] or any(dish["id"] == line["id"] for line in cart_lines):
                continue
            if args.swap.prefer == "similar":
                if (dish["veg_type"] != original["veg_type"] or dish["name"] == original["name"]
                        or not dish_terms(dish["name"]).intersection(dish_terms(original["name"]))):
                    continue
            elif not {
                "cheaper": dish["price_paise"] < original["price_paise"],
                "milder": dish["spice_level"] < original["spice_level"],
                "spicier": dish["spice_level"] > original["spice_level"],
                "faster": max(current_prep, dish["prep_minutes"]) < original["prep_minutes"],
            }[args.swap.prefer]:
                continue
        if args.exclude_name and contains_phrase(dish["name"], args.exclude_name):
            continue
        if term and term.casefold() != dish["id"].casefold() and not contains_phrase(dish["name"], term):
            continue
        listing_found = True
        venue = venues[dish["restaurant_id"]]
        if eligibility(dish, venue, profile) or not within_budget(dish["price_paise"], unit_cap):
            continue
        same_cart = cart_venue is not None and cart_venue["id"] == venue["id"]
        line_total = dish["price_paise"] * args.quantity
        total = line_total + (current if same_cart else 0)
        prep = max(dish["prep_minutes"], current_prep) if same_cart else dish["prep_minutes"]
        eta = prep + travel[venue["id"]]
        fits_budget, fits_eta = within_budget(total, budget), within_budget(eta, eta_cap)
        if not fits_budget and fits_eta:
            budget_gaps.append((total - budget, total))
        if fits_budget and not fits_eta:
            eta_gaps.append(eta - eta_cap)
        if fits_budget and fits_eta:
            exact = term.casefold() not in {dish["name"].casefold(), dish["id"].casefold()}
            fallback = bool(args.meal and venue["cuisine"] not in MEAL_CUISINES[args.meal])
            matches.append((((exact, fallback), eta, total, -dish["rating"], dish["id"]), dish, venue, line_total))
    matches.sort(key=lambda match: match[0])
    gap, closest_total = min(budget_gaps, default=(None, None)) if not matches else (None, None)
    empty_reason = None
    if not matches and not budget_gaps and not eta_gaps and not original:
        # Report only the scope searched. Do not imply that an ingredient is safe
        # or disclose which unreturned listings conflict with a user's profile.
        if rules_cuisine := profile["rules"].cuisine:
            if not any(contains_phrase(v["cuisine"], rules_cuisine) for v in venues.values()):
                empty_reason = "no_open_cuisine"
        if not empty_reason:
            empty_reason = "no_listing" if term and not listing_found else "filters"
    return Recommendations(
        empty_reason=empty_reason,
        dishes=[Recommendation(
            dish_id=dish["id"], name=dish["name"], price=from_paise(dish["price_paise"]), veg_type=dish["veg_type"],
            jain_friendly=dish["jain_friendly"], allergens=dish["allergens"], spice_level=dish["spice_level"],
            prep_minutes=dish["prep_minutes"], eta_minutes=rank[1], eligible=True, reason=None,
            restaurant_id=venue["id"], restaurant_name=venue["name"], quantity=args.quantity, total=from_paise(total),
            rating=dish["rating"],
        ) for rank, dish, venue, total in matches[:5]],
        match_count=len(matches), closest_total=from_paise(closest_total), budget_increase=from_paise(gap),
        extra_eta_minutes=min(eta_gaps, default=None) if not matches else None,
    )
