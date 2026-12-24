"""Register a short-lived, zero-cost review after checking Groq Console. No network calls."""
import argparse
import hashlib
import os
import time

from sqlalchemy import select

from backend.app.db import make_engine, transaction
from backend.app.groq import FreeReview, GroqAdapter, MODELS
from backend.app.web_tables import inference_accounts as accounts, inference_reservations as ledger
from pydantic import SecretStr


def register(engine, adapter):
    with transaction(engine, write=True) as connection:
        account = connection.execute(select(accounts).where(
            accounts.c.id == adapter.account_id).with_for_update()).mappings().one_or_none()
        if connection.scalar(select(ledger.c.attempt_id).where(
                ledger.c.account_id == adapter.account_id, ledger.c.settled_micro.is_(None)).limit(1)):
            raise ValueError("Reconcile outstanding Groq requests before renewing the review.")
        expiry = adapter.config.expires_at
        if account:
            if (account["model"] != adapter.model or account["mode"] != "live" or not account["enabled"]
                    or not account["no_overage"] or account["rate_version"] != adapter.rate_version
                    or any(account[k] for k in ("input_micro_per_million", "output_micro_per_million",
                                               "extra_micro", "lifetime_limit_micro", "screening_limit_micro"))):
                raise ValueError("Existing account requires manual review.")
            connection.execute(accounts.update().where(accounts.c.id == adapter.account_id).values(verified_until=expiry))
        else:
            connection.execute(accounts.insert().values(id=adapter.account_id, mode="live", model=adapter.model,
                rate_version=adapter.rate_version, input_micro_per_million=0, output_micro_per_million=0,
                extra_micro=0, lifetime_limit_micro=0, screening_limit_micro=0, verified_until=expiry,
                no_overage=True, enabled=True))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("--verified-free-no-billing", action="store_true", required=True)
    parser.add_argument("--protected-until", type=int, help="Verified production protection deadline in Unix seconds.")
    parser.add_argument("--verified-provider-block", action="store_true")
    parser.add_argument("--limits", type=int, nargs=4, metavar=("RPM", "RPD", "TPM", "TPD"), required=True)
    args = parser.parse_args()
    production = os.getenv("TWIGGY_ENV") == "production"
    if production != (args.protected_until is not None) or production != args.verified_provider_block:
        parser.error("Production requires both a protection deadline and verified provider block.")
    key = "TWIGGY_GROQ_PROD_KEY" if production else "GROQ_API_KEY"
    if not os.getenv(key) or not os.getenv("TWIGGY_DATABASE_URL"):
        parser.error("A project key and a migrated persistent ledger are required.")
    rpm, rpd, tpm, tpd = args.limits
    raw = os.environ[key]
    if production and raw == os.getenv("GROQ_API_KEY"):
        parser.error("Use a separate production key.")
    review = FreeReview(plan="free", billing_enabled=False, verified_at=int(time.time()), model=args.model,
                        protected_until=args.protected_until, charges_blocked=True if production else None,
                        key_sha256=hashlib.sha256(raw.encode()).hexdigest(), rpm=rpm, rpd=rpd, tpm=tpm, tpd=tpd)
    register(make_engine(), GroqAdapter(review, SecretStr(raw)))
    print(review.model_dump_json())


if __name__ == "__main__":
    main()
