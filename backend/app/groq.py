"""Groq Free only. Review the organization in the console before creating a grant."""
import hashlib
import json
import os
import time
from typing import Literal

import httpx2
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator
from sqlalchemy import select

from backend.app.constraints import Intent
from backend.app.inference import InferenceReply, InferenceUnavailable, Usage
from backend.app.web_tables import inference_reservations as ledger


API = "https://api.groq.com/openai/v1"
MODELS = ("openai/gpt-oss-20b", "openai/gpt-oss-120b")
VERSION = "groq-free-strict-1"


class FreeReview(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    plan: Literal["free"]
    billing_enabled: Literal[False]
    key_sha256: str = Field(pattern="^[0-9a-f]{64}$")
    verified_at: int
    model: Literal["openai/gpt-oss-20b", "openai/gpt-oss-120b"]
    rpm: int = Field(ge=1, le=10)
    rpd: int = Field(ge=1, le=100)
    tpm: int = Field(ge=1024, le=8000)
    tpd: int = Field(ge=1024, le=200000)
    input_cap: Literal[131072] = 131072
    protected_until: int | None = None
    charges_blocked: Literal[True] | None = None

    @model_validator(mode="after")
    def validate_window(self):
        if self.protected_until is None:
            if self.charges_blocked is not None:
                raise ValueError("Missing protection deadline.")
        elif not self.charges_blocked or not 3600 < self.protected_until - self.verified_at <= 40 * 86400:
            raise ValueError("A protected production review requires a verified cutoff within 40 days.")
        return self

    @property
    def expires_at(self):
        return self.protected_until or self.verified_at + 3600

    def fresh(self, now):
        return self.verified_at <= now < self.expires_at - 60


def strict_schema():
    # Keep generation within the provider subset. Intent validates every bound locally.
    properties = {}
    for name, field in Intent.model_json_schema()["properties"].items():
        base = field.get("anyOf", [field])[0]
        item = {k: base[k] for k in ("type", "enum", "items") if k in base}
        if "items" in item:
            item["items"] = {k: v for k, v in item["items"].items() if k in ("type", "enum")}
        if "anyOf" in field:
            item = {"anyOf": [item, {"type": "null"}]}
        properties[name] = item
    return {"type": "object", "additionalProperties": False, "properties": properties,
            "required": list(properties)}


class GroqAdapter:
    mode = "live"
    rate_version = VERSION

    def __init__(self, config, key, *, transport=None):
        raw = key.get_secret_value()
        if not raw or hashlib.sha256(raw.encode()).hexdigest() != config.key_sha256:
            raise ValueError("Unreviewed credential.")
        self.config, self._key, self._transport = config, key, transport
        self.model = config.model
        self.account_id = "groq-free-" + self.model.split("/")[-1]
        if config.protected_until is not None:
            self.account_id += "-production"

    def verified(self, account, now, bucket):
        return (self.config.fresh(now) and account["verified_until"] > now + 60
                and account["rate_version"] == VERSION and account["model"] == self.model
                and all(account[k] == 0 for k in ("input_micro_per_million", "output_micro_per_million",
                                                "extra_micro", "lifetime_limit_micro", "screening_limit_micro")))

    def input_token_upper_bound(self, payload):
        return self.config.input_cap

    def delay(self, connection, now):
        # Called under the account lock at reservation. Never overlap unknown token usage.
        rows = connection.execute(select(ledger).where(
            ledger.c.account_id == self.account_id, ledger.c.created_at > now - 86400,
        ).order_by(ledger.c.created_at)).mappings().all()
        if any(r["settled_micro"] is None for r in rows):
            raise InferenceUnavailable("Pending Groq usage requires reconciliation.")
        def tokens(batch):
            return sum(r["input_used"] + r["output_used"] for r in batch)
        config = self.config
        if len(rows) >= config.rpd or tokens(rows) + config.tpm > config.tpd:
            raise InferenceUnavailable("Groq daily quota unavailable.")
        # Pace using measured usage plus headroom for the next structured turn.
        # The provider remains authoritative and a 429 stops dispatch without retries.
        recent = [r for r in rows if r["created_at"] > now - 61]
        if recent and (len(recent) >= config.rpm or tokens(recent) + 3000 > config.tpm):
            return recent[0]["created_at"] + 61 - now
        return 0

    async def extract(self, payload, max_output_tokens):
        data = json.loads(payload)
        instructions = data["instructions"].replace("Omit absent optional fields.",
            "Supply every field. Use null for absent nullable fields, [] for missing lists, "
            "false for missing flags and unclear for unspecified price scope.")
        request = {
            "model": self.model, "temperature": 0, "max_completion_tokens": max_output_tokens,
            "reasoning_effort": "low", "include_reasoning": False, "stream": False,
            "messages": [{"role": "system", "content": instructions},
                         {"role": "user", "content": json.dumps({"message": data["message"], "state": data["state"]},
                                                                   ensure_ascii=False)}],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "intent", "strict": True, "schema": strict_schema()}},
        }
        async with httpx2.AsyncClient(timeout=20, follow_redirects=False, trust_env=False, transport=self._transport,
                                      headers={"Authorization": "Bearer " + self._key.get_secret_value()}) as client:
            models = await client.get(API + "/models")
            models.raise_for_status()
            if not any(m.get("id") == self.model and m.get("active", True) is True for m in models.json()["data"]):
                raise ValueError("Groq model unavailable.")
            if not self.config.fresh(time.time()):
                raise ValueError("Free plan review expired.")
            async with client.stream("POST", API + "/chat/completions", json=request) as response:
                response.raise_for_status()
                for header, limit in (("requests", self.config.rpd), ("tokens", self.config.tpm)):
                    if int(response.headers["x-ratelimit-limit-" + header]) != limit:
                        raise ValueError("Groq quota changed.")
                raw = bytearray()
                async for chunk in response.aiter_bytes():
                    raw.extend(chunk)
                    if len(raw) > 131072:
                        raise ValueError("Oversized completion.")
        result = json.loads(raw)
        usage = result["usage"]
        counts = [usage[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens")]
        if (result["model"] != self.model or any(type(n) is not int or n < 0 for n in counts)
                or not counts[0] or sum(counts[:2]) != counts[2]):
            raise ValueError("Unreconciled Groq usage.")
        content = ""
        choices = result.get("choices") or []
        if len(choices) == 1 and choices[0].get("finish_reason") == "stop":
            message = choices[0].get("message") or {}
            if (message.get("role") == "assistant" and isinstance(message.get("content"), str)
                    and not any(message.get(k) for k in ("tool_calls", "function_call", "refusal", "executed_tools"))):
                try:
                    parsed = json.loads(message["content"])
                    if isinstance(parsed, dict) and parsed.keys() == Intent.model_fields.keys():
                        content = message["content"]
                except ValueError:
                    pass
        return InferenceReply(content, Usage(*counts[:2]))


def configured_adapter():
    if os.getenv("TWIGGY_INFERENCE") != "groq-free":
        return None
    try:
        review = FreeReview.model_validate_json(os.environ["TWIGGY_GROQ_REVIEW"])
        production = os.getenv("TWIGGY_ENV") == "production"
        if production != (review.protected_until is not None):
            return None
        key = "TWIGGY_GROQ_PROD_KEY" if production else "GROQ_API_KEY"
        if production and os.environ[key] == os.getenv("GROQ_API_KEY"):
            return None
        if review.fresh(time.time()):
            return GroqAdapter(review, SecretStr(os.environ[key]))
    except (ValueError, KeyError):
        pass
    return None
