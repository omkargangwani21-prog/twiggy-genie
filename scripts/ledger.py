"""Operator-only status, manual reconciliation and emergency suspension."""
import argparse
import json
import os
from pathlib import Path

from sqlalchemy import func, select

from backend.app.allowance import Allowance
from backend.app.db import make_engine, transaction
from backend.app.web_tables import inference_accounts as accounts, inference_reservations as ledger


def inspect_account(engine, production, *, halt=False, review=None):
    account_id = "nebius-production" if production else "nebius-dev"
    with transaction(engine, write=True) as conn:
        account = conn.execute(select(accounts).where(accounts.c.id == account_id)
                               .with_for_update()).mappings().one()
        rows = conn.execute(select(
            ledger.c.purpose, func.sum(ledger.c.settled_micro), func.sum(ledger.c.held_micro)
            .filter(ledger.c.settled_micro.is_(None)), func.sum(ledger.c.input_used),
            func.sum(ledger.c.output_used),
        ).where(ledger.c.account_id == account_id).group_by(ledger.c.purpose)).all()
        totals = {str(k): dict(settled=int(s or 0), pending=int(h or 0),
                               incoming=int(i or 0), outgoing=int(o or 0)) for k, s, h, i, o in rows}
        matches = None
        if review:
            limits, balance, sibling = review
            settled = sum(v["settled"] for v in totals.values())
            matches = (0 <= sibling <= limits.partition(not production)
                       and not any(v["pending"] for v in totals.values())
                       and "None" not in totals and settled <= limits.partition(production)
                       and balance >= max(limits.buffer, limits.opening - settled - sibling))
            halt |= not matches
        if halt:
            conn.execute(accounts.update().where(accounts.c.id == account_id).values(enabled=False))
        return dict(enabled=account["enabled"] and not halt, by_purpose=totals, reconciled=matches)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["status", "halt", "reconcile"])
    parser.add_argument("--limits", type=Path)
    parser.add_argument("--balance-micro", type=int)
    parser.add_argument("--other-settled-micro", type=int)
    args = parser.parse_args()
    if not os.getenv("TWIGGY_DATABASE_URL"):
        parser.error("Explicit ledger database required.")
    review = None
    if args.action == "reconcile":
        if None in (args.limits, args.balance_micro, args.other_settled_micro):
            parser.error("Provide policy, dashboard balance and sibling settled amount.")
        review = (Allowance.model_validate_json(args.limits.read_bytes()), args.balance_micro,
                  args.other_settled_micro)
    result = inspect_account(make_engine(), os.getenv("TWIGGY_ENV") == "production",
                             halt=args.action == "halt", review=review)
    print(json.dumps(result))
    if result["reconciled"] is False:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
