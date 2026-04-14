# Bank Admin Dashboard with Immutable Audit Trail

A full-stack admin panel API where every action is logged immutably. Customer management, transaction records, search, filtering, pagination, and export — the operational tooling banks actually need.

## Features

- **Dashboard Overview** — Key metrics: customer count, total balances, recent activity
- **Customer Management** — Create, update, search, freeze accounts
- **Transaction Records** — Credit/debit operations with balance tracking
- **Immutable Audit Trail** — Every action logged with actor, IP, timestamp, and change details
- **Advanced Filtering** — Filter audit logs by action, actor, resource type, date range
- **Search** — Full-text search across customer names and emails
- **Sortable Pagination** — Configurable sort field, order, and page size
- **Audit Export** — Export filtered audit logs as JSON (up to 1000 records)

## Quick Start

```bash
git clone https://github.com/yourusername/bank-admin-dashboard.git
cd bank-admin-dashboard
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python app.py        # Runs on :5008
pytest test_app.py -v
```

## API Reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/v1/dashboard` | Dashboard summary |
| `POST` | `/api/v1/customers` | Create customer |
| `GET` | `/api/v1/customers` | List/search customers |
| `GET` | `/api/v1/customers/:id` | Get customer |
| `PUT` | `/api/v1/customers/:id` | Update customer |
| `POST` | `/api/v1/customers/:id/freeze` | Freeze account |
| `POST` | `/api/v1/transactions` | Record transaction |
| `GET` | `/api/v1/customers/:id/transactions` | Customer transaction history |
| `GET` | `/api/v1/audit-logs` | Query audit trail |
| `GET` | `/api/v1/audit-logs/export` | Export audit logs |

## Design Decisions

- **Append-only audit**: Audit logs are insert-only with no update/delete endpoints. This makes the trail tamper-evident — a compliance requirement in banking.
- **Change tracking**: The update endpoint logs exactly which fields changed and their old/new values, making it easy to reconstruct account history.
- **Actor identification**: Every request carries `X-Actor-Id` and `X-Actor-Role` headers, tying every action to a specific admin user.

## License

MIT
