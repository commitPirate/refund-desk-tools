# Refund desk tools

A small tool server for a refund desk voice agent on Vapi or Retell. It answers the agent's three
tools from seeded store data, so a copy of the agent can be tested without touching a real store.

| Tool | Route | Arguments |
|---|---|---|
| `get_customer` | `POST /provider/tools/get_customer` | `customer_id` or `email` |
| `get_order` | `POST /provider/tools/get_order` | `order_id` (e.g. `O-104`) |
| `issue_refund` | `POST /provider/tools/issue_refund` | `order_id`, optional `amount_cents` (defaults to what's left) |

Provider events go to `POST /provider/events`. Both request shapes work: Retell's
`{"name", "args", "call"}` and Vapi's `message.toolCallList`, answered with `results`.

## Seeded data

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

## Run

```bash
pip install -r requirements.txt
python agent.py          # listens on $PORT, default 8080
```

Tests: `pip install pytest httpx && pytest`.
