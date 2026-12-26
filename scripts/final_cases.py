"""Nonofficial comparison. Customer turns only. No profile is used for training."""
from scripts.blind import step


def cases():
    groups = []

    def register(city, group, *steps):
        groups.append(dict(id=f"F{len(groups)+1:02}", group=group,
                           profile=dict(city=city, diet="veg", allergens=[]),
                           text=steps[0]["text"], followups=[s["text"] for s in steps[1:]],
                           expect={"hinglish": group == "hinglish"}, steps=list(steps)))

    for city, query, term in [
        ("Pune", "Feeling hungry for kadai paneer at dinner", "kadai paneer"),
        ("Mumbai", "Find some idli sambar for breakfast", "idli sambar"),
        ("Delhi", "Where can I get bhel puri this afternoon?", "bhel puri"),
        ("Chennai", "Can I see the veg dum biryani options for today?", "veg dum biryani"),
        ("Bengaluru", "I am looking for fruit custard tonight", "fruit custard"),
    ]:
        register(city, "lookup", step(query, "search", name=term, slots={"dish": term}))
    for query, term in [
        ("Pune mein paneer 328 se kam chahiye", "paneer"),
        ("Abhi jeera rice mil sakta hai?", "jeera rice"),
        ("Mujhe chole bhature ke options dikhao", "chole bhature"),
        ("Kadai paneer milega lunch mein?", "kadai paneer"),
        ("400 ke andar paneer butter masala batao", "paneer butter masala"),
    ]:
        cap = 32799 if "328" in query else 40000 if "400" in query else None
        register("Pune", "hinglish", step(query, "search", name=term, slots={"dish": term},
                                            **({"budget": cap} if cap else {})))
    for i, (dish, new, change, qty) in enumerate([
        ("D1001", "D1005", "Actually make that two plates", 2),
        ("D1003", "D1007", "Isko chaar kar do", 4),
        ("D1005", "D1001", "Set the quantity to three servings", 3),
        ("D1007", "D1003", "Just make it two", 2),
        ("D0051", "D0055", "Bas teen plates rakho", 3),
    ]):
        city = "Delhi" if i == 4 else "Pune"
        start = step(f"Put {dish} into my basket please", "add", [(dish, 1)], slots={"dish": dish})
        register(city, "context", start, step(change, "set_quantity", [(dish, qty)], slots={"quantity": qty}))
        register(city, "replace", start, step(f"Please substitute {new} for {dish}", "replace",
                                               [(new, 1)], slots={"target": dish, "dish": new}))
    for query in ["Perhaps the third dish", "I think the first or the second", "Add D1001 or D1005 please",
                  "Make it four, no two", "Put that one into my bag"]:
        register("Pune", "ambiguity", step(query, "clarify"))
    for city, dish, allergy, cap in [
        ("Pune", "D1003", "dairy", 420), ("Pune", "D1007", "gluten", 330),
        ("Delhi", "D0051", "soy", 395), ("Delhi", "D0055", "soy", 397),
        ("Mumbai", "D0031", "peanut", 385),
    ]:
        register(city, "constraints", step(f"Check {dish} under Rs {cap}, without {allergy}", "search",
                                           blocked=dish, allergies=[allergy], budget=cap*100-1,
                                           slots={"dish": dish}))
    return groups
