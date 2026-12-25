"""One explicitly verified shared endpoint. No provider discovery, retries or fallback."""
import hashlib
import json
import logging
import os
from typing import Literal

import httpx2
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import func, select

from backend.app.allowance import Review
from backend.app.inference import InferenceReply, Usage


ENDPOINT = "https://api.tokenfactory.nebius.com/v1/chat/completions"


class VerifiedModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    account_id: Literal["nebius-dev", "nebius-production"]
    model: str = Field(pattern=r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$", max_length=100)
    rate_version: str = Field(min_length=1, max_length=80)
    key_sha256: str = Field(pattern="^[0-9a-f]{64}$")
    input_micro_per_million: int = Field(ge=0)
    output_micro_per_million: int = Field(ge=0)
    # Reserve the entire verified provider input capacity, including chat templating.
    input_cap: int = Field(ge=1, le=1_048_576)
    credit_expires: int | None
    pricing_expires: int
    no_overage: bool
    paid_development: bool = False
    paid_production: bool = False
    completion_includes_reasoning: Literal[True]
    shared_endpoint: Literal[True]
    user_confirmed: Literal[True]
    review: Review | None = None


class NebiusAdapter:
    mode = "live"

    def __init__(self, config: VerifiedModel, key: SecretStr, *, transport=None):
        if not key.get_secret_value() or hashlib.sha256(key.get_secret_value().encode()).hexdigest() != config.key_sha256:
            raise ValueError("Credential does not match the reviewed configuration.")
        self.config, self._key, self._transport = config, key, transport
        self.account_id, self.model, self.rate_version = config.account_id, config.model, config.rate_version
        self.allows_paid_development = (config.account_id == "nebius-dev" and config.paid_development and not config.no_overage)
        self.allows_paid_production = (config.account_id == "nebius-production" and config.paid_production
                                       and not config.paid_development and not config.no_overage)

    def verified(self, account, now, bucket):
        config = self.config
        dev = self.account_id == "nebius-dev"
        paid = (self.allows_paid_development or self.allows_paid_production) and not account["no_overage"]
        credit = not config.paid_production and not config.paid_development and config.no_overage and account["no_overage"] and config.credit_expires is not None and config.credit_expires > now + 60
        return (
            min(config.pricing_expires, account["verified_until"]) > now + 60
            and account["input_micro_per_million"] == config.input_micro_per_million
            and account["output_micro_per_million"] == config.output_micro_per_million
            and account["extra_micro"] == 0
            and config.review is not None
            and account["lifetime_limit_micro"] <= config.review.limits.partition(not dev)
            and config.review.current(now, not dev)
            and (not config.paid_production or (
                self.allows_paid_production and config.review.paid_until is not None
                and config.review.paid_until <= min(config.pricing_expires, account["verified_until"])
                and config.review.limits.production <= 14_000_000
            ))
            and (config.review.protected_until is None or (
                credit and not dev and config.review.protected_until <= min(
                    config.pricing_expires, config.credit_expires, account["verified_until"]
                )
            ))
            and ((paid and not config.review.charges_blocked) or (credit and config.review.charges_blocked))
            and (bucket != "screening" or dev)
        )

    def input_token_upper_bound(self, payload):
        return self.config.input_cap

    def initialize_production_ledger(self, engine, now):
        """Create the initial row once. Restart must preserve spending and emergency stops."""
        from backend.app.db import transaction, upsert
        from backend.app.web_tables import inference_accounts as accounts, inference_reservations as ledger

        if not self.allows_paid_production or self.config.review is None:
            return
        config = self.config
        row = dict(id=self.account_id, mode="live", model=self.model, rate_version=self.rate_version,
                   input_micro_per_million=config.input_micro_per_million,
                   output_micro_per_million=config.output_micro_per_million, extra_micro=0,
                   lifetime_limit_micro=config.review.limits.production, screening_limit_micro=0,
                   verified_until=config.review.paid_until, enabled=True, no_overage=False)
        if self.verified(row, now, "normal"):
            with transaction(engine, write=True) as connection:
                connection.execute(upsert(connection, accounts).values(**row).on_conflict_do_nothing(
                    index_elements=[accounts.c.id]))
                pending = ledger.c.settled_micro.is_(None)
                totals = connection.execute(select(
                    func.count().label("requests"),
                    func.coalesce(func.sum(ledger.c.input_used), 0).label("input_tokens"),
                    func.coalesce(func.sum(ledger.c.output_used), 0).label("output_tokens"),
                    func.coalesce(func.sum(ledger.c.settled_micro), 0).label("settled_micro"),
                    func.count().filter(pending).label("pending"),
                    func.coalesce(func.sum(ledger.c.held_micro).filter(pending), 0).label("held_micro"),
                ).where(ledger.c.account_id == self.account_id)).mappings().one()
            # PostgreSQL SUM(bigint) returns Decimal, even for whole microdollars.
            summary = {name: int(value) for name, value in totals.items()}
            logging.getLogger("uvicorn.error").info("Production usage %s", json.dumps(summary))

    async def extract(self, payload, max_output_tokens):
        data = json.loads(payload)
        schema = data.pop("schema")
        instructions = data.pop("instructions")
        request = {
            "model": self.model, "temperature": 0, "max_tokens": max_output_tokens,
            "stream": False, "n": 1,
            "messages": [{"role": "system", "content": instructions},
                         {"role": "user", "content": json.dumps(data, ensure_ascii=False)}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "intent", "schema": schema}},
        }
        async with httpx2.AsyncClient(timeout=20, follow_redirects=False, trust_env=False,
                                      transport=self._transport) as client:
            async with client.stream("POST", ENDPOINT, json=request, headers={
                "Authorization": "Bearer " + self._key.get_secret_value(),
                "Accept-Encoding": "identity",
            }) as response:
                response.raise_for_status()
                raw = bytearray()
                async for chunk in response.aiter_bytes():
                    raw.extend(chunk)
                    if len(raw) > 131072:
                        raise ValueError("Oversized provider response.")
        result = json.loads(raw)
        if result.get("model") != self.model:
            raise ValueError("Provider model requires billing reconciliation.")
        usage = result["usage"]
        incoming, outgoing = usage["prompt_tokens"], usage["completion_tokens"]
        if (type(incoming) is not int or incoming <= 0 or type(outgoing) is not int or outgoing < 0
                or type(usage.get("total_tokens")) is not int
                or usage.get("total_tokens") != incoming + outgoing):
            raise ValueError("Unreconciled provider usage.")
        # Even refused or truncated completions consume tokens. Settle before rejecting the intent.
        content = ""
        choices = result.get("choices") or []
        if len(choices) == 1:
            choice = choices[0]
            message = choice.get("message") or {}
            if (choice.get("finish_reason") == "stop" and message.get("role") == "assistant"
                    and not any(message.get(k) for k in ("tool_calls", "function_call", "refusal"))
                    and isinstance(message.get("content"), str)):
                content = message["content"]
        return InferenceReply(content, Usage(incoming, outgoing))


def configured_adapter():
    if os.getenv("TWIGGY_INFERENCE") != "nebius":
        return None
    try:
        config = VerifiedModel.model_validate_json(os.environ["TWIGGY_VERIFIED_MODEL"])
        production = os.getenv("TWIGGY_ENV") == "production"
        if config.account_id != ("nebius-production" if production else "nebius-dev"):
            return None
        key_name = "TWIGGY_NEBIUS_PROD_KEY" if production else "TWIGGY_NEBIUS_DEV_KEY"
        if min(config.input_micro_per_million, config.output_micro_per_million) <= 0:
            return None
        return NebiusAdapter(config, SecretStr(os.environ[key_name]))
    except (KeyError, ValueError):
        return None
