import re
import time
from functools import cached_property
from datetime import datetime
from uuid import uuid4

import anyio
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from backend.app.agent_mcp import agent_mcp, call_agent_tool
from backend.app.browser import session_by_digest
from backend.app.constraints import Intent, NUMBER_WORDS, QUANTITY_PATTERN, contains_phrase, intent_rules, stop_requested
from backend.app.contract import Failure
from backend.app.grounding import evidence, menu_evidence, resolve
from backend.app.inference import InferenceUnavailable
from backend.app.turns import frequent_dish, add_event, context_for_turn, end_turn, save_intent_rules, save_shown, store_pending


EXPLICIT_COMMANDS = {
    "add": r"(?:please\s+)?(?:add|put)\b",
    "set_quantity": r"(?:please\s+)?(?:(?:haan|yes)[,\s]+(?:but|lekin)\s+)?"
                    r"(?:(?:make|set|change)\b|" + QUANTITY_PATTERN + r"\s+kar\s+do\b)",
    "remove": r"(?:please\s+)?(?:remove|delete|take out)\b",
    "replace": r"(?:please\s+)?(?:replace|swap|substitute)\b",
    "preview": r"(?:please\s+)?(?:preview|checkout|review|place (?:my|the) order|show (?:me )?(?:the )?total)\b",
}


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
            names = {name.split(" (")[0].casefold() for name in conn.scalars(select(dishes.c.name).distinct())}
            cuisines = {s.casefold() for s in conn.scalars(select(restaurants.c.cuisine).distinct())}
        # A two-word trailing phrase can identify a regional variant without its prefix.
        names.update({" ".join(name.split()[-2:]) for name in names if len(name.split()) >= 3})
        return names, cuisines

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

    async def interpret(self, job):
        message = job.request.text.strip()
        state = await run_in_threadpool(context_for_turn, self.engine, job.session.owner)
        state["review_interrupted"] = job.interrupted_approval
        explicit = hints = evidence(message, state["shown"])
        if self.inference.enabled and not job.request.quick_command and not hints.get("action"):
            terms = await run_in_threadpool(lambda: self.menu_terms)
            hints = menu_evidence(message, hints, *terms)
        history_request = re.fullmatch(
            r"(?:(?:show|suggest|find|recommend)(?: me)? )?(?:my usual(?: dish)?|my most ordered dish|what do i usually order)[?.!]*",
            message.casefold(),
        )
        if history_request:
            previous = await run_in_threadpool(frequent_dish, self.engine, job.session.owner)
            if not previous:
                await self.say(job, "I don't have any non-cancelled orders to go on. Which dish would you like?")
                return
            # Resolve history on the server. Never send order history to the provider.
            hints = {"action": "search", "dish": previous, "quantity": 1}
        state["evidence"] = hints
        if state["shown"]:
            await run_in_threadpool(save_shown, self.engine, job, [])
        if self.inference.enabled and not job.request.quick_command and not history_request:
            intent = await self.inference.extract(job.session.owner, job.turn_id, message, state)
            if intent.action == "clarify":
                # A partial catalogue match cannot settle an ambiguous instruction.
                hints = explicit
        elif hints.get("action"):
            intent = Intent(action="clarify")
        else:
            raise InferenceUnavailable("Try looking up a dish by catalogue ID or use the menu to browse by name.")
        intent = resolve(intent, message, hints)
        if history_request:
            message = previous
            await self.say(job, "Checking a dish from your past orders against your current preferences.")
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
        if (intent.action in EXPLICIT_COMMANDS and hints.get("action") != intent.action
                and not re.match(EXPLICIT_COMMANDS[intent.action], message.casefold())):
            await self.say(job, "Please state the cart or checkout action you want explicitly.")
            return None
        if intent.action in {"stop", "clarify"}:
            await self.say(job, "Checkout is stopped." if intent.action == "stop" else "Which dish and quantity would you like?")
            return None
        async with agent_mcp(self.engine, job.session, self.now, self.transport) as client:
            if intent.action in {"search", "add"}:
                return await self.recommend(job, client, intent, message, hints)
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

    async def recommend(self, job, client, intent, message, hints):
        quantity = hints.get("quantity") or _portions(message, intent.action, intent.quantity)
        if quantity is None or (intent.price_limit is not None and intent.price_scope == "unclear" and quantity > 1):
            await self.say(job, "Please confirm the number of portions and whether the price limit is per item or for the whole order.")
            return None
        term = _grounded_term(intent.dish, message, hints)
        if (intent.dish and term is None) or (intent.action == "add" and term is None):
            await self.say(job, "Which exact dish would you like? You can give me its name or catalogue ID.")
            return None
        suggestions = await self.tool(job, client, "find_dishes", query=term, quantity=quantity)
        if isinstance(suggestions, Failure):
            return suggestions.error.model_dump()
        dishes = suggestions.dishes
        await run_in_threadpool(save_shown, self.engine, job, [dish.dish_id for dish in dishes])
        await self.event(job, "recommendations", suggestions.model_dump(mode="json"))
        if not dishes:
            factor = ""
            if suggestions.budget_increase is not None:
                factor = (f" The closest matching cart totals ₹{suggestions.closest_total:,.2f} with {quantity} "
                          f"requested portion(s). It needs ₹{suggestions.budget_increase:,.2f} more in the allowed total.")
            elif suggestions.extra_eta_minutes is not None:
                factor = f" The closest match needs {suggestions.extra_eta_minutes} more estimated minutes."
            await self.say(job, "No matching dish fits your current requirements." + factor)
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
        await self.say(job, f"{first.name} at {first.restaurant_name} comes to ₹{first.total:,.2f} "
                            f"for {first.quantity}, with an estimated {first.eta_minutes} minute delivery.")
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
