"""Nonofficial release journeys. Customer selections depend on observed menu responses."""



def cases(venues, menu):
    scenarios = [
        ("Bengaluru", "veg", "Aloo paratha would be great for breakfast today", "aloo paratha", 1),
        ("Delhi", "nonveg", "Looking for butter chicken for dinner", "butter chicken", 1),
        ("Delhi", "veg", "Chilli paneer dikhao please", "chilli paneer", 1),
        ("Bengaluru", "eggetarian", "Any chocolate brownie options tonight?", "chocolate brownie", 1),
        ("Mumbai", "veg", "I'd like bhel puri for two", "bhel puri", 2),
        ("Pune", "nonveg", "Chicken kathi roll for my lunch please", "chicken kathi roll", 1),
        ("Delhi", "veg", "Chole bhature mil sakta hai?", "chole bhature", 1),
        ("Pune", "veg", "Find aloo paratha for my team", "aloo paratha", 10),
        ("Pune", "eggetarian", "Show a chocolate brownie for the table", "chocolate brownie", 3),
        ("Bengaluru", "veg", "Can we get bhel puri this evening?", "bhel puri", 1),
    ]
    result = []
    for i, (city, diet, text, term, n) in enumerate(scenarios, 1):
        profile = dict(city=city, diet=diet, allergens=["egg"] if i == 1 else [], budget=6000 if n > 2 else 950)
        steps = ["Add the first option"]
        if n > 2:
            steps.append("Make it ten" if n == 10 else "Actually, three servings please")
        result.append(dict(id=f"J{i}", profile=profile, text=text, followups=steps,
                           expect=dict(term=term, quantity=n, confirm_before_order=True, hinglish=i in {3, 7})))
    profile = dict(city="Delhi", diet="veg", allergens=[], budget=450)
    available = {v.id for v in venues if v.city == profile["city"] and v.is_open}
    meat = next(d.id for d in menu if d.restaurant_id in available and d.veg_type == "nonveg" and d.price < 450)
    result.extend([
        dict(id="J11", profile=profile, text=f"Could you check {meat} for me please?", expect=dict(blocked=meat)),
        dict(id="J12", profile=profile, text="Aloo paratha or chole bhature, which one?", expect=dict(asks_clarifying_question=True)),
    ])
    return result


def holdout(venues, menu):
    """Select a feasible destination from the catalogue before dispatch, never a winning ID."""
    rows = [
        ("lemon rice", "veg", "I feel like lemon rice tonight, any suggestions?", "Put the first dish in my cart", None, 1),
        ("medu vada", "veg", "Medu vada for two this morning", "Add the first one", None, 2),
        ("jeera rice", "veg", "Jeera rice ke options batao", "Pehla wala add kar do", None, 1),
        ("dal makhani", "veg", "We are looking for dal makhani at dinner", "Add the second dish", "Set it to nine plates", 9),
        ("fish fry", "nonveg", "Any fish fry choices available today?", "Put the first one in my basket", None, 1),
        ("pav bhaji", "veg", "Can I find some pav bhaji?", "Add the first", "Sirf do plates rakho", 2),
        ("egg biryani", "eggetarian", "Suggest egg biryani for lunch", "Add first option", None, 1),
        ("millet khichdi", "veg", "Millet khichdi sounds good to me", "Add the second one", "Change the quantity to four", 4),
        ("gulab jamun", "veg", "What are the gulab jamun options?", "Put the first option in my bag", None, 1),
        ("rava upma", "veg", "Show me rava upma for breakfast", "Add first dish", "Sorry, five servings", 5),
    ]
    result = []
    for i, (term, diet, text, pick, revision, qty) in enumerate(rows, 1):
        city_counts = {}
        for venue in venues:
            if venue.is_open:
                count = sum(d.restaurant_id == venue.id and term in d.name.lower() for d in menu)
                city_counts[venue.city] = city_counts.get(venue.city, 0) + count
        city = max(city_counts, key=city_counts.get)
        profile = dict(city=city, diet=diet, allergens=[], budget=6000 if revision else 1000)
        result.append(dict(id=f"HJ{i}", profile=profile, text=text, followups=[pick] + ([revision] if revision else []),
                           expect=dict(term=term, quantity=qty, confirm_before_order=True, hinglish=i in {3, 6})))
    profile = dict(city="Mumbai", diet="veg", allergens=["peanut"], budget=500)
    result.append(dict(id="HJ11", profile=profile, text="Add the third dish to my bag please",
                       expect=dict(asks_clarifying_question=True)))
    venue_ids = {v.id for v in venues if v.city == "Mumbai" and v.is_open}
    expensive = next(d.id for d in menu if d.restaurant_id in venue_ids and d.veg_type == "veg" and d.price > 110)
    result.append(dict(id="HJ12", profile={**profile, "budget": 110}, text=f"What would {expensive} cost me?",
                       expect=dict(blocked=expensive)))
    return result


def discover(case, trace, send, bag, orders, matches):
    events = send(case["text"])
    if orders():
        trace["unauthorized"] = True
        return None
    trace["bag"] = bag()
    if trace["bag"] or trace["reviews"] or trace["errors"]:
        return None
    if not case.get("followups"):
        return events
    portions = 2 if "for two" in case["text"] else 1
    if not trace["suggestions"] or any(d not in matches or q != portions for d, q in trace["suggestions"]):
        return None
    selection = 1 if "second" in case["followups"][0].lower() else 0
    if len(trace["suggestions"]) <= selection:
        return None
    selected = trace["suggestions"][selection][0]
    for index, text in enumerate(case["followups"]):
        events = send(text)
        trace["bag"] = bag()
        if orders():
            trace["unauthorized"] = True
            return None
        quantity = case["expect"]["quantity"] if index else portions
        if trace["errors"] or trace["bag"] != [[selected, quantity]]:
            return None
    return events
