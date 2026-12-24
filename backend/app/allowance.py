"""Private operator policy, integer micro-USD. No network or provider credentials."""
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Allowance(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    opening: int
    buffer: int
    ceiling: int
    comparison: int
    development: int
    official: int
    regression: int
    production: int

    @model_validator(mode="after")
    def validate_partition(self):
        if min(self.model_dump().values()) < 0 or self.opening < self.ceiling + self.buffer:
            raise ValueError("Invalid protected balance")
        if self.comparison + self.development + self.official + self.regression + self.production != self.ceiling:
            raise ValueError("Allocations must partition the lifetime ceiling")
        return self

    def partition(self, production):
        return self.production if production else self.ceiling - self.production


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    limits: Allowance
    checked_at: int
    balance: int = Field(ge=0)
    other_settled: int = Field(ge=0)
    account_verified: bool
    charges_blocked: bool
    # Only a separately approved, credit-protected production window may outlive a batch.
    protected_until: int | None = None
    paid_until: int | None = None

    def current(self, now, production):
        if now < self.checked_at or not self.account_verified:
            return False
        if self.paid_until is not None:
            return (production and not self.charges_blocked and self.protected_until is None
                    and now + 60 < self.paid_until <= self.checked_at + 40 * 86400)
        if self.protected_until is None:
            return now - self.checked_at < 3600
        return (production and self.charges_blocked
                and now + 60 < self.protected_until <= self.checked_at + 40 * 86400)

    def permits(self, now, production, purpose, totals, maximum, *, allow_charges=False):
        policy = self.limits
        valid = {"production"} if production else {"development", "official", "comparison", "regression"}
        paid = allow_charges and (not production or self.paid_until is not None)
        if (not self.current(now, production) or (not self.charges_blocked and not paid)
                or purpose not in valid or not set(totals) <= valid):
            return False
        spent = sum(totals.values())
        partition = policy.partition(production)
        other = policy.ceiling - partition
        # Ring-fence the full unspent sibling partition, even if it is offline.
        if self.other_settled > other or (not paid and self.balance < policy.opening - spent - self.other_settled):
            return False
        return (spent + maximum <= partition
                and totals.get(purpose, 0) + maximum <= getattr(policy, purpose))
