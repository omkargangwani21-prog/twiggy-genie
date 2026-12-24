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

    def permits(self, now, production, purpose, totals, maximum, *, allow_charges=False):
        policy = self.limits
        valid = {"production"} if production else {"development", "official", "comparison", "regression"}
        if (not self.account_verified or not self.charges_blocked  and not (allow_charges and not production)or not 0 <= now - self.checked_at < 3600
                or purpose not in valid or not set(totals) <= valid):
            return False
        spent = sum(totals.values())
        partition = policy.partition(production)
        other = policy.ceiling - partition
        # Ring-fence the full unspent sibling partition, even if it is offline.
        if self.other_settled > other or (not allow_charges or production) and self.balance < policy.opening - spent - self.other_settled:
            return False
        return (spent + maximum <= partition
                and totals.get(purpose, 0) + maximum <= getattr(policy, purpose))
