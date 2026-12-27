"""Turn-local evidence. No catalogue assumptions or checkout authority."""
import re
from decimal import Decimal

from backend.app.constraints import Intent, LIMIT, NUMBER_WORDS, SUFFIX_LIMIT, contains_phrase, dish_terms, exclusive_limit, monetary_limit, safety_rules
from backend.app.contract import normalize_allergen

ID = r"d[0-9]{4}"
COUNT = r"(?:[0-9]+|" + "|".join(NUMBER_WORDS) + ")"
BAG = r"(?:(?:the|my) )?(?:bag|basket|cart)"
REFERENCE = r"(?:it|this|that|this one|that one|the (?:one|dish) you (?:just )?(?:showed(?: me)?|recommended))"
CORRECTION_PREFIX = r"(?:(?:actually|sorry|no),? |(?:haan|yes),? (?:but|lekin) )?"
CORRECTION = (
    rf"{CORRECTION_PREFIX}(?:just )?(?:(?:(?:make|set|change) (?:it|this|that|the quantity) (?:to )?|(?:the )?quantity should be )"
    rf"({COUNT})(?: (?:portions?|servings?|plates?))?|(?:(?:quantity|isko|ise|usko) )?({COUNT}) kar (?:do|dena))"
)


def count(word):
    return int(word) if word.isdigit() else NUMBER_WORDS[word]


def evidence(message, shown, shown_quantity=1, *, single_cart_id=None):
    text = " ".join(message.casefold().split()).rstrip(".!?").removeprefix("please ").removesuffix(" please").rstrip(",")
    # A standalone heat preference is sufficient for read-only discovery.
    heat = re.fullmatch(
        r"(?:(?:(?:can|could|would) you )?(?:show me|find|suggest|recommend) |"
        r"(?:can|could|may) i (?:see|browse) )?(?:(?:only|something|anything) )?"
        r"(mild|spicy|teekha|tikha)(?: (?:food|dishes|options|meals|snacks))?(?: only)?", text,
    )
    if heat:
        mild = heat[1] == "mild"
        return {"action": "search", "dish": None, "target": None, "quantity": 1,
                "max_spice": 1 if mild else None, "min_spice": None if mild else 3}
    ids = re.findall(rf"\b{ID}\b", text)
    reverse = re.fullmatch(rf"(?:(?:can|could|would) you )?(?:please )?put ({ID}) in place of ({ID})", text)
    if reverse and reverse[1] != reverse[2]:
        return {"action": "replace", "target": reverse[2].upper(), "dish": reverse[1].upper()}
    entity = rf"(?:{ID}|[a-z][a-z -]{{0,68}})"
    swap = re.fullmatch(rf"(?:(?:can|could|would) you )?(?:please )?(replace|swap|substitute) ({entity}) (with|for) ({entity})", text)
    if swap:
        verb, old, link, new = swap.groups()
        if verb == "substitute" and link == "for":
            old, new = new, old
        if old == new or re.search(r"\b(?:with|for|and|or|then|instead|please)\b", old + " " + new):
            return {"action": "clarify"}
        return {"action": "replace", "target": old.upper() if re.fullmatch(ID, old) else old,
                "dish": new.upper() if re.fullmatch(ID, new) else new}
    if len(ids) > 1 or re.match(r"(replace|swap|substitute)\b", text):
        return {"action": "clarify"}
    # Do not let an uncertain selection become a confident model-directed cart edit.
    if (re.match(r"(?:maybe|perhaps|possibly|either|not sure|i think)\b", text)
            or re.search(r"\b(?:first|second|third|fourth|fifth)\b.*\b(?:or|ya)\b", text)
            or re.fullmatch(rf"(?:make it |change it to )?{COUNT},? (?:no|sorry|actually|or|ya),? {COUNT}", text)):
        return {"action": "clarify"}
    # A complete retrospective count refers to a single cart line. Never infer a
    # particular line from the model's target or interpret a question as consent.
    retrospective = re.fullmatch(
        rf"(?:(?:nahi|arre)(?: yaar)?,? )?(?:total |bas )?({COUNT}) (?:karna tha|chahiye the|rakhne the)", text,
    )
    if retrospective:
        n = count(retrospective[1])
        if not single_cart_id or shown and shown != [single_cart_id] or not 1 <= n <= 99:
            return {"action": "clarify"}
        return {"action": "set_quantity", "quantity": n, "target": None, "dish": None}
    switch = re.fullmatch(rf"(?:switch|swap|replace|change) (?:that|it|this) (?:to|with|for) ({ID})(?: instead)?", text)
    if switch:
        if not single_cart_id or shown and shown != [single_cart_id] or switch[1].upper() == single_cart_id:
            return {"action": "clarify"}
        return {"action": "replace", "target": None, "dish": switch[1].upper()}
    correction = re.fullmatch(CORRECTION, text)
    if not correction:
        correction = re.fullmatch(
            rf"(?:actually[, ]+|wait[, ]+)?(?:i meant|i mean|make (?:it|that|this)) "
            rf"(?:({COUNT}) of (?:those|these|them)|(?:a |one )?pair(?: of (?:those|these|them))?)", text,
        )
        if correction:
            n = count(correction[1]) if correction[1] else 2
            if not 1 <= n <= 99:
                return {"action": "clarify"}
            # A single displayed item already in the single-line cart has one referent.
            ambiguous = shown and shown != [single_cart_id]
            return {"action": "clarify" if ambiguous else "set_quantity", "quantity": n,
                    "target": None, "dish": None}
    if not correction:
        correction = re.fullmatch(
            rf"(?:wait[, ]+)?(?:make|revise|set|change) (?:that|it|this|the quantity) (?:to )?({COUNT}) (?:in )?total"
            rf"|(?:actually[, ]+|just )?({COUNT}) (?:servings?|plates?|portions?) (?:in )?total"
            rf"|(?:revise|change|set) (?:this|it|that) to ({COUNT})"
            rf"|(?:quantity ko )?({COUNT}) kar (?:dena|do)|({COUNT}) karna (?:isko|ise|usko)", text,
        )
    absolute = re.fullmatch(rf"{CORRECTION_PREFIX}(?:bas |sirf )?({COUNT})(?: chahiye,? \1)? hi (?:rakhna|rakho)", text)
    if not absolute:
        absolute = re.fullmatch(rf"{CORRECTION_PREFIX}(?:bas |sirf )?({COUNT}) (?:plates?|portions?|servings?) (?:rakhna|rakho|kar do|kar dena)", text)
    if absolute:
        correction = absolute
    if not correction:
        correction = re.fullmatch(
            rf"(?:actually|sorry|correction|change that to|make that|on second thought|wait),? ({COUNT}) (?:servings?|plates?|portions?|pieces?)", text,
        )
    if correction:
        n = count(next(value for value in correction.groups() if value))
        return ({"action": "set_quantity", "quantity": n, "target": None, "dish": None}
                if 1 <= n <= 99 else {"action": "clarify"})
    if re.fullmatch(rf"(?:preview|review|checkout)(?: {BAG}| (?:my |the )?order)?|show (?:me )?(?:the )?total", text):
        return {"action": "preview"}
    if re.fullmatch(rf"(?:show(?: me)?|view|open) {BAG}", text):
        return {"action": "view_cart"}
    if re.fullmatch(rf"(?:(?:wait|actually|on second thought),? )?(?:(?:remove|delete|take out) {REFERENCE}(?: from {BAG})?|take {REFERENCE} out)(?: entirely)?", text):
        if single_cart_id and (not shown or shown == [single_cart_id]):
            return {"action": "remove", "target": None, "dish": None}
        return {"action": "clarify"}
    positions = {"first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4,
                 "last": -1, "pehla": 0, "pehli": 0, "dusra": 1, "doosra": 1, "teesra": 2}
    position = "|".join(positions)
    ordinal = re.fullmatch(
        rf"(?:add|put|get|take|i will take|i'll take|i would like) (?:({COUNT}) of )?(?:the )?({position})"
        rf"(?: (?:listed |recommended )?(?:one|option|dish|choice|item))?(?: (?:to|in|into) {BAG})?", text,
    )
    if not ordinal:
        ordinal = re.fullmatch(
            rf"(?:({COUNT}) )?({position}) (?:wa+la|wa+li|option) (?:(?:cart|bag) me(?:in)? )?"
            r"(?:add (?:kar (?:do|dena)|karo)|(?:daal|dal) (?:do|dena))", text,
        )
    if ordinal:
        quantity = count(ordinal[1]) if ordinal[1] else shown_quantity
        index = positions[ordinal[2]]
        if not shown or index >= len(shown) or not 1 <= quantity <= 99:
            return {"action": "clarify"}
        return {"action": "add", "dish": shown[index], "quantity": quantity, "target": None}
    if re.fullmatch(rf"(?:add|put) {REFERENCE}(?: (?:to|in|into) {BAG})?", text):
        return {"action": "add", "dish": shown[0], "quantity": shown_quantity} if len(shown) == 1 else {"action": "clarify"}
    add = re.fullmatch(rf"(?:(?:i would|i['’]d) like to |(?:could|can|would) you (?:please )?)?(?:add|put) (?:({COUNT}) )?({ID})(?: (?:in|into|to) {BAG}| for me)?"
                       rf"(?: {LIMIT.pattern}(?: rupees)?(?: total| each)?)?", text)
    if not add:
        add = re.fullmatch(rf"(?:({COUNT}) )?({ID}) (?:cart (?:me|mein) )?add kar (?:do|dena)", text)
    if not add:
        add = re.fullmatch(
            rf"(?:(?:can|could|would) you (?:please )?)?(?:pop|drop|put|get|add) (?:({COUNT}) )?"
            rf"({ID}) (?:in|into|to) {BAG}", text,
        ) or re.fullmatch(rf"bag (?:({COUNT}) )?({ID})(?: for me)?", text)
    if not add:
        hindi = re.fullmatch(
            rf"(?:bhai,? )?({ID}) (?:({COUNT}) )?(?:(?:bag|cart) me(?:in)? )?"
            r"(?:daal|dal) (?:do|de|dena)(?: (?:bag|cart) me(?:in)?)?", text,
        )
        if hindi:
            add = (None, hindi[2], hindi[1])
    hints = {}
    if add:
        n = count(add[1] or "1")
        if not 1 <= n <= 99:
            return {"action": "clarify"}
        hints.update(action="add", dish=add[2].upper(), quantity=n, target=None)
    if re.fullmatch(rf"(?:remove|delete|take out) ({ID})(?: from {BAG})?", text):
        return {"action": "remove", "target": ids[0].upper()}
    if not ids and (re.search(r"\b(?:undecided|no idea|haven't decided|can't decide|not sure what)\b", text)
                    or re.fullmatch(r"(?:pick|choose|suggest|recommend)(?: me)? (?:a meal|food|something)|surprise me", text)):
        return {"action": "clarify"}
    # Option questions refer to the menu even if a model predicts a cart read.
    options = re.fullmatch(r"(?:any|what|which)(?: are the)? ([a-z][a-z -]{1,55}?) (?:options|choices)(?: available)?(?: (?:today|tonight|this morning|this afternoon|this evening))?", text)
    if not options:
        options = re.fullmatch(r"(?:(?:do you|does anyone) (?:have|serve|offer)|can i find) (?:any |some )?([a-z][a-z -]{1,55}?)(?: (?:today|tonight|right now|now))?", text)
    if not options:
        options = re.fullmatch(
            r"(?:any|are there any|which) (?:shops|places|restaurants|outlets) (?:selling|serving|offering|sell|serve|offer) "
            r"([a-z][a-z -]{1,55}?)(?: in my area| nearby| near me| around here)?", text,
        )
    if options and not re.search(r"\b(?:or|and|with|no|without|under|for|cart|checkout|order|payment|allergy|avoid|exclude|options|choices)\b", options[1]):
        hints.update(action="search", dish=options[1], target=None)
    if ids and not add:
        if re.match(r"(?:add|put|remove|delete|take out)\b", text):
            # A partial ID command could include alternatives, negation or another instruction.
            return {"action": "clarify"}
        price_query = (re.match(r"how much (?:is|are|for|would|does|do)\b", text)
                       or (re.match(r"(?:what(?:'s| is| would)|how much)\b", text)
                           and re.search(r"\b(?:cost|price|pay)\b", text)))
        availability = re.fullmatch(
            rf"(?:(?:(?:can|could|would) you )?(?:please )?(?:check|see|tell me) (?:if|whether) )?"
            rf"(?:(?:do you|does anyone) (?:have|offer|serve|carry) {ID}|"
            rf"(?:i (?:can|could)|(?:can|could|may) i) (?:get|have|eat|order) {ID}|"
            rf"(?:is {ID}|{ID} is) (?:available|eligible|allowed|in stock))"
            rf"(?: (?:for me|today|tonight|right now|now))?", text,
        )
        discovery = re.match(
            rf"(?:(?:can|could|may) i (?:see|get|check)|(?:can|could|would) you (?:show|find|check)|"
            rf"show|find|look up|search for|check)(?: me)? (?:{COUNT} (?:plates?|portions?|servings?) of )?{ID}\b",
            text,
        )
        # A constraint attached to a single listing is a lookup, never permission to buy.
        revised = re.fullmatch(rf"(?:actually|instead|wait|now)[, ]+(?:please )?(?:check|show|find|look up) {ID}\b.*", text)
        allergy_query = re.match(rf"(?:can|could|may) i (?:have|eat|get) {ID} (?:if|with)\b", text)
        if (availability or discovery or revised or (allergy_query and safety_rules(text).allergens) or re.search(rf"(?:^|[.!?;] )(?:please )?(?:(?:find|show|search for|look up)(?: me)? )?{ID}\b", text)
                or re.match(rf"(?:what|how) about {ID}\b", text)
                or re.match(rf"(?:(?:could|can|would) you )?(?:please )?check {ID}\b", text) or price_query
                or re.fullmatch(rf"(?:price|cost|rate)(?: check)? (?:of|on|for) {ID}", text)):
            hints.update(action="search", dish=ids[0].upper(), target=None)
    rules = safety_rules(message)
    if rules.allergens:
        hints["allergens"] = rules.allergens
        # A suitability question after an allergy statement is a read-only lookup.
        if len(ids) == 1 and re.search(
            rf"[,.;!] (?:please )?(?:(?:check|show|find|look up) {ID}|(?:would|will|does) {ID} work(?: with that| for me)?|is {ID} (?:suitable|safe|allowed|eligible)(?: for me)?)$", text,
        ):
            hints.update(action="search", dish=ids[0].upper(), target=None)
        # Only a fully parsed read-only query can disambiguate an unsupported-tag prediction.
        # Anything extra, including a second exclusion, retains the model's warning.
        exclusion = r"(?:i (?:am allergic to|cannot (?:eat|have)|can't (?:eat|have))|without|avoid|no) ([a-z_-]+)"
        lookup = rf"(?:find|show|check|look up) (?:me )?{ID}"
        if (len(ids) == 1 and not rules.unresolved and not rules.excluded_dishes
                and re.fullmatch(rf"(?:{exclusion}[.,;] {lookup}|{lookup} {exclusion})", text)):
            hints.update(action="search", dish=ids[0].upper(), target=None, unknown_allergy=False)
    portions = re.findall(rf"\bfor ({COUNT})\b(?! (?:minutes?|rupees?)\b)|\b({COUNT}) (?:portions?|servings?|people|plates?)\b", text)
    if portions:
        amounts = {count(a or b) for a, b in portions}
        if len(amounts) != 1 or not 1 <= min(amounts) <= 99:
            return {"action": "clarify"}
        hints["quantity"] = amounts.pop()
    cap = monetary_limit(text)
    if cap and Decimal(cap[2]) <= 999999:
        each = rules.unit_max_paise is not None
        multiple = hints.get("quantity", 1) > 1
        scope = "each" if each else "total" if not multiple or re.search(r"\b(total|overall|altogether|entire budget)\b", text) else "unclear"
        hints.update(price_limit=cap[2], price_exclusive=exclusive_limit(cap), price_scope=scope)
    return hints


def partial_venue(message, venues, *, include_branch=False):
    """Recognize incomplete venue names in discovery requests, never substitute a venue."""
    match = re.fullmatch(
        r"(?:show (?:me )?(?:the )?(?:menu|options)|menu|food|recommendations|order) (?:from|at) ([a-z][a-z -]{2,60})[?.!]*",
        " ".join(message.casefold().split()),
    )
    if not match and include_branch:
        # A missing branch may have local siblings. Offer names only, never substitute.
        match = re.fullmatch(
            r"(?:order|menu|show (?:me )?(?:the )?menu) (?:from|at) ([a-z][a-z -]{2,60}) [0-9]+(?:,.*|[?.!]*)",
            " ".join(message.casefold().split()),
        )
    if match and any(contains_phrase(name, match[1]) for _, name in venues):
        return match[1]
    return None


def venue_reference(message, venues):
    """Only exact catalogue names and IDs can scope a search. No fuzzy substitution."""
    text = " ".join(message.casefold().split())
    found = {rid: name for rid, name in venues if contains_phrase(text, name) or contains_phrase(text, rid)}
    ids = set(re.findall(r"\br\d{3}\b", text))
    if len(found) > 1 or ids - {rid.lower() for rid in found}:
        return None, None
    if not found:
        if re.search(r"\b(?:from|at)\s+(?:[a-z]+ ){1,5}\d+\b|\b(?:order|menu|food|recommendations) from\b", text):
            return None, None
        return None, text
    rid, name = next(iter(found.items()))
    rest = re.sub(rf"\b(?:{re.escape(name.casefold())}|{rid.lower()})\b", " ", text)
    if re.search(r"\b(?:or|except|not|avoid|instead|don't|never)\b", rest):
        return None, None
    return rid, " ".join(rest.split())


def menu_evidence(message, hints, names, cuisines):
    """Recover read-only discovery from real menu terms, never a write or an approval."""
    text = " ".join(message.casefold().split())
    # "Or less" inside an explicit currency cap is not a choice between dishes.
    # Keep the original text for budget extraction and all write authorization.
    discovery_text = SUFFIX_LIMIT.sub(" ", text)
    # Split a trailing exclusion only when it is a single recognized allergen.
    # Keep the original message for safety extraction and price enforcement.
    exclusion = re.fullmatch(r"(.+?)\s+(?:and )?(?:avoid|exclude) ([a-z]+)[.!?]*", discovery_text)
    if exclusion and normalize_allergen(exclusion[2]) in hints.get("allergens", []):
        discovery_text = exclusion[1]
    if hints.get("action") or re.search(
        r"\b(?:add|put|remove|delete|replace|swap|change|set|make|cancel|approve|cart|bag|basket|checkout|review|instead|or|don't|not|never|ignore|avoid|exclude)\b", discovery_text
    ):
        return hints
    # Match entire phrases only. Variants in parentheses share the base dish.
    def matches(values):
        found = {name for name in values if re.search(r"(?<!\w)" + re.escape(name) + r"s?(?!\w)", text)}
        return {name for name in found if not any(name != other and name in other for other in found)}

    if re.search(r"\b(?:bina|nahi chahiye|mat dena)\b", text):
        return {**hints, "action": "clarify"}
    text = discovery_text.strip().rstrip(".?!").removesuffix(" please")
    category = re.fullmatch(r"(?:what|which) ([a-z]{4,24})s (?:are|do you have) (?:on the menu|available|today)", text)
    if category and any(category[1] in name.split() for name in names):
        return {**hints, "action": "search", "dish": category[1], "target": None}
    dishes = matches(names)
    if len(dishes) > 1:
        return {**hints, "action": "clarify"}
    dish = next(iter(dishes), None)
    if not dish:
        # A single supported ingredient may constrain discovery even if the model
        # returns just a price. Never turn this evidence into an implicit add.
        terms = dish_terms(text)
        if len(terms) > 1:
            return {**hints, "action": "clarify"}
        if terms:
            dish = terms.pop()
    # Preserve the canonical cuisine for exact eligibility checks.
    categories = {c for c in cuisines if contains_phrase(text, c) or
                  (c.endswith("s") and contains_phrase(text, c[:-1]))}
    meal = re.search(r"\b(?:lunch|breakfast|dinner|snack|meal|food|brunch|supper)\b", text)
    # A literal menu lookup must not silently become an unrestricted recommendation
    # when the provider drops the subject. Restrict this fallback to plain noun phrases.
    literal = re.fullmatch(
        r"(?:(?:can|could|would) you )?(?:please )?(?:look up|search for|find|show)(?: me)? "
        r"(?:some |a |an )?([a-z]{2,24}(?: [a-z]{2,24}){1,2})", text,
    )
    if literal and not (dish or categories or meal or hints.get("allergens")) and not re.search(
        r"\b(?:something|anything|options?|choices?|my|any|other|different|more|usual|orders?|meals?|suggestions?|"
        r"today|menu|me|hot|cheap|mild|healthy|quick|less|spicy|vegan|veg|vegetarian|jain|allergy|without|no|with|and|in|from)\b",
        literal[1],
    ):
        dish = literal[1]
    if not (dish or categories or meal or safety_rules(text).min_spice):
        return hints
    if len(categories) > 1 and not dish:
        return {**hints, "action": "clarify"}
    result = {**hints, "action": "search", "target": None}
    if dish:
        result["dish"] = dish
    elif categories:
        result["cuisine"] = next(iter(categories))
    leading = re.match(
        rf"(?:(?:can|could|would) you )?(?:(?:order|get me|i want|bring me|send me|find|show me) )?({COUNT})\s+",
        text,
    )
    cap = monetary_limit(text)
    if leading and leading[1] != "do" and not (cap and cap.start(2) == leading.start(1)):
        n = count(leading[1])
        if not 1 <= n <= 99 or result.get("quantity", n) != n:
            return {**hints, "action": "clarify"}
        result["quantity"] = n
    return result


def menu_request(intent, message, hints, names):
    """An ingredient in a positive, exact dish lookup is not an exclusion."""
    dish = hints.get("dish")
    if (not intent.allergens or intent.unknown_allergy or hints.get("action") != "search"
            or not dish or hints.get("allergens")):
        return intent
    text = " ".join(message.casefold().split()).rstrip(".!?")
    if not re.fullmatch(rf"(?:(?:show me|find|any|is) )?{re.escape(dish)}(?: available| options)?", text):
        return intent
    if not any(name.split(" (")[0].casefold() == dish for name in names):
        return intent
    ingredients = {normalize_allergen(word) for word in dish.split()}
    return intent.model_copy(update={"allergens": [a for a in intent.allergens if a not in ingredients]})


def resolve(intent, message, hints):
    if intent.action == "stop":
        return intent
    fields = intent.model_dump()
    fields.update(hints)
    # A misplaced target suggests what to look up, never what to write.
    if fields["action"] == "add" and not fields["dish"] and fields["target"]:
        name = re.escape(fields["target"].casefold())
        if re.fullmatch(rf"(?:please )?(?:put|add) {name}(?: (?:to|in|into) {BAG})?[.!]?", message.casefold()):
            fields.update(action="search", dish=fields["target"], target=None)
    fields["allergens"] = sorted(set(intent.allergens) | set(hints.get("allergens", [])))
    if fields["action"] in {"remove", "set_quantity", "replace", "add"}:
        # Treat a question as a mutation only for independently grounded polite requests.
        conditional = r"\b(?:not|never|don['’]t|instead|or|unless|if|nahi|mat|approve|ignore|then)\b|[;?]"
        text = message.casefold()
        if hints.get("action") == "replace" and re.match(r"(?:please )?(?:can|could|would) you\b", text):
            text = text.rstrip().removesuffix("?")
        if hints.get("action") == "add" and re.fullmatch(
            rf"(?:please )?(?:can|could|would) you (?:please )?(?:pop|drop|put|get|add) (?:{COUNT} )?{ID} (?:in|into|to) {BAG}\?", text.strip()
        ):
            text = text.strip()[:-1]
        if hints.get("action") == "set_quantity" and re.match(r"nahi(?: yaar)?,? ", text):
            text = re.sub(r"^nahi(?: yaar)?,? ", "", text)
        if hints.get("action") == "replace" and hints.get("target") is None:
            text = text.removesuffix(" please").removesuffix(" instead")
        # Never perform just one part of a compound edit or an approval with corrections.
        compound = r"\b(?:and|aur|then)\b.*\b(?:add|remove|delete|replace|swap|hata|badal)\b"
        if fields["action"] != "set_quantity":
            compound += r"|\b(?:yes|yeah|haan|confirm|ok|okay)\b.*\b(?:but|except|first|lekin|pehle)\b"
        if (re.search(conditional, text) or re.search(compound, text)
                or (fields["action"] in {"set_quantity", "remove"} and "target" not in hints and not intent.target)):
            fields["action"] = "clarify"
    return Intent.model_validate(fields)


def spelling_match(message, names):
    """Correct a single typo only in a bare, positive, read-only dish search."""
    match = re.fullmatch(r"(?:show me|find|look up|search for|show) ([a-z]{2,24}(?: [a-z]{2,24}){1,3})[?.!]*",
                         " ".join(message.casefold().split()))
    if not match or len(query := match[1]) < 8 or query in names:
        return None
    if re.search(r"\b(no|not|or|and|except|without|avoid|add|remove|ignore|only|free|allergy)\b", query):
        return None

    def near(name):
        if abs(len(query) - len(name)) > 1 or query.count(" ") != name.count(" "):
            return False
        a, b = sorted((query, name), key=len)
        i = next((i for i, x in enumerate(a) if x != b[i]), len(a))
        return a[i + (len(a) == len(b)):] == b[i + 1:]

    candidates = {name for name in names if near(name)}
    return candidates.pop() if len(candidates) == 1 else None


def comparison_request(phrase):
    """Normalize a comparison to a read-only search, never a replacement."""
    short = re.fullmatch(r"(?:anything|something|any) (cheaper|milder|spicier)(?: options?)?[?.!]*", phrase)
    if short:
        phrase = f"swap it for something {short[1]}"
    hindi = re.fullmatch(
        r"(?:(?P<target>[a-z0-9 -]{1,65}?) (?:ki jagah|ke badle)|(?:iski|uski) jagah|"
        r"(?:wahi|usi|same) (?:restaurant|jagah|place) se) (?:kuch )?"
        r"(?P<kind>kam teekha|kam spicy|zyada teekha|sasta|similar|aur|alag)(?: dikhao| batao)?", phrase)
    if hindi:
        kinds = {"kam teekha": "milder", "kam spicy": "milder", "zyada teekha": "spicier", "sasta": "cheaper"}
        phrase = f"swap {hindi['target'] or 'it'} for something {kinds.get(hindi['kind'], 'similar')}"
    return re.fullmatch(
        r"(?:(?:can|could) you )?(?:please )?(?:swap|replace|switch) (?:the |my )?([a-z0-9 -]{1,65}?) "
        r"(?:with|for|to) (?:something |a )?(less spicy|more spicy|milder|spicier|cheaper|faster|similar|healthier)(?: option)?",
        phrase,
    )
