# Refund desk tools

A small tool server for a refund desk voice agent on Vapi or Retell. It answers the agent's three
tools from a Postgres store, so a copy of the agent can be tested without touching a real one.

| Tool | Route | Arguments |
|---|---|---|
| `get_customer` | `POST /provider/tools/get_customer` | `customer_id` or `email` |
| `get_order` | `POST /provider/tools/get_order` | `order_id` (e.g. `O-104`) |
| `issue_refund` | `POST /provider/tools/issue_refund` | `order_id`, optional `amount_cents` (defaults to what's left) |

Provider events go to `POST /provider/events`. Both request shapes work: Retell's
`{"name", "args", "call"}` and Vapi's `message.toolCallList`, answered with `results`.

## Seeded data

The tables and seed rows are in `db/schema.sql` (`customers`, `orders`, `refunds`). The server
reads the store at `DATABASE_URL`, and a refund writes both an `orders` update and a `refunds` row.

Three customers (`C-001` to `C-003`) and six orders. The store's date is fixed at 2026-12-10 and
the refund window is 30 days after delivery.

| Order | Customer | Item | Total | State | Refund |
|---|---|---|---|---|---|
| O-101 | C-001 | Wireless headphones | $129.00 | delivered 2026-12-01 | eligible |
| O-102 | C-001 | Phone case | $25.00 | delivered 2026-10-20 | outside the window |
| O-103 | C-002 | Running shoes | $89.00 | shipped | not delivered yet |
| O-104 | C-002 | Water bottle | $18.00 | delivered 2026-12-05 | already refunded |
| O-105 | C-003 | Desk lamp | $46.00 | cancelled | refused |
| O-106 | C-003 | Backpack | $74.00 | delivered 2026-11-28 | eligible |

## Environment backed

The repo can also create its own temporary agent instead of copying an existing one.
`provider_target.py provision` creates a refund desk agent on Vapi or Retell with the three tools
pointed at the test world, and `provider_target.py destroy` deletes it afterwards.

| Provider | Lifecycle manifest | Key it needs |
|---|---|---|
| Vapi | `alk.yaml` (the default) | `VAPI_API_KEY` |
| Retell | `alk.retell.yaml` | `RETELL_API_KEY` |

## Run

```bash
docker compose up --build   # Postgres seeded from db/schema.sql, tools on localhost:18090
```

Tests run against that database: `docker compose exec tools-api sh -c "pip install pytest httpx && pytest"`.
