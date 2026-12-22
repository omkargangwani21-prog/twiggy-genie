# Architecture

```mermaid
flowchart LR
    E["Evaluator"] -->|"POST /api/eval/token"| I["FastAPI identity route"]
    C["Independent MCP client"] -->|"MCP /mcp with bearer"| M["MCP SDK transport and typed tools"]
    M --> S["Commerce service"]
    I --> D[("SQLAlchemy and Alembic database")]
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
