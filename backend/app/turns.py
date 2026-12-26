import json
from dataclasses import dataclass
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import Field, model_validator
from sqlalchemy import select

from backend.app.browser import BrowserSession
from backend.app.constraints import Rules, merge_rules, safety_rules
from backend.app.contract import OpaqueId, StrictModel
from backend.app.db import cart_items, carts, confirmations, dishes, profiles, transaction, upsert
from backend.app.identity import digest
from backend.app.web_tables import conversations, order_constraints, turn_events, turns


LEASE_SECONDS = 90


class UserAction(StrictModel):
    type: Literal["approve", "stop"]
    approval_id: OpaqueId | None = None

    @model_validator(mode="after")
    def approval_id_required(self):
        if (self.type == "approve") != (self.approval_id is not None):
            raise ValueError("An approval reference is required only for approval.")
        return self


class TurnRequest(StrictModel):
    conversation_id: OpaqueId | None = None
    client_turn_id: OpaqueId
    text: Annotated[str, Field(min_length=1, max_length=1000, pattern=r"\S")] | None = None
    action: UserAction | None = None
    quick_command: bool = False

    @model_validator(mode="after")
    def one_input(self):
        if (self.text is None) == (self.action is None):
            raise ValueError("Provide text or an explicit action.")
        if self.quick_command and self.text is None:
            raise ValueError("Quick commands require text.")
        return self


@dataclass(frozen=True)
class TurnJob:
    turn_id: str
    conversation_id: str
    session: BrowserSession
    request: TurnRequest
    pending: dict | None
    interrupted_approval: bool


def _write_event(connection, turn_id, kind, payload):
    sequence = connection.scalar(turns.update().where(
        turns.c.id == turn_id, turns.c.state == "running",
    ).values(event_seq=turns.c.event_seq + 1).returning(turns.c.event_seq))
    if sequence is not None:
        connection.execute(turn_events.insert().values(
            turn_id=turn_id, sequence=sequence, kind=kind, payload=payload,
        ))
    return sequence is not None


def _end_turn(connection, turn_id, error=None):
    if error:
        _write_event(connection, turn_id, "error", error)
    if _write_event(connection, turn_id, "done", {"ok": error is None}):
        connection.execute(turns.update().where(turns.c.id == turn_id).values(state="failed" if error else "done"))


def end_turn(engine, turn_id, error=None):
    with transaction(engine, write=True) as connection:
        _end_turn(connection, turn_id, error)


def add_event(engine, turn_id, kind, payload):
    with transaction(engine, write=True) as connection:
        if not _write_event(connection, turn_id, kind, payload):
            raise RuntimeError("This turn is no longer active.")


def _owned_conversation(connection, owner):
    return connection.execute(select(conversations).where(conversations.c.user_id == owner)).mappings().one_or_none()


def _lock_profile(connection, owner):
    return connection.execute(select(profiles).where(profiles.c.user_id == owner).with_for_update()).mappings().one()


def _current_rules(connection, owner):
    return Rules.model_validate(connection.scalar(select(order_constraints.c.rules).where(
        order_constraints.c.user_id == owner,
    )) or {})


def _apply_rules(connection, owner, incoming):
    previous = _current_rules(connection, owner)
    current = merge_rules(previous, incoming)
    if current != previous:
        statement = upsert(connection, order_constraints).values(user_id=owner, rules=current.model_dump(mode="json"))
        connection.execute(statement.on_conflict_do_update(
            index_elements=[order_constraints.c.user_id], set_={"rules": statement.excluded.rules},
        ))
        connection.execute(profiles.update().where(profiles.c.user_id == owner).values(version=profiles.c.version + 1))
    return current


def _invalidate_pending(connection, conversation, now):
    pending = conversation["pending"]
    if pending:
        connection.execute(confirmations.update().where(
            confirmations.c.digest == digest(pending["confirmation_id"]),
            confirmations.c.user_id == conversation["user_id"], confirmations.c.consumed_at.is_(None),
        ).values(superseded_at=now))
        connection.execute(conversations.update().where(conversations.c.id == conversation["id"]).values(pending=None))


def enqueue(engine, session, args, now):
    canonical = args.model_dump(mode="json", exclude={"conversation_id", "client_turn_id"})
    if not args.quick_command:
        # Preserve the stored request fingerprint for earlier clients and approval actions.
        canonical.pop("quick_command")
    fingerprint = digest(json.dumps(canonical, sort_keys=True))
    with transaction(engine, write=True) as connection:
        _lock_profile(connection, session.owner)
        conversation = _owned_conversation(connection, session.owner)
        if args.conversation_id is not None and (not conversation or conversation["id"] != args.conversation_id):
            raise HTTPException(404, "Conversation not found.")
        if conversation is None:
            connection.execute(conversations.insert().values(
                id=uuid4().hex, user_id=session.owner, shown=[],
            ))
            conversation = _owned_conversation(connection, session.owner)
        cid = conversation["id"]
        previous = connection.execute(select(turns).where(
            turns.c.conversation_id == cid, turns.c.client_id == args.client_turn_id,
        )).mappings().one_or_none()
        if previous:
            if previous["request_digest"] != fingerprint:
                raise HTTPException(409, "This client turn ID has already been used.")
            return previous["id"], cid, None
        active = connection.execute(select(turns).where(
            turns.c.conversation_id == cid, turns.c.state == "running",
        ).with_for_update()).mappings().one_or_none()
        if active and now < active["lease_until"]:
            raise HTTPException(409, "Wait for the current turn to finish.")
        if active:
            record_interruption(connection, active["id"])
        pending = conversation["pending"]
        approval = args.action is not None and args.action.type == "approve"
        if approval and (not pending or pending["id"] != args.action.approval_id
                         or pending["session"] != session.key or pending["expires"] <= now):
            raise HTTPException(409, "Approval is unavailable or expired. Review a new preview.")
        if approval:
            # Claim the local approval before starting an external request. A reconnect cannot use it twice.
            connection.execute(conversations.update().where(conversations.c.id == cid).values(pending=None))
        else:
            _invalidate_pending(connection, conversation, now)
        if args.text is not None:
            _apply_rules(connection, session.owner, safety_rules(args.text))
        turn_id = uuid4().hex
        connection.execute(turns.insert().values(
            id=turn_id, conversation_id=cid, client_id=args.client_turn_id, request_digest=fingerprint,
            session_digest=session.key, state="running", lease_until=now + LEASE_SECONDS, event_seq=0,
        ))
        return turn_id, cid, TurnJob(turn_id, cid, session, args, pending if approval else None, bool(pending))


def record_interruption(connection, turn_id):
    _end_turn(connection, turn_id, {
        "code": "TURN_INTERRUPTED", "message": "The turn was interrupted. Check the cart or order before retrying.",
    })


def get_turn_events(engine, owner, turn_id, after, now):
    # Read state before events so a concurrently committed final event cannot be skipped.
    def read(connection):
        state = connection.execute(select(turns.c.state, turns.c.lease_until).join(
            conversations, conversations.c.id == turns.c.conversation_id,
        ).where(turns.c.id == turn_id, conversations.c.user_id == owner)).one_or_none()
        if state is None:
            raise HTTPException(404, "Turn not found.")
        if state.state == "running" and state.lease_until <= now:
            return None
        events = connection.execute(select(turn_events).where(
            turn_events.c.turn_id == turn_id, turn_events.c.sequence > after,
        ).order_by(turn_events.c.sequence)).mappings().all()
        return state.state, events

    with transaction(engine) as connection:
        result = read(connection)
    if result is not None:
        return result
    with transaction(engine, write=True) as connection:
        record_interruption(connection, turn_id)
        return read(connection)


def last_order_lines(engine, owner):
    """Return only this customer's latest active receipt lines for a read-only lookup."""
    from backend.app.db import orders, order_items

    with engine.connect() as connection:
        latest = select(orders.c.id).where(
            orders.c.user_id == owner, orders.c.cancelled_at.is_(None)
        ).order_by(orders.c.placed_at.desc(), orders.c.id.desc()).limit(1).scalar_subquery()
        return connection.execute(select(order_items.c.dish_id, order_items.c.quantity)
                                  .where(order_items.c.order_id == latest)).all()


def usual_line(engine, owner, restaurant_id=None):
    """Most frequent dish and its latest paid unit price, isolated to one owner."""

    from sqlalchemy import func
    from backend.app.db import orders, order_items

    scope = [orders.c.user_id == owner, orders.c.cancelled_at.is_(None)]
    if restaurant_id:
        scope.append(order_items.c.dish_id.in_(
            select(dishes.c.id).where(dishes.c.restaurant_id == restaurant_id)))
    with engine.connect() as connection:
        frequent = (select(order_items.c.dish_id).join(
            orders, orders.c.id == order_items.c.order_id,
        ).where(*scope)
            .group_by(order_items.c.dish_id)
            .order_by(func.count().desc(), func.max(orders.c.placed_at).desc(), order_items.c.dish_id)
            .limit(1).scalar_subquery())
        return connection.execute(select(
            order_items.c.dish_id, order_items.c.name, order_items.c.unit_price_paise,
        ).join(orders, orders.c.id == order_items.c.order_id).where(
            orders.c.user_id == owner, orders.c.cancelled_at.is_(None), order_items.c.dish_id == frequent,
        ).order_by(orders.c.placed_at.desc(), orders.c.id.desc()).limit(1)).first()


def frequent_dish(engine, owner, restaurant_id=None):
    line = usual_line(engine, owner, restaurant_id)
    return line.dish_id if line else None


def context_for_turn(engine, owner):
    with transaction(engine) as connection:
        profile = connection.execute(select(profiles).where(profiles.c.user_id == owner)).mappings().one()
        rules = _current_rules(connection, owner)
        conversation = _owned_conversation(connection, owner)
        lines = connection.execute(select(
            cart_items.c.dish_id, dishes.c.name, cart_items.c.quantity,
        ).select_from(cart_items.join(carts).join(dishes, dishes.c.id == cart_items.c.dish_id)).where(
            carts.c.user_id == owner, carts.c.closed_at.is_(None),
        ).order_by(cart_items.c.dish_id).limit(25)).mappings()
        return {"city": profile["city"], "diet": profile["diet"], "rules": rules.model_dump(mode="json"),
                "cart": [dict(line) for line in lines], "allergens": profile["allergens"],
                "budget_paise": profile["budget_paise"],
                "shown": conversation["shown"]}


def save_intent_rules(engine, job, rules):
    with transaction(engine, write=True) as connection:
        profile = _lock_profile(connection, job.session.owner)
        return _apply_rules(connection, job.session.owner, rules), profile["city"]


def save_shown(engine, job, dishes):
    with transaction(engine, write=True) as connection:
        connection.execute(conversations.update().where(
            conversations.c.id == job.conversation_id, conversations.c.user_id == job.session.owner,
        ).values(shown=dishes))


def store_pending(engine, job, pending, event, payload):
    with transaction(engine, write=True) as connection:
        _lock_profile(connection, job.session.owner)
        if not _write_event(connection, job.turn_id, event, payload):
            raise RuntimeError("Turn ended before approval could be presented.")
        connection.execute(conversations.update().where(
            conversations.c.id == job.conversation_id, conversations.c.user_id == job.session.owner,
        ).values(pending=pending))
