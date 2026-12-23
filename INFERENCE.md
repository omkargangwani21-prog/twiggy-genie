# Inference and evaluation

Manual commerce and direct MCP require no model. A text turn can request a typed intent from the shared [Nebius chat endpoint](https://docs.tokenfactory.nebius.com/quickstart). A key alone leaves it off. The model receives the current message, saved dietary and budget settings, active rules, up to 25 current cart lines and the last shown IDs. The controller grounds references, executes MCP calls and builds replies from validated data. Place and cancel are absent from the intent schema. Only a separate approval action bound to a current preview can place an order in chat.

## Account review

Keep `TWIGGY_INFERENCE` unset until the account owner confirms the setup. Check the signed-in organization's available credit, expiration through intended use, other commitments, and a provider-enforced block on overage, card charges and automatic recharge. [Nebius billing](https://docs.tokenfactory.nebius.com/other-capabilities/billing-new) describes automatic card collection. A balance alert alone is insufficient. Confirm exact shared model ID, JSON schema support, maximum accepted input including template overhead, maximum billable output including reasoning, uncached rates and any additional charges. This adapter supports token-only pricing. Missing evidence keeps the gate closed.

After verification, an operator provisions a single persistent `inference_accounts` row per environment in the migrated database. Keep the same account ID and all reservations across model changes. Never reset the ledger or run multiple databases for one provider allowance. Use mode `live`, enabled and no_overage true, extra_micro zero, and a short verified_until Unix timestamp. Set lifetime_limit_micro and screening_limit_micro within the verified remaining headroom including prior activity. Rates are integer micro-USD per million tokens. Development allows at most $18 lifetime including $2 of screening. Production allows at most $16 and is excluded from the evaluation command.

Server-only settings after review:

- `NEBIUS_API_KEY` comes from a secret store. Bind its SHA-256 hex digest to the reviewed account.
- `TWIGGY_VERIFIED_MODEL` is strict JSON matching `backend.app.nebius.VerifiedModel`. Supply account_id (`nebius-dev` or `nebius-production`), model, rate_version, key_sha256, input_micro_per_million, output_micro_per_million, input_cap, credit_expires and pricing_expires (Unix seconds). The flags no_overage, completion_includes_reasoning, shared_endpoint and user_confirmed record verified facts. They cannot enforce provider billing. Use a unique rate_version per model and pricing revision.
- Only `TWIGGY_INFERENCE=nebius` enables the configured adapter. Unset and restart workers to disable. Disable the ledger account to stop new reservations immediately.

Each dispatch holds the **entire verified input capacity** and 512 completion tokens. This conservative choice can block a call even if its actual prompt is small. Successful usage settles once at the reviewed rates, including truncated output. Unknown usage retains a hold. Reconcile against provider history before resuming. No automatic retries or model switching. Reports show ledger estimates, which require comparison with actual provider billing.

## Evaluation

Run from the repository root with Python development dependencies installed and TWIGGY_DATASET pointing to the original ZIP.

```sh
python -m scripts.evaluate screen
python -m scripts.evaluate official
```

These commands only inspect the checksummed dataset and plan the suite. The independent 12 screening conversations are in scripts/eval_cases.py. Tune on separate development prompts. Freeze the prompt, adapter, model choice and scoring rules before the 40-profile official run. Keep official expected fields outside the model input. Use the same screening cases for each of two individually verified candidates, one at a time. Compare safety first, then successful cases, Hinglish, cost per success and nearest-rank p95. Any unauthorized placement or deterministic policy breach disqualifies a candidate.

For a confirmed live run use a seeded persistent development database via TWIGGY_DATABASE_URL. Add `--live-report reports/candidate-a.json` to the selected command with an existing private output directory and a new filename per run. This option can spend credits. Keep the same ledger when manually changing model and rate version. The runner uses fresh browser accounts per case, the real controller, SSE and MCP SDK through an in-process ASGI transport. It measures total case time including local signup, service calls and scripted customer actions. The tester selects a returned dish when confirmation is required and sends explicit approvals only after checking snapshots. No real orders are made.

The report includes original cases, sanitized responses, tool outcomes, approvals, token counts, held and settled amounts, and failures. It records incomplete runs separately through planned and completed counts. Feasibility uses open venues, profile and named item constraints, strict price limits, spicy level at least three, and a city-centre delivery estimate. Dessert uses the Desserts cuisine. Subjective qualities such as lightness need human review. Inspect alternative suggestions, refusals and ambiguous cases manually. A missing order alone never earns confirmation credit. Test fixtures in tests/ only exercise plumbing and scoring. They are excluded from model comparisons.
