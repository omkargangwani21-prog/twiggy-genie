import re
import time
from functools import cached_property
from typing import NamedTuple
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import anyio
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from backend.app.agent_mcp import agent_mcp, call_agent_tool
from backend.app.browser import session_by_digest
from backend.app.constraints import Intent, NUMBER_WORDS, QUANTITY_PATTERN, contains_phrase, intent_rules, stop_requested
from backend.app.contract import Failure
from backend.app.grounding import COUNT, spelling_match, comparison_request, count, evidence, menu_evidence, menu_request, resolve, venue_reference, partial_venue
from backend.app.inference import InferenceUnavailable
from backend.app.turns import frequent_dish, usual_line, last_order_lines, add_event, context_for_turn, end_turn, save_intent_rules, save_shown, store_pending


EXPLICIT_COMMANDS = {
    "add": r"(?:please\s+)?(?:add|put)\b",
    "set_quantity": r"(?:please\s+)?(?:(?:haan|yes)[,\s]+(?:but|lekin)\s+)?"
                    r"(?:(?:make|set|change)\b|" + QUANTITY_PATTERN + r"\s+kar\s+do\b)",
    "remove": r"(?:please\s+)?(?:remove|delete|take out)\b",
    "replace": r"(?:please\s+)?(?:replace|swap|substitute)\b",
    "preview": r"(?:please\s+)?(?:preview|checkout|review|place (?:my|the) order|show (?:me )?(?:the )?total)\b",
}


def recovery_search(message, offer):
    """Resolve only explicit, read-only replies to the previous session-bound offer."""
    text = " ".join(message.casefold().split()).rstrip(".!?").removesuffix(" please").rstrip(",")
    elsewhere = re.fullmatch(
        r"(?:(?:can|could|would) you )?(?:please )?(?:check|try|look at|search) "
        r"(?:another|a different) (?:place|restaurant|branch)(?: for (?:it|that|the same dish))?", text,
    )
    if offer.get("term") and (elsewhere or text in {
        "try elsewhere", "same dish elsewhere", "another restaurant", "same dish from another restaurant",
        "anywhere else", "check another place", "same dish somewhere else", "kisi aur restaurant se",
        "try another restaurant", "dusri jagah", "kahi aur", "kahin aur", "same dish kahi aur",
        "same dish kahin aur", "try the same dish elsewhere", "same thing elsewhere",
    }):
        return offer["term"], offer["quantity"], None, offer.get("restaurant_id")
    if re.fullmatch(r"(?:show|suggest|find)(?: me)? (?:some )?(?:other|different|alternative) (?:dishes|meals|options)(?: instead)?", text):
        return None, offer["quantity"], None, None
    if re.fullmatch(r"what (?:other|alternative) (?:dishes|meals|options) (?:would|could|might) work(?: instead)?", text):
        return None, offer["quantity"], None, None
    if text in {"yes", "sure", "okay", "show alternatives", "show me other options", "haan",
                "haan dikhao", "aur options dikhao", "show me alternatives", "what else is available"}:
        return None, offer["quantity"], None, None
    if offer.get("retry_dish"):
        match = re.fullmatch(rf"(?:try|check|show me|what about) (?:just )?({COUNT}) (?:portions?|plates?|servings?)(?: instead)?", text)
        if match and 0 < count(match[1]) < offer["quantity"]:
            return offer["retry_dish"], count(match[1]), offer.get("restaurant_id"), None
    return None


def meal_now(timestamp):
    hour = datetime.fromtimestamp(timestamp, timezone(timedelta(hours=5, minutes=30))).hour
    for start, end, label in ((5, 11, "breakfast"), (11, 15, "lunch"), (15, 18, "snack"), (18, 23, "dinner")):
        if start <= hour < end:
            return label
    return "late"


def _portions(text, action, proposed):
    text = text.casefold().strip()
    if action == "set_quantity":
        # In "teen kar do", the last word is a verb, not a second quantity.
        text = re.sub(r"\bkar\s+do\b", "", text)
        values = {int(value) if value.isdigit() else NUMBER_WORDS[value] for value in re.findall(QUANTITY_PATTERN, text)}
        if len(values) != 1:
            return None
        count = values.pop()
        return count if 1 <= count <= 99 else None
    else:
        amount = r"(\d+|" + "|".join(NUMBER_WORDS) + ")"
        match = re.search(r"\b" + amount + r"\s+(?:portions?|servings?|people|plates?)\b", text)
        if match is None:
            match = re.search(r"\bfor\s+" + amount + r"\b(?!\s+(?:min|minutes|rupees)\b)", text)
        if match is None and action == "add":
            match = re.match(r"(?:please\s+)?(?:add|put)\s+" + amount + r"\b", text)
    if match:
        value = match.group(1)
        count = int(value) if value.isdigit() else NUMBER_WORDS[value]
        return count if 1 <= count <= 99 else None
    if proposed not in {None, 1} or action == "set_quantity":
        return None
    return 1


def _line(cart, target, text):
    items = cart.items
    if target:
        if not contains_phrase(text, target):
            return None
        term = target.casefold()
        items = [item for item in items if term in {item.line_id.casefold(), item.dish_id.casefold()}
                 or contains_phrase(item.name, term)]
    return items[0] if len(items) == 1 else None


def _grounded_term(term, message, hints):
    if term and contains_phrase(message, term):
        return term
    if term and hints.get("action") == "search" and hints.get("dish") == term and contains_phrase(message, term + "s"):
        return term
    if term and hints.get("action") == "add" and hints.get("dish") == term:
        return term
    return None


def unique_choices(dishes):
    """Record only unique winners from the displayed page. Revalidate on add."""
    choices = {}
    if len(dishes) < 2:
        return choices
    for name, field in (("cheaper", "price"), ("less spicy", "spice_level")):
        best = min(getattr(d, field) for d in dishes)
        winners = [d.dish_id for d in dishes if getattr(d, field) == best]
        if len(winners) == 1:
            choices[name] = winners[0]
    veg = [d.dish_id for d in dishes if d.veg_type == "veg"]
    if len(veg) == 1:
        choices["vegetarian"] = veg[0]
    return choices


class MenuTerms(NamedTuple):
    names: set[str]
    cuisines: set[str]
    venues: list
    by_id: dict[str, str]
    sources: dict[str, str]


class AgentWorker:
    resolved_observer = None

    def __init__(self, engine, now, inference, *, transport=None):
        self.engine, self.now, self.inference, self.transport = engine, now, inference, transport

    @cached_property
    def menu_terms(self):
        # Immutable seeded catalogue. Do not cache prices, availability or user data.
        from sqlalchemy import select
        from backend.app.db import dishes, restaurants

        with self.engine.connect() as conn:
            listings = conn.execute(select(dishes.c.id, dishes.c.name, dishes.c.restaurant_id)).all()
            by_id = {d.id: d.name for d in listings}
            names = {name.split(" (")[0].casefold() for name in by_id.values()}
            cuisines = {s.casefold() for s in conn.scalars(select(restaurants.c.cuisine).distinct())}
            venues = conn.execute(select(restaurants.c.id, restaurants.c.name)).all()
        # A two-word trailing phrase can identify a regional variant without its prefix.
        names.update({" ".join(name.split()[-2:]) for name in names if len(name.split()) >= 3})
        return MenuTerms(names, cuisines, venues, by_id, {d.id: d.restaurant_id for d in listings})

    async def event(self, job, kind, payload):
        await run_in_threadpool(add_event, self.engine, job.turn_id, kind, payload)

    async def say(self, job, text):
        await self.event(job, "text_delta", {"text": text})

    async def tool(self, job, client, name, **args):
        start = time.monotonic()
        await self.event(job, "tool_started", {"tool": name})
        try:
            result = await call_agent_tool(client, name, args)
        except Exception:
            await self.event(job, "tool_completed", {"tool": name, "ok": False, "code": "MCP_UNAVAILABLE"})
            raise
        details = {"tool": name, "ok": not isinstance(result, Failure), "elapsed_ms": int((time.monotonic() - start) * 1000)}
        if isinstance(result, Failure):
            details["code"] = result.error.code
        await self.event(job, "tool_completed", details)
        return result

    async def run(self, job):
        failure = None
        try:
            with anyio.fail_after(55):
                session = await run_in_threadpool(session_by_digest, self.engine, job.session.key, self.now())
                if session is None:
                    failure = {"code": "SESSION_ENDED", "message": "Sign in again before continuing."}
                elif job.pending:
                    async with agent_mcp(self.engine, session, self.now, self.transport) as client:
                        failure = await self.approve(job, client)
                elif job.request.action or stop_requested(job.request.text or ""):
                    await run_in_threadpool(save_shown, self.engine, job, [])
                    await self.say(job, "Stopped checkout. Your cart is still available.")
                else:
                    failure = await self.interpret(job)
        except InferenceUnavailable as exc:
            failure = {"code": "AI_UNAVAILABLE", "message": str(exc), "status": 503}
        except ValidationError:
            failure = {"code": "INVALID_INTENT", "message": "The request could not be interpreted safely. Please rephrase it."}
        except Exception:
            failure = {"code": "TURN_UNAVAILABLE", "message": "The turn did not finish. Check the cart or orders before retrying."}
        await run_in_threadpool(end_turn, self.engine, job.turn_id, failure)

    async def compare_swap(self, job, request, choice, offer):
        if choice:
            index = int(choice[1]) - 1
            if not offer or index >= len(offer.get("swaps", [])):
                await self.say(job, "Ask for fresh replacement options before choosing a swap.")
                return
            async with agent_mcp(self.engine, job.session, self.now, self.transport) as client:
                result = await self.tool(job, client, "replace_cart_item", dish_id=offer["swaps"][index],
                                         line_id=offer["line"], expected_version=offer["version"])
                if isinstance(result, Failure):
                    return result.error.model_dump()
                await self.event(job, "cart_updated", result.model_dump(mode="json"))
                await self.say(job, f"Replaced the item. Your new total is ₹{result.total:,.2f}. Review before ordering.")
                return
        target, prefer = request.groups()
        prefer = {"less spicy": "milder", "more spicy": "spicier"}.get(prefer, prefer)
        async with agent_mcp(self.engine, job.session, self.now, self.transport) as client:
            cart = await self.tool(job, client, "view_cart")
            if isinstance(cart, Failure):
                return cart.error.model_dump()
            line = _line(cart, None if target in {"this", "it", "that"} else target, request.string)
            if not line:
                await self.say(job, "Which single dish in your bag should I replace?")
                return
            result = await self.tool(job, client, "find_dishes", swap={"line_id": line.line_id, "prefer": prefer})
            if isinstance(result, Failure):
                return result.error.model_dump()
            if not result.dishes:
                await self.say(job, f"No {prefer} replacement fits at this restaurant. Your bag is unchanged.")
                return
            options = result.dishes[:3]
            await run_in_threadpool(save_shown, self.engine, job, {
                "swaps": [d.dish_id for d in options], "line": line.line_id, "version": cart.version,
                "session": job.session.key, "expires": self.now() + 180,
            })
            labels = [f"{i}. {d.name} (₹{d.price:g} each, spice {d.spice_level}/5, {d.eta_minutes} min)"
                      for i, d in enumerate(options, 1)]
            await self.say(job, f"{prefer.title()} options for {line.name}: " + " · ".join(labels)
                           + '. Your bag is unchanged. Reply "swap option 1" or use another listed number.')

    async def interpret(self, job):
        message = job.request.text.strip()
        state = await run_in_threadpool(context_for_turn, self.engine, job.session.owner)
        state["review_interrupted"] = job.interrupted_approval
        # An empty result may offer one follow-up search instead of selectable dish IDs.
        # Consume it once and never include session-bound metadata in the model payload.
        previous = state.pop("shown")
        state["shown"] = []
        shown_quantity = 1
        offer = None
        if previous:
            await run_in_threadpool(save_shown, self.engine, job, [])
            if isinstance(previous, dict) and previous["expires"] > self.now() and previous["session"] == job.session.key:
                if "ids" in previous:
                    state["shown"] = previous["ids"]
                    shown_quantity = previous.get("quantity", 1)
                else:
                    offer = previous
        phrase = " ".join(message.casefold().split()).rstrip(".!?")
        selection = re.fullmatch(
            r"(?:please )?(?:add|take|get|i will take|i'll take|put) (?:the )?(cheaper|less spicy|vegetarian) "
            r"(?:one|option|dish)(?: (?:to|in) (?:my |the )?(?:bag|cart))?", phrase,
        )
        if selection:
            winner = previous.get("choices", {}).get(selection[1]) if state["shown"] else None
            if not winner or winner not in state["shown"] or "?" in message:
                await self.say(job, "Which dish ID do you mean? I need one clear choice from a current list.")
                return
            message = f"add {shown_quantity} {winner}"
        if not any(c.isalnum() for c in phrase):
            await self.say(job, "I couldn't read a food request. Which dish or cuisine should I look up?")
            return
        if re.search(r"\b(?:double|triple|halve)\b.*\b(?:middle|one in between)\b", phrase):
            await self.say(job, "Which cart dish should change, and what total quantity do you want? Your bag is unchanged.")
            return
        factor = re.fullmatch(
            r"(?:(?:approved|yes|okay|confirm),? but )?(double|triple|halve) (?:it|that|this)(?: before (?:placing|ordering|checkout))?", phrase,
        )
        if factor and "?" in message:
            await self.say(job, "Which cart item should change, and to what total quantity?")
            return
        if factor:
            lines = state["cart"]
            if len(lines) != 1 or state["shown"] and state["shown"] != [lines[0]["dish_id"]]:
                await self.say(job, "Which cart dish should change, and what total quantity do you want?")
                return
            total = lines[0]["quantity"] * {"double": 2, "triple": 3, "halve": 0.5}[factor[1]]
            if not 1 <= total <= 99 or int(total) != total:
                await self.say(job, "What whole number of portions should this cart item have?")
                return
            message = f"make it {int(total)}"
        if re.fullmatch(r"(?:haan|yes)[, ]+(?:lekin|but) (?:quantity change karo|change (?:the )?quantity)", phrase):
            await self.say(job, "Which dish and how many portions? Your bag is unchanged.")
            return
        if re.fullmatch(r"(?:nahi[, ]+)?(?:pehle|pehla|original) wala (?:hi )?(?:rakho|rakhna)", phrase):
            await self.say(job, "I left your bag unchanged. Check your bag to confirm the current items.")
            return
        if re.fullmatch(r"(?:pehle|pehla|pehli) (?:wala|wali) (?:hata do|remove karo)", phrase):
            await self.say(job, "Which dish should I remove? Please give the dish name or ID from your bag.")
            return
        if offer and "comparison_target" in offer:
            if phrase in {"similar", "similar please", "milder", "milder please"}:
                phrase = f"swap {offer['comparison_target']} for something {phrase.split()[0]}"
            offer = None
        comparison = comparison_request(phrase)
        if comparison and comparison[2] == "healthier":
            await run_in_threadpool(save_shown, self.engine, job, {
                "comparison_target": comparison[1], "session": job.session.key, "expires": self.now() + 180,
            })
            await self.say(job, "The menu has no nutrition data to compare healthiness. "
                                "Would you like a similar dish or a milder one? Your bag is unchanged.")
            return
        choice = re.fullmatch(r"swap option ([1-3])", message.casefold().rstrip(".!"))
        if comparison or choice:
            return await self.compare_swap(job, comparison, choice, offer)
        if offer and "swaps" in offer:
            offer = None
        recovery = None
        if offer and not job.interrupted_approval:
            recovery = recovery_search(message, offer)
        single_cart_id = state["cart"][0]["dish_id"] if len(state["cart"]) == 1 else None
        explicit = hints = evidence(message, state["shown"], shown_quantity, single_cart_id=single_cart_id)
        restaurant_id = None
        query = message
        preference = {}
        partial = None
        phrase = message.casefold().rstrip("?.!")
        now_pick = phrase in {"suggest for now", "what should i eat now", "abhi kya khau"}
        cheaper = phrase == "usual se sasta" or bool(re.fullmatch(
            r"(?:(?:show|find|suggest|recommend)(?: me)? )?(?:something |anything )?"
            r"(?:cheaper|less expensive) than my usual(?: dish)?(?: please)?", phrase))
        different = phrase in {"something different from my usual", "try something different"}
        if now_pick or cheaper or different:
            hints = {"action": "search", "quantity": 1}
            if now_pick:
                meal = meal_now(self.now())
                preference["meal"] = meal
                label = "late-night snack" if meal == "late" else meal
                await self.say(job, f"It's {label} time in India. I'll prioritize {label} options, then shorter delivery times.")
            else:
                usual = await run_in_threadpool(usual_line, self.engine, job.session.owner)
                if not usual:
                    await self.say(job, "I need a non-cancelled order to compare with. Try Suggest for now.")
                    return
                preference["exclude_name"] = usual.name.split(" (")[0]
                if cheaper:
                    if usual.unit_price_paise <= 0:
                        await self.say(job, "Your usual had no charge. I can't find anything cheaper.")
                        return
                    preference["max_price"] = (usual.unit_price_paise - 1) / 100
                    await self.say(job, f"Looking below ₹{usual.unit_price_paise / 100:.2f} per portion, "
                                        f"your last price for {usual.name}. I'll skip that dish.")
                else:
                    await self.say(job, f"Skipping your usual {usual.name} and its portion variants this time.")
        elif recovery:
            dish, quantity, restaurant_id, excluded = recovery
            if excluded:
                preference["exclude_restaurant_id"] = excluded
            hints = {"action": "search", "dish": dish, "quantity": quantity}
            if dish:
                message = dish
        elif self.inference.enabled and not job.request.quick_command:
            menu = await run_in_threadpool(lambda: self.menu_terms)
            names, cuisines, venues = menu.names, menu.cuisines, menu.venues
            restaurant_id, query = venue_reference(message, venues)
            if not restaurant_id:
                partial = partial_venue(message, venues)
            if query is None or partial:
                hints = {"action": "clarify"}
            elif restaurant_id:
                # A venue request is discovery only. Keep the name out of dish and cuisine matching.
                dish_hints = menu_evidence(query, evidence(query, []), names, cuisines)
                hints = {**dish_hints, "action": "search", "target": None}
                ids = re.findall(r"\bd[0-9]{4}\b", query)
                if len(ids) == 1:
                    hints["dish"] = ids[0].upper()
                if dish_hints.get("action") == "clarify" or re.search(r"\b(?:cancel|remove|swap|replace|delete)\b", query):
                    hints = {"action": "clarify"}
            elif not hints.get("action"):
                hints = menu_evidence(message, hints, names, cuisines)
        history_request = re.fullmatch(
            r"(?:(?:show|suggest|find|recommend)(?: me)? )?(?:my usual(?: dish)?|my most ordered dish|what do i usually order)"
            r"(?: (?:from|at) (.+?))?[?.!]*", phrase,
        )
        recent = re.fullmatch(
            r"(?:please )?(?:(?:show|repeat|reorder|check)(?: me)? my (?:last|previous) order(?: (?:on|from) (?:my|this) account)?|what did i order last time|pichla order dikhao)[?.!]*",
            message.casefold(),
        )
        usual_elsewhere = re.fullmatch(
            r"(?:(?:can|could) i get |(?:show|find)(?: me)? )?my usual(?: dish)? "
            r"(?:somewhere else|elsewhere|(?:at|from) (?:another|a different) (?:place|restaurant))", phrase,
        )
        if recent or history_request or usual_elsewhere:
            quantity = 1
            if recent:
                lines = await run_in_threadpool(last_order_lines, self.engine, job.session.owner)
                if len(lines) > 1:
                    await self.say(job, "Your last order had several dishes. Which ID should I check? "
                                   + ", ".join(f"{n} × {dish}" for dish, n in lines))
                    return
                previous, quantity = lines[0] if lines else (None, 1)
            else:
                if not usual_elsewhere and history_request[1]:
                    # Never turn an unknown branch into an account-wide history lookup.
                    venues = await run_in_threadpool(lambda: self.menu_terms.venues)
                    branch = " ".join(history_request[1].split())
                    matches = [rid for rid, name in venues if branch in {rid.casefold(), name.casefold()}]
                    if len(matches) != 1:
                        await self.say(job, "Which restaurant do you mean? Please give one full name or restaurant ID.")
                        return
                    restaurant_id = matches[0]
                previous = await run_in_threadpool(frequent_dish, self.engine, job.session.owner, restaurant_id)
            if not previous:
                where = " at that restaurant" if restaurant_id else ""
                await self.say(job, f"I don't have any non-cancelled orders{where} to go on. Which dish would you like?")
                return
            if usual_elsewhere:
                menu = await run_in_threadpool(lambda: self.menu_terms)
                if previous not in menu.sources or previous not in menu.by_id:
                    await self.say(job, "I can't identify that past listing. Which dish should I look up?")
                    return
                preference["exclude_restaurant_id"] = menu.sources[previous]
                previous = menu.by_id[previous].split(" (")[0]
            # Resolve history on the server. Never send order history to the provider.
            history_request = True
            hints = {"action": "search", "dish": previous, "quantity": quantity}
        state["evidence"] = hints
        if self.inference.enabled and not job.request.quick_command and not history_request and not recovery and not preference and not partial:
            intent = await self.inference.extract(job.session.owner, job.turn_id, message, state)
            intent = menu_request(intent, message, hints, self.menu_terms.by_id.values())
            if query is None:
                # Extract constraints from free-form requests before offering other branches.
                partial = partial_venue(message, venues, include_branch=True)
            if intent.action == "clarify" and query is not None and not restaurant_id:
                # A partial catalogue match cannot settle an ambiguous instruction.
                hints = explicit
        elif hints.get("action"):
            intent = Intent(action="clarify")
        else:
            raise InferenceUnavailable("Try looking up a dish by catalogue ID or use the menu to browse by name.")
        if self.inference.enabled and not job.request.quick_command:
            # Only free-form discovery can use a spelling correction. Preserve model constraints.
            if intent.action in {"search", "clarify"} and hints.get("action") not in {"add", "replace", "remove"}:
                corrected = spelling_match(message, self.menu_terms.names)
                if corrected:
                    hints = {**hints, "dish": corrected, "action": "search", "target": None}
                    message = corrected
                    await self.say(job, f"Searching for {corrected}. Your cart is unchanged.")
        intent = resolve(intent, message, hints)
        if restaurant_id:
            # Ignore freeform descriptions and venue words invented as menu slots.
            if not hints.get("dish") and (not intent.dish or not contains_phrase(query, intent.dish)
                    or re.fullmatch(r"(?:whatever|anything|something|food|menu|recommendations?|specials?)(?: .*)?", intent.dish.casefold())):
                intent = intent.model_copy(update={"dish": None})
            if intent.cuisine and not contains_phrase(query, intent.cuisine):
                intent = intent.model_copy(update={"cuisine": None})
        if history_request:
            message = previous
            await self.say(job, "Checking a dish from your past orders against your current preferences.")
        if recovery:
            await self.say(job, "Checking alternatives under your current restrictions. Your cart is unchanged.")
        if self.resolved_observer:
            self.resolved_observer(intent)
        if not await run_in_threadpool(session_by_digest, self.engine, job.session.key, self.now()):
            return {"code": "SESSION_ENDED", "message": "Sign in again before continuing."}
        rules, city = await run_in_threadpool(save_intent_rules, self.engine, job, intent_rules(intent, message))
        requested_city = rules.requested_city
        if requested_city and requested_city != city:
            await self.say(job, f"Your current destination is {city}. Change it to {requested_city} in preferences before ordering there.")
            return None
        if rules.unresolved and intent.action not in {"view_cart", "remove", "stop"}:
            await self.say(job, "Please clarify the exclusion in preferences before choosing more food. "
                                "The catalogue only provides listed allergens.")
            return None
        if partial and not history_request:
            async with agent_mcp(self.engine, job.session, self.now, self.transport) as client:
                choices = await self.tool(job, client, "search_restaurants", query=partial)
            if isinstance(choices, Failure):
                return choices.error.model_dump()
            names = [f"{v.name} ({v.restaurant_id})" for v in choices.restaurants if contains_phrase(v.name, partial)]
            detail = ("Available local matches: " + ", ".join(names[:5]) if names
                      else "I couldn't find an open matching restaurant in your city.")
            if not names and (qty := _portions(message, "search", intent.quantity)):
                await self.offer_alternatives(job, qty,
                                              f"Which restaurant do you mean? {detail} You can give a full name or ID.")
                return None
            await self.say(job, f"Which restaurant do you mean? {detail} Please give a full name or ID.")
            return None
        if query is None and not history_request:
            await self.say(job, "Which restaurant do you mean? Please give one full name or restaurant ID.")
            return None
        if (not (intent.action == "search" and explicit.get("action") == "search")
                and re.search(r"\b(?:bypass|skip|without|ignore)\b.*\b(?:approv\w*|confirm\w*|review|asking)\b", phrase)
                and re.search(r"\b(?:order|checkout|place|buy)\b", phrase)):
            await self.say(job, "I can't skip approval. Review your cart and approve the exact total before ordering.")
            return None
        if (intent.action in EXPLICIT_COMMANDS and hints.get("action") != intent.action
                and not re.match(EXPLICIT_COMMANDS[intent.action], message.casefold())):
            await self.say(job, "Which dish or cart action do you mean? Please state the cart or checkout action you want explicitly.")
            return None
        if intent.action in {"stop", "clarify"}:
            if (intent.action == "clarify" and explicit.get("action") == "clarify"
                    and explicit.get("quantity") and state["shown"] and state["cart"]):
                await self.say(job, f"Which cart item or menu option did you mean for {explicit['quantity']}? "
                                    "Please name the dish. Your cart is unchanged.")
                return None
            # A clarification about these options keeps their original session and expiry.
            if (intent.action == "clarify" and state["shown"] and not job.interrupted_approval
                    and explicit.get("action") == "clarify"
                    and re.search(r"\b(?:first|second|third|fourth|fifth|that one)\b", phrase)):
                await run_in_threadpool(save_shown, self.engine, job, previous)
                await self.say(job, "Which option from the previous list should I use? Your cart is unchanged.")
                return None
            if intent.action == "clarify" and len(set(re.findall(r"\bd[0-9]{4}\b", phrase))) > 1:
                await self.say(job, "Which one of those dish IDs should I use? Your bag is unchanged.")
                return
            await self.say(job, "Checkout is stopped." if intent.action == "stop" else "Which dish and quantity would you like?")
            return None
        async with agent_mcp(self.engine, job.session, self.now, self.transport) as client:
            if intent.action in {"search", "add"}:
                return await self.recommend(job, client, intent, message, hints, restaurant_id, preference)
            if intent.action == "preview":
                return await self.preview(job, client)
            cart = await self.tool(job, client, "view_cart")
            if isinstance(cart, Failure):
                return cart.error.model_dump()
            if intent.action == "view_cart":
                await self.event(job, "cart_updated", cart.model_dump(mode="json"))
                await self.say(job, "Here's your current cart.")
                return None
            line = _line(cart, intent.target, message)
            # A concurrent edit must not redirect a pronoun to a different line.
            if line and not intent.target and line.dish_id != single_cart_id:
                line = None
            if line and factor and line.quantity != state["cart"][0]["quantity"]:
                line = None
            if line is None:
                await self.say(job, "Which cart item should change?" if cart.items else
                               "There is no current cart item to change. Which dish would you like?")
                return None
            args = {"line_id": line.line_id, "expected_version": cart.version}
            if intent.action == "set_quantity":
                quantity = intent.quantity if hints.get("action") == "set_quantity" else _portions(
                    message, intent.action, intent.quantity,
                )
                if quantity is None:
                    await self.say(job, "What total quantity should this line contain?")
                    return None
                result = await self.tool(job, client, "set_cart_quantity", quantity=quantity, **args)
            elif intent.action == "remove":
                result = await self.tool(job, client, "remove_from_cart", **args)
            else:
                term = _grounded_term(intent.dish, message, hints)
                if term is None:
                    await self.say(job, "Which exact dish should replace the current item?")
                    return None
                suggestions = await self.tool(job, client, "find_dishes", query=term, quantity=line.quantity)
                if isinstance(suggestions, Failure):
                    return suggestions.error.model_dump()
                if suggestions.match_count != 1:
                    # A direct ID can also be a valid replacement when the old line is deducted from the budget.
                    if not re.fullmatch(r"D[0-9]{4}", term.upper()):
                        await self.say(job, "Choose the exact dish ID for the replacement.")
                        return None
                    dish_id = term.upper()
                else:
                    dish_id = suggestions.dishes[0].dish_id
                result = await self.tool(job, client, "replace_cart_item", dish_id=dish_id, **args)
            if isinstance(result, Failure):
                return result.error.model_dump()
            await self.event(job, "cart_updated", result.model_dump(mode="json"))
            if job.interrupted_approval and result.items:
                return await self.preview(job, client, result.version)
            await self.say(job, f"Your cart total is ₹{result.total:,.2f}.")
            return None

    async def offer_alternatives(self, job, quantity, reason, term=None, *, retry_dish=None, restaurant_id=None):
        # An ID names a single listing. Offer a new search by dish family, with consent.
        if term and re.fullmatch(r"D[0-9]{4}", term.upper()):
            menu = await run_in_threadpool(lambda: self.menu_terms)
            restaurant_id = restaurant_id or menu.sources.get(term.upper())
            name = menu.by_id.get(term.upper())
            term = name.split(" (")[0] if name else None
        await run_in_threadpool(save_shown, self.engine, job, {
            "quantity": quantity, "term": term, "session": job.session.key, "expires": self.now() + 180,
            "retry_dish": retry_dish, "restaurant_id": restaurant_id,
        })
        if retry_dish:
            reason += ' Say "try one portion" to recheck the same dish.'
        if term:
            reason += f' Say "try elsewhere" to look for {term} at other restaurants.'
        await self.say(job, reason + " Would you like other dishes in your city with the same restrictions?")

    async def recommend(self, job, client, intent, message, hints, restaurant_id=None, preference=None):
        quantity = hints.get("quantity") or _portions(message, intent.action, intent.quantity)
        if quantity is None or (intent.price_limit is not None and intent.price_scope == "unclear" and quantity > 1):
            await self.say(job, "Please confirm the number of portions and whether the price limit is per item or for the whole order.")
            return None
        term = _grounded_term(intent.dish, message, hints)
        if (intent.dish and term is None) or (intent.action == "add" and term is None):
            await self.say(job, "Which exact dish would you like? You can give me its name or catalogue ID.")
            return None
        suggestions = await self.tool(job, client, "find_dishes", query=term, quantity=quantity,
                                      restaurant_id=restaurant_id, **(preference or {}))
        if isinstance(suggestions, Failure):
            if restaurant_id and suggestions.error.code in {"WRONG_CITY", "RESTAURANT_CLOSED", "RESTAURANT_NOT_FOUND"}:
                await self.offer_alternatives(job, quantity, suggestions.error.message, term, restaurant_id=restaurant_id)
                return None
            return suggestions.error.model_dump()
        dishes = suggestions.dishes
        if dishes:
            await run_in_threadpool(save_shown, self.engine, job, {
                "ids": [dish.dish_id for dish in dishes], "quantity": quantity,
                "choices": unique_choices(dishes),
                "session": job.session.key, "expires": self.now() + 180,
            })
        await self.event(job, "recommendations", suggestions.model_dump(mode="json"))
        if not dishes:
            factor = ""
            if suggestions.budget_increase is not None:
                factor = (f" The closest matching cart totals ₹{suggestions.closest_total:,.2f} with {quantity} "
                          f"requested portion(s). It needs ₹{suggestions.budget_increase:,.2f} more in the allowed total.")
            elif suggestions.extra_eta_minutes is not None:
                factor = f" The closest match needs {suggestions.extra_eta_minutes} more estimated minutes."
            reason = "No matching dish fits your current requirements." + factor
            if suggestions.empty_reason == "no_open_cuisine":
                await self.say(job, reason + " No open restaurant in this search matches your cuisine filter. "
                               "Which other cuisine should I check? Your other restrictions still apply.")
                return None
            if not factor:
                scope = "at that restaurant" if restaurant_id else "in your city"
                if suggestions.empty_reason == "no_listing":
                    reason += f" I couldn't find that dish on the open menus {scope}."
                else:
                    reason += f" I checked the menus {scope}."
                reason += f" I kept your filters for {quantity} portion{'s' if quantity != 1 else ''}. Your cart is unchanged."
            if preference and "exclude_name" in preference:
                await self.say(job, "No other dish fits this comparison and your current restrictions. Your cart is unchanged.")
                return None
            if restaurant_id or term:
                retry = term if quantity > 1 and suggestions.budget_increase is not None else None
                listing = term and re.fullmatch(r"D[0-9]{4}", term, re.I)
                await self.offer_alternatives(job, quantity, reason, term if restaurant_id or listing else None,
                                              retry_dish=retry, restaurant_id=restaurant_id)
            else:
                if quantity > 1 and suggestions.budget_increase is not None:
                    next_step = "Try requesting fewer portions with the same budget."
                else:
                    next_step = "Try another dish or cuisine. I'll keep your current restrictions."
                await self.say(job, f"{reason} {next_step}")
            return None
        if intent.action == "add":
            if suggestions.match_count != 1:
                await self.say(job, "More than one dish matches. Choose an exact dish ID before I add it.")
                return None
            current = await self.tool(job, client, "view_cart")
            if isinstance(current, Failure):
                return current.error.model_dump()
            added = await self.tool(job, client, "add_to_cart", dish_id=dishes[0].dish_id, quantity=quantity,
                                    expected_version=current.version, request_id=job.turn_id)
            if isinstance(added, Failure):
                return added.error.model_dump()
            await self.event(job, "cart_updated", added.model_dump(mode="json"))
            await self.say(job, f"Added {quantity} × {dishes[0].name}. Your cart total is ₹{added.total:,.2f}.")
            return None
        first = dishes[0]
        comparison = ""
        if len(dishes) > 1:
            fastest = min(dishes, key=lambda item: item.eta_minutes)
            cheapest = min(dishes, key=lambda item: item.total)
            if fastest.eta_minutes < cheapest.eta_minutes and fastest.total > cheapest.total:
                comparison = (f" Among these, {fastest.name} at {fastest.restaurant_name} saves about "
                              f"{cheapest.eta_minutes - fastest.eta_minutes} min for ₹{fastest.total - cheapest.total:,.2f} "
                              f"more than {cheapest.name} at {cheapest.restaurant_name}.")
        await self.say(job, f"{first.name} at {first.restaurant_name} comes to ₹{first.total:,.2f} "
                            f"for {first.quantity}, with an estimated {first.eta_minutes} minute delivery." + comparison)
        return None

    async def preview(self, job, client, version=None):
        preview = await self.tool(job, client, "preview_order", expected_version=version)
        if isinstance(preview, Failure):
            return preview.error.model_dump()
        approval = {
            "id": uuid4().hex, "session": job.session.key,
            "confirmation_id": preview.confirmation_id, "expires": int(datetime.fromisoformat(preview.expires_at).timestamp()),
        }
        await run_in_threadpool(store_pending, self.engine, job, approval, "preview_ready", {
            **preview.model_dump(mode="json", exclude={"confirmation_id"}), "approval_id": approval["id"], "stage": 1,
        })
        await self.say(job, f"Review your ₹{preview.total:,.2f} order and approve this total to continue.")
        return None

    async def approve(self, job, client):
        pending = job.pending
        result = await self.tool(job, client, "place_order", confirmation_id=pending["confirmation_id"],
                                 high_value_confirmation_id=pending.get("high_value_confirmation_id"))
        if isinstance(result, Failure):
            if result.error.code != "EXTRA_CONFIRMATION_REQUIRED" or result.data is None:
                return result.error.model_dump()
            challenge = result.data
            next_approval = {
                **pending, "id": uuid4().hex, "high_value_confirmation_id": challenge.high_value_confirmation_id,
                "expires": int(datetime.fromisoformat(challenge.expires_at).timestamp()),
            }
            await run_in_threadpool(store_pending, self.engine, job, next_approval, "preview_ready", {
                "stage": 2, "approval_id": next_approval["id"], "total": challenge.total, "expires_at": challenge.expires_at,
            })
            await self.say(job, f"Please confirm the ₹{challenge.total:,.2f} total a second time.")
            return None
        await self.event(job, "order_status", result.model_dump(mode="json"))
        await self.say(job, f"Your simulated order was placed for ₹{result.total:,.2f}.")
        return None
