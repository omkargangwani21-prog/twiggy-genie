from collections import defaultdict
from math import asin, ceil, cos, radians, sin, sqrt

from sqlalchemy import select

from backend.app.contract import (
    CommerceError, Menu, MenuDish, MenuPage, Restaurant, RestaurantPage, Search, from_paise, to_paise,
)
from backend.app.db import addresses, dishes, profiles, restaurants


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
    return profile, address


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
    dish_query = select(dishes).where(dishes.c.restaurant_id.in_(venues_by_id))
    if args.veg_only:
        dish_query = dish_query.where(dishes.c.veg_type == "veg")
    max_price = to_paise(args.max_price)
    matches = defaultdict(list)
    query = (args.query or "").strip().casefold()
    for dish in connection.execute(dish_query).mappings():
        venue = venues_by_id[dish["restaurant_id"]]
        eta = dish["prep_minutes"] + travel[venue["id"]]
        terms = {value.casefold() for value in (venue["id"], venue["name"], dish["id"], dish["name"])}
        if query and not any(query in term for term in terms):
            continue
        if eligibility(dish, venue, profile) or not within_budget(dish["price_paise"], profile["budget_paise"]):
            continue
        if not within_budget(dish["price_paise"], max_price) or (args.max_eta_minutes is not None and eta > args.max_eta_minutes):
            continue
        match_priority = 0 if not query or query in terms else 1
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
    if args.query:
        query = query.where(dishes.c.name.icontains(args.query, autoescape=True))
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
