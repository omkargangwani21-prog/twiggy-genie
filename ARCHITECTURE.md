# Architecture

## Production deployment

Azure Container Apps is the primary deployment, configured with one minimum replica. Render remains the manual backup. Both use the same Neon PostgreSQL database and Nebius inference ledger.

The existing Cloudflare evaluator Worker currently routes to Render. Direct Azure MCP access is available. Automatic failover is not implemented.


## Release evidence · 4d54523

A single displayed option and a single cart line can refer to the same dish. For retrospective counts the controller compares the dish IDs and checks the live line again before sending a versioned edit. It asks for clarification when the references conflict. After a failed lookup, an explicit request for other dishes can consume the session-bound offer. It preserves dietary exclusions and never places an order.

A dish query is evidence for discovery. Only a unique single-character correction to a short, positive menu lookup can change its spelling. It cannot add an item. For a single cart line, an explicit quantity correction targets the current line and version. A correction invalidates the previous quote. Concurrent identical placements return the same receipt. A mixed command can require clarification.

Stream reads select ownership, lease and state together before fetching newer events in the same transaction. An expired lease goes through the write path. A 500-poll SQLite fixture comparing 177ffc3 and 402bf6a reduced SELECTs from 1,500 to 1,000 and transactions from 1,000 to 500. Median 0.642 → 0.670 ms and p95 1.217 → 1.132 ms. This does not measure network or provider latency.

```mermaid
flowchart LR
    E["Evaluator"] -->|"POST /api/eval/token"| W["Cloudflare evaluator Worker"]
    W -->|"Readiness then token request"| I["Render FastAPI identity"]
    W -->|"Forward authenticated MCP"| M
    A -->|"Bounded intent extraction"| Q["Nebius Qwen"]
    A -->|"Reserve and settle usage"| D
    C["Independent MCP client"] -->|"/mcp with bearer"| W
    C -->|"Direct /mcp"| M["MCP SDK transport and typed tools"]
    B["React kitchen"] <-->|"Session, chat turns, SSE"| A["Web API and controller"]
    A -->|"Loopback MCP with session-bound grant"| M
    M --> S["Commerce service"]
    I --> D[("Neon PostgreSQL over verified TLS")]
    S --> D
```

## Catalogue and identity

The seed command validates the official archive, including exact IDs, row counts, restaurant references, cities, zero-spice dishes and closed restaurants. It upserts catalogue rows. Order item names, prices and quantities are copied into immutable order rows. Raw restaurant descriptions stay in the source catalogue and are excluded from tool results and matching.

Each evaluator gets a new profile, simulated address, cart and scoped bearer. The database stores a digest and expiry for the bearer. The MCP endpoint verifies the bearer on every request. Cart, quote and order queries use the authenticated owner. A foreign quote or order produces the same result as an unknown ID. The evaluator uses the mean restaurant coordinates for its city. Travel uses great-circle distance at 20 km/h. Dishes in the same order prepare together, so ETA adds the maximum preparation time to travel.

## Checkout transaction

The commerce service stores integer paise. Add and replace validate the whole cart after staging the change. Failures roll back the transaction, preserving the previous items and version. Search applies each constraint to the same candidate dish before presenting a restaurant.

A preview binds consent to the cart, profile and address versions and a snapshot of the lines, total, ETA and destination. A later preview supersedes the old one. Every placement checks the quote's owner, versions, expiry, current eligibility and snapshot. Orders above 200,000 paise need a distinct challenge bound to the same quote. Repeating the first approval returns the same pending challenge until it expires.

PostgreSQL serializes writes to a customer's cart with a profile row lock. SQLite acquires its writer lock at transaction start. Placement checks both approval deadlines after acquiring the catalogue locks. The transaction inserts one order and immutable lines, consumes the quote, records placement and opens a new cart. Unique constraints prevent multiple orders for the same quote or cart. A retry can retrieve the original receipt even after the cart has closed.

Order status and cancellation use an order row lock. The latest recorded status timestamp sets a floor for simulated time. A cancellation rejected after preparation still records the observed stage, so a backward clock correction cannot reopen cancellation after that stage has been observed.

For the walkthrough, trace what happens when you add a second D1003. The cart version changes in the same transaction as the quantity, and the first preview still carries the earlier version. Placement detects the difference before creating an order. After the fresh ₹456 quote is consumed, a retry reads the existing receipt.

## Web sessions and conversation turns

Browser accounts use Argon2id. Session and CSRF digests are stored separately from the catalogue and commerce data. Login replaces the previous session on that browser. An internal MCP grant expires within two minutes and is valid only while its associated browser session is valid. The official MCP client uses the app's fixed loopback address with the configured `PORT`. The controller uses the same Streamable HTTP endpoint as external evaluators.

The controller validates one bounded intent with a strict schema. Deterministic guards inspect explicit commands and restrictions, and the catalogue tool supplies typed facts for recommendations. The policy merges restrictions at the account's cart boundary. Persisted exclusions, active destination, cuisine, spice, ETA and budget limits therefore survive navigation and apply to direct commerce too. A profile update or policy change invalidates existing previews through the profile version.

In quick-command mode the controller parses supported commands without an inference provider. A follow-up can reuse a single recently shown dish. A quantity correction without a dish name requires one cart line. The controller submits the edit through MCP, and reviewing again produces a new quote tied to the updated cart. The browser must send a separate approval action before placement.

The controller retains shown IDs and quantities for one session-bound selection for up to three minutes. After a failed venue search, “try elsewhere” can widen the venue while retaining the dish and portions. A history lookup reads only the authenticated customer’s non-cancelled receipts and rechecks eligibility through MCP. Mixed receipts require a choice. None of these discovery operations adds a line or approves an order.

One turn per account can execute at a time. The database deduplicates client turn IDs and records sanitized SSE events with increasing IDs. Approval references are session-bound and claimed before calling MCP. The original quote and second-stage challenge stay on the server. An interrupted turn eventually expires and supplies a terminal event. It does not automatically replay a write. Use the cart and orders to reconcile an uncertain operation.

## Recommendation trade-offs

For a price comparison, the controller groups the signed-in customer’s non-cancelled order lines by dish ID, breaks frequency ties by most recent order, and reads that dish’s latest recorded unit price. It passes a ceiling one paise below that amount and a dish-family exclusion to the read-only `find_dishes` tool. These search parameters apply to one lookup. They never overwrite saved budget or allergy settings.

Meal-time ranking uses Indian Standard Time and a small set of cuisine preferences. It ranks an eligible fallback after a meal match, even if the fallback arrives sooner. An exact requested listing still has priority. Dietary checks, destination, open status, budget and ETA remain hard filters. The system does not infer opening times from the clock.

## Inference budget

Text extraction requires an explicitly enabled adapter and a matching account, mode, model and rate version with an unexpired review. A protected provider window and an operator-authorized paid window are separate modes. Application reservations cannot prevent provider billing outside the application. The adapter supplies an upper bound for the complete billed input payload and accepts the maximum billable output count. The ledger uses integer micro-USD and rounds up. It reserves the uncached estimate plus known fixed charges under a database account lock, checking lifetime, screening and per-user limits. Network dispatch happens after that transaction commits.

Reported token usage settles an attempt once. Uncertain usage retains the hold. Usage beyond the reservation or conflicting settlement disables the account pending reconciliation. The default container leaves inference disabled. Hosted natural language uses an explicitly configured production account with its own key, deadline and cumulative cap. The Nebius adapter reserves the verified full input capacity and bounded completion. Unexpected provider or accounting failures suspend the live account. See [inference setup](INFERENCE.md) for the external verification and configuration requirements.

## Group suggestions

Migration 0004 stores a single invitation digest per host, tied to an active cart and restaurant. The browser reads a 30-minute secret from the URL fragment, removes it from the address bar and posts it with session and CSRF checks. A locked database row serializes contributions, limited to one choice per account and twelve per invitation. Guests see their own eligible menu and selection. The host sees pending dishes without guest identifiers. Ending the group deletes its row. Removing the last item or placing the order also deletes the row inside the commerce transaction. Reusing a restaurant cannot revive an old link. Expired rows are inaccessible and replaced on the next invitation.

Accepting a choice uses the existing versioned cart mutation and a stable request ID. The host’s current restrictions apply, duplicate requests replay and checkout still requires a fresh preview. The list refreshes on demand. A suggestion already displayed can still be added manually after the invitation closes. The invitation grants no access to the host’s cart, receipts or approvals.
