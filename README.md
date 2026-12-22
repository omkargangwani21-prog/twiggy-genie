# Twiggy Genie

Twiggy Genie is a simulated food-ordering service. The first milestone provides evaluator identities and a working Streamable HTTP MCP server backed by the official catalogue. Orders and tracking are simulated. The checkout path runs without model inference.

## Run locally

Use Python 3.12. Run the commands from this repository. Get the [official Twiggy Genie v1 ZIP](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip) and set `TWIGGY_DATASET` to its path. The seed command verifies the archive checksum and original IDs before writing. Keep the ZIP unmodified.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
$env:TWIGGY_DATASET = 'C:\path\to\1797832421911-twiggy_genie_v1.zip'
.\.venv\Scripts\python.exe -m backend.app migrate
.\.venv\Scripts\python.exe -m backend.app seed
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

The default database is a persistent local SQLite file at `.local/twiggy.sqlite3`. Set `TWIGGY_DATABASE_URL` to a PostgreSQL URL to use PostgreSQL. To run the suite on PostgreSQL, set `TWIGGY_TEST_DATABASE_URL` to a dedicated test database where the role can create schemas. Each test uses its own disposable schema.

## Connect an MCP client

Obtain a fresh evaluator bearer using the profile endpoint. Each request creates an isolated account, even when the input is identical. Budget is optional and uses rupees. The bearer is valid for 24 hours and scoped to simulated commerce. The token route accepts bodies up to 8 KiB. Run `python -m backend.app prune-expired-evaluators` periodically to clear expired evaluator data.

```powershell
$twiggyEval = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/api/eval/token' `
  -ContentType 'application/json' -Body '{"diet":"veg","allergens":[],"city":"Pune","budget":2500}'
```

Configure your client for **Streamable HTTP** at `http://127.0.0.1:8000/mcp` with `Authorization: Bearer <token>`. Keep your bearer private. For Inspector, add this header in its connection settings. Clients must support custom bearer headers.

| Operation | MCP tools |
|---|---|
| Browse | `search_restaurants`, `get_menu` |
| Edit | `add_to_cart`, `view_cart`, `set_cart_quantity`, `remove_from_cart`, `replace_cart_item` |
| Checkout | `preview_order`, `place_order` |
| Follow an order | `track_order`, `cancel_order` |

Use `tools/list` for input and output schemas. Successful results contain `ok`, `data`, and `error` in `structuredContent` and in the text fallback. Rejections include `isError` and a recovery message. Use an explicit `request_id` to retry an uncertain addition and keep the arguments identical. If you sent an addition without it, reread the cart before deciding what to do.

### Verify the first order

With a Pune vegetarian profile and a ₹2,500 budget, use `get_menu` on `R041` and add one `D1003` (Kadai Paneer). Preview ₹228. Use `set_cart_quantity` with the current cart version to set the line to two. Calling `place_order` with the previous quote must return `STALE_PREVIEW`. Preview the new ₹456 total and obtain explicit approval before placing. Reuse the successful quote ID to verify the receipt is identical.

For nine portions, the ₹2,052 preview requires a second approval. The first approved call returns `EXTRA_CONFIRMATION_REQUIRED`. Show the total again, obtain the separate approval, and send the returned `high_value_confirmation_id` with the original `confirmation_id`. The MCP server can verify these IDs and their quotes. The client is responsible for obtaining the human's approvals.

Run the standalone SDK client against the live local process. It sends scripted approvals to test the protocol.

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/mcp_smoke.py http://127.0.0.1:8000
```

Tracking advances over an accelerated two-minute simulation. Delivery ETA is a separate estimate based on preparation and distance to the simulated city destination. Cancellation is available up to the start of preparation. Allergens use the labels in the official catalogue. They describe listed ingredients and do not cover kitchen cross-contact.

## Deploy and verify

Build the backend image with `docker build -t twiggy-genie .`. Configure `TWIGGY_DATABASE_URL` through the service's secret store. Run `python -m backend.app migrate` once for the target database and `python -m backend.app seed --dataset /path/to/twiggy_genie_v1.zip` as a setup job with the official archive mounted read-only. The image runs as UID 10001 and uses the host's `PORT` or port 8000. Docker probes `/healthz` for liveness. Use `/readyz` to route traffic after the database is migrated and the catalogue is seeded.

Configure `TWIGGY_ALLOWED_HOSTS` with the public hostname and `TWIGGY_ALLOWED_ORIGINS` with the permitted browser origins. Use HTTPS at the public edge and forward the public Host header. Configure trusted proxy addresses if relying on the forwarded client address for issuance limits. Schedule the expired-evaluator cleanup. Check `/healthz` and `/readyz` from outside the deployment and run the same script with the HTTPS origin. Repeat Inspector's authenticated list and order flow after an idle period.

### Verification on 22 December 2026

| Check | Observed result |
|---|---|
| SQLite and PostgreSQL 17.12 | 23 tests passed on each. Coverage includes bearer scope, expiry and revocation, tenant isolation, concurrent placement, both approval deadlines, ₹1,999.99/₹2,000/₹2,000.01, cancellation at the preparation boundary, and exclusion of the eight instruction-bearing catalogue descriptions. |
| Linux deployment image | Built and ran as UID 10001 with a read-only root filesystem. The image's migration and seed jobs populated PostgreSQL from the official archive. Readiness moved from 503 to 200 after setup. Docker reported healthy at `PORT=8088`, and `pip check` reported no broken requirements. |
| Independent SDK client over loopback | Four concurrent placement calls returned the same ₹456 receipt and produced one order row. Dairy rejection, cross-tenant denial, repeatable cancellation and the ₹2,052 two-approval flow passed. |
| Public HTTPS through a temporary no-account tunnel | After a container restart, MCP Inspector 1.0.9 authenticated, listed all 11 tools and retrieved R041/D1003 at ₹228. The JSON tool list supports gzip for clients that request it. A permanent deployment remains a separate step. |
| Independent Node SDK checkout over public HTTPS | Quoted and placed one D1003 at ₹228, then received the identical receipt on replay. PostgreSQL contained one row for that run. The broader Python SDK smoke passed over loopback. The free relay throttled or disconnected its public attempts. |

The current implementation covers the catalogue, evaluator tokens, MCP commerce and the deployment image. Web accounts, the V5 frontend and Genie controller, model reservation accounting and the official intent evaluation are later milestones. See [architecture](ARCHITECTURE.md) for the transaction details.
