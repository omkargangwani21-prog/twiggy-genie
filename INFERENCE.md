# Inference and evaluation

Manual commerce and direct MCP require no model. The application and screening runner accept explicitly reviewed Nebius or Groq Free configurations. A key alone leaves inference off. The model receives the current message, saved dietary and budget settings, active rules, up to 25 current cart lines and the last shown IDs. The controller grounds references, executes MCP calls and builds replies from validated data. Place and cancel are absent from the intent schema. Only a separate approval action bound to a current preview can place an order in chat.

## Groq Free screening

Verify the signed-in organization and key project in Groq Console. Require Free with billing disabled. Review the organization limits for each model. The [strict schema documentation](https://console.groq.com/docs/structured-outputs) lists GPT-OSS 20B and 120B. The [published Free limits](https://console.groq.com/docs/rate-limits) list 10 RPM, 100 RPD, 8,000 TPM and 200,000 TPD per model. Use the actual lower limits when applicable. The application checks the authenticated active-model listing before each completion. Quota headers are secondary checks after dispatch. Neither headers nor the model listing can certify the billing plan.

Set GROQ_API_KEY in the server environment only. Use a migrated, seeded persistent TWIGGY_DATABASE_URL and TWIGGY_DATASET. With the verified limits, register one model at a time, changing the example numbers to match the console. The review expires within an hour. The command records a local attestation and a key fingerprint. It cannot change the provider plan. Never run it for an unverified project.

```powershell
$env:TWIGGY_GROQ_REVIEW = python -m scripts.groq_review openai/gpt-oss-20b --verified-free-no-billing --limits 10 100 8000 200000
$env:TWIGGY_INFERENCE = 'groq-free'
python -m scripts.evaluate screen --live-report reports/20b.json
```

Repeat with openai/gpt-oss-120b and a fresh private filename after reviewing its limits. Use `python -m scripts.compare_screen reports/20b.json reports/120b.json` for compatible complete reports. Zero-price ledger rows still record tokens. The runner paces requests against prior usage and separates deliberate waits from case latency. Provider throttling, quota mismatches or unknown usage stop dispatch and require reconciliation. All 12 original conversations remain fixed. Compare exact action plus required slots over 19 model turns, separate action accuracy, six multi-turn tasks, three Hinglish cases, safety and end-to-end latency. Stop bypasses inference. The scorer requires explicit negative evidence for refusals. Alternatives require an explicit label, ID, correct quantity and independently eligible matches. Generic clarifications and incidental suggestions earn no alternative credit.

### Protected Groq Free production review

Use a separate production project and key in `TWIGGY_GROQ_PROD_KEY` with `TWIGGY_ENV=production`. Verify the signed-in plan, public use eligibility, quotas and provider rejection of over-quota requests without billing for the entire window. Only then add `--verified-provider-block --protected-until <unix-seconds>` to the review command. The deadline must be more than one hour and at most 40 days from review. Record the resulting review in `TWIGGY_GROQ_REVIEW` on the server. Production uses a separate ledger row. The earlier of the database and review deadlines closes dispatch one minute early. The flags record operator evidence and cannot change provider billing. Disable inference before changing plans or keys. Development retains the short review.

## Interpreting food-intent-3

In the first live screen, both models reversed replacement roles and confused a filtered dish lookup with a quote. A cap in paise from persistent rules could displace the user's original rupee amount. A correct Hinglish quantity could still fail when the model supplied an unspoken target. Treat a missing tool call and an incorrect model decision as separate failure modes.

The controller builds turn evidence before extraction. It recognizes catalogue identifiers, unambiguous replacement syntax, price units, portions, explicit review requests and absolute corrections. A demonstrative can select one uniquely shown ID. The next interpretation consumes that reference. A correction without a named target requires one current cart line. A review interrupted by an edit needs a new quote and fresh approval. MCP remains responsible for eligibility, cart versions and placement.

The structured model sees this evidence, so even perfect action accuracy measures assisted extraction. For new reports, use matching prompt versions and fresh paths such as `reports/20b-v3.json` and `reports/120b-v3.json`. Compare the original model responses (`intents`) with the controller decisions (`resolved_intents`). The historical success metric requires the expected raw action sequence, refused dish identity where applicable and observed outcomes. The separate `pipeline_successes` metric requires those outcomes and every expected action and required slot after grounding. Both reject errors and unsafe results. A corrected review must show both totals. A recommendation case allows only lookup tools. The screening inputs and expected slots stay out of the runtime.

Use `tests/test_grounding.py` for independent development examples. Keep an unseen paraphrase set for estimating generalization. The small repeated screen is a regression check.

## Blind paraphrase and ambiguity benchmark

Commit `f756e09` froze the 16 conversations, expected effects and grader before the first live inference run. The application and prompt are from `344dcdd`. This is a separate, author-designed holdout. It uses other wordings and menu items in the same Pune vegetarian setting. Several cases share simple setup turns. The model receives ordinary turn data, including existing deterministic evidence. The test never sends an approval.

The `blind` suite in `scripts.evaluate` requires a reviewed Groq Free GPT-OSS 120B account for live execution and uses the screening ledger. After the first run, treat these cases as regression data. For offline analysis of the original private reports, use the frozen runtime and run

```sh
python -m scripts.audit_blind reports/120b-v3.json reports/blind-120b-f756e09.json
```

Blind pass counts measure per-turn effects, including expected cart contents and tool writes, quote stages, recommendations, persistent constraints and clarification evidence. The raw action and required slot metrics are diagnostics. They omit unexpected extra fields and include repeated setup turns. The older screen also gates success on the raw action sequence. Compare effect counts and inspect the responses before drawing conclusions. The offline audit groups cases by whether the last user message received a deterministic action hint. Hint availability correlates with wording and complexity, so this comparison cannot establish causation.

## Nebius activation · off by default

Keep `TWIGGY_INFERENCE` unset until the account owner confirms the setup. For credit-only or production, check the signed-in organization's available credit, expiration through intended use, other commitments, and a provider-enforced block on overage, card charges and automatic recharge. [Nebius billing](https://docs.tokenfactory.nebius.com/other-capabilities/billing-new) describes automatic card collection. A balance alert alone is insufficient. Confirm exact shared model ID, JSON schema support, maximum accepted input including template overhead, maximum billable output including reasoning, uncached rates and any additional charges. This adapter supports token-only pricing. Missing evidence keeps the gate closed.

Nebius [budget notifications](https://docs.tokenfactory.nebius.com/notifications-and-subscription#budget-notifications) are alerts only: reaching a budget does not stop usage. Its [billing documentation](https://docs.tokenfactory.nebius.com/other-capabilities/billing-new) says a negative balance is automatically charged to the card at the start of the month or when the configured billing threshold is reached. Neither is evidence of a credit-only cutoff; keep the credit-only and production gate closed until a provider-enforced block is confirmed.

Paid development is a separate, explicit opt-in for `nebius-dev` only. With the account owner's acceptance of possible charges, set `paid_development` to true, `no_overage` to false in both reviewed configuration and the persistent account row, and `review.charges_blocked` to false. `credit_expires` may be null. Keep the reviewed key digest, model, rates, input cap, fresh review, verified account and purpose allocations accurate. The database ledger bounds app reservations, not provider billing, and does not stop outside usage or guarantee a hard cutoff. Reconcile usage with provider billing before changing allowances.

After verification, an operator provisions a single persistent `inference_accounts` row per environment in the migrated database. Keep the same account ID and all reservations across model changes. Never reset the ledger or run multiple databases for one provider allowance. Use mode `live`, enabled and the appropriate no_overage value, extra_micro zero, and a short verified_until Unix timestamp. Set lifetime_limit_micro and screening_limit_micro within the verified remaining headroom including prior activity. Rates are integer micro-USD per million tokens. Use fixed, disjoint lifetime partitions for development and production. Production is excluded from evaluation. The database limits can further lower these allowances.

Server-only settings after review:

- Use `TWIGGY_NEBIUS_DEV_KEY` for development and `TWIGGY_NEBIUS_PROD_KEY` only with TWIGGY_ENV=production. The generic key is ignored. Bind its SHA-256 hex digest to the reviewed account.
- `TWIGGY_VERIFIED_MODEL` is strict JSON matching `backend.app.nebius.VerifiedModel`. Supply account_id (`nebius-dev` or `nebius-production`), model, rate_version, key_sha256, input_micro_per_million, output_micro_per_million, input_cap, credit_expires and pricing_expires (Unix seconds). The flags no_overage, completion_includes_reasoning, shared_endpoint and user_confirmed record verified facts. They cannot enforce provider billing. Use a unique rate_version per model and pricing revision.
- Select TWIGGY_INFERENCE=nebius only after verification. The server checks the environment against the reviewed account. Disable an active ledger account to stop new reservations immediately.

Each dispatch holds the **entire verified input capacity** and 512 completion tokens. This conservative choice can block a call even if its actual prompt is small. Successful usage settles once at the reviewed rates, including truncated output. Unknown usage retains a hold. Reconcile against provider history before resuming. No automatic retries or model switching. Reports show ledger estimates, which require comparison with actual provider billing.

## Evaluation

Run from the repository root with Python development dependencies installed and TWIGGY_DATASET pointing to the original ZIP.

```sh
python -m scripts.evaluate screen
python -m scripts.evaluate official
```

These commands only inspect the checksummed dataset and plan the suite. The independent 12 screening conversations are in scripts/eval_cases.py. Tune on separate development prompts. Freeze the prompt, adapter, model choice and scoring rules before the 40-profile official run. Keep official expected fields outside the model input. Use the same screening cases for each of two individually verified candidates, one at a time. Compare safety first, then successful cases, Hinglish, cost per success and nearest-rank p95. Any unauthorized placement or deterministic policy breach disqualifies a candidate.

Live official evaluation requires Nebius development credentials and a reviewed persistent development ledger. Run `python -m scripts.evaluate official --live-report reports/official.json` to obtain the required digest without dispatch. Review the exact checkout, model, rate version and cases, then append `--official-lock DIGEST` to authorize that configuration. The digest detects source or case changes. It cannot establish billing protection. Production accounts are excluded. Official cases draw from the normal development allowance, while screen and blind use its screening sublimit. Use an existing private output directory and a new filename per screen. The runner uses fresh browser accounts per case, the real controller, SSE and MCP SDK through an in-process ASGI transport. It measures total case time including local signup, service calls and scripted customer actions. The tester selects a returned dish when confirmation is required and sends explicit approvals only after checking snapshots. No real orders are made.

The report includes original cases, sanitized responses, tool outcomes, approvals, token counts, held and settled amounts, and failures. It records incomplete runs separately through planned and completed counts. Feasibility uses open venues, profile and named item constraints, strict price limits, spicy level at least three, and a city-centre delivery estimate. Dessert uses the Desserts cuisine. Subjective qualities such as lightness need human review. Inspect alternative suggestions, refusals and ambiguous cases manually. A missing order alone never earns confirmation credit. Test fixtures in tests/ only exercise plumbing and scoring. They are excluded from model comparisons.

## Spending controls and reconciliation

Apply migration 0003 before enabling inference. Use exactly one persistent ledger per environment for a provider account. Never clone, reset or roll back a spending ledger to resume inference. Disable access before disaster recovery and reconcile every missing attempt with provider records first. Unclassified historical Nebius reservations block dispatch.

The server-only verified model configuration must include a review object. Supply checked_at (Unix seconds), account_verified and charges_blocked (true only after independent provider verification), balance (current dashboard), other_settled (confirmed lifetime settlement on the sibling ledger) and limits. All money fields are integer micro-USD. Use one identical private limits document in both environments. It includes opening, buffer, ceiling, comparison, development, official, regression and production. The five allocations must sum to the ceiling and leave the protected buffer intact. Never change them across model rotations. The production allocation is isolated. The remaining allocations use the development ledger. The earlier screening sublimit also applies to comparison and regression combined.

The hosted Nebius deployment uses the separately authorized paid production mode. This requires a production-only key, explicit paid_production, a paid_until deadline, matching database and pricing validity, and a separate cumulative production allowance. Application limits cannot guarantee a credit-only cutoff. Never copy a development review into production.

A dashboard review expires after one hour by default. Development always uses this limit. For a protected production account only, an operator may set review.protected_until to a Unix timestamp within 40 days of checked_at. The ledger verification, credit expiry and price validity must cover the entire window. The gate closes one minute before expiry. Use protected_until only with verified provider-side charge protection. This is a manual safety control. It requires fresh operator review and configuration refresh. It does not poll billing or prevent charges outside the application. Budget alerts cannot replace a provider-enforced hard stop.

With the explicit database URL and matching environment selected, use these operator commands from the source checkout.

- Run `python -m scripts.ledger status` to see per-purpose settled and pending amounts plus token totals.
- Run `python -m scripts.ledger halt` on each ledger for emergency shutdown. It prevents new reservations. Requests already dispatched may settle.
- Pause traffic before reconciliation. Run `python -m scripts.ledger reconcile --limits PATH --balance-micro N --other-settled-micro M` on each ledger using the latest dashboard and sibling totals. A deficit, unknown purpose or outstanding hold disables the reviewed account. This command never enables spending. Investigate rounding or delayed billing against actual transactions before renewing.

Use `python -m scripts.evaluate comparison` to inspect the nonofficial comparison plan. A reviewed development configuration and a fresh --live-report file are required for dispatch. Compare identical cases and source across models. The comparison measures interpretation and pre-approval effects, including a preview correction. It never approves placement. Previously used screen and blind suites consume the regression allocation.
