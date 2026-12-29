# Crema (Frappe app)

The Frappe app behind [Crema](https://github.com/Ashutosh-Neupane/crema-desk), a modern desk for Frappe and ERPNext
v16 sites. Crema's screens run without this app; the app adds what needs the server: a home that learns, Claude
connected inside the user's permissions, Crema's tools for Claude, and the glue that puts Crema and Frappe on one site.

Not affiliated with Frappe Technologies.

## What it adds

### A home that learns (`crema/api/home.py`)
One call, `crema.api.home.get_profile`, gives Crema's home what only the server knows:
- **Usage:** what this user opens (Route History, from Desk and Crema) and edits (Version), decayed with a 14-day
  half-life over 90 days. Only DocTypes and reports the user may read.
- **Role prior:** for a new user, the share of colleagues with the same roles who used each DocType in the last 30
  days. Counts only: no names or records of other users.
- **Role defaults:** cards a System Manager pins or hides for a role (*Crema Home Default*,
  `publish_role_default` / `remove_role_default`).
- **Drafts from Claude** that are still drafts, for "Needs your attention".

### Claude, inside the user's permissions (`crema/ai`)
- **Connect Claude.** Claude (claude.ai, Desktop, mobile) connects over Frappe's built-in MCP endpoint
  (`/api/v2/mcp`) with OAuth. Crema's **Connect Claude** page checks the site, creates one "Claude" OAuth client (and
  turns dynamic client registration off, since that is open to anyone on the internet), lists who is connected with
  revoke, and gives each person an API key for Claude Code / Claude Desktop on their own computer.
- **Drafts only.** For requests through MCP, submit, cancel and delete are refused with a link to the document in
  Crema, where people do those (`crema/ai/guard.py`).
- **"via Claude" on the timeline** for changes made through the Claude client.
- **AI activity:** one *Crema AI Log* row per MCP tool call (user, tool, document, result). Everyone sees their own;
  System Managers see all.
- **Tools for Claude** (`crema/ai/tools.py`): whitelisted methods Claude finds with MCP `search_methods` and runs with
  `call_method`, as the signed-in user. Every read is permission-checked, drafts need the user's own create
  permission, numbers are worked out on the server, and lists stop at 50 rows with a total.

  | Method (`crema.ai.tools.*`) | Does |
  |---|---|
  | `match_lines(lines, supplier, customer)` | Free-text lines ("10 x M8 bolts") to Items: barcode, supplier part no., item code, then item search. Matched, unclear (3 candidates) or no match |
  | `match_party(text, party_type)` | Customer / Supplier by tax id, contact email or phone, or name |
  | `price_and_stock(items, customer, supplier, company, warehouse)` | Rate as ERPNext fills it (price list, pricing rules), UOM, actual and projected stock |
  | `draft_purchase_order`, `draft_purchase_invoice`, `draft_material_request`, `draft_sales_order`, `draft_quotation` | Save a draft (never submitted) and return its link in Crema; says which lines have no price |
  | `reorder_suggestions(warehouse, item_group, days)` | Stock items that won't last until a new order arrives, with a suggested qty |
  | `item_sales_trend(item, months)` | Qty and amount per month against the same month a year earlier |
  | `customer_slowdown(months)` | Customers whose sales dropped more than 30 % or who are well past their usual gap between orders |
  | `run_report(name, filters)` | Any report the user may run, as named columns and rows |

### Crema and Frappe on one site
- **Frappe's `/desk` opens Crema** (`crema/desk_redirect.py`). With Crema AI Settings → Crema URL set to a Crema on
  another host, a browser opening the site's `/desk/…` (bookmarks, links in emails and notifications, old `/app/…`
  links) goes to the same URL on Crema. `/desk?classic=1` keeps that browser on classic Desk; `?classic=0` goes back.
  Crema's own requests (`X-Crema: 1`) are never redirected.
- **Desk pages behind nginx** (`crema/public/js/crema_desk.js`). On one server, nginx serves Frappe's own pages (POS,
  setup wizard, …) at `/app/<route>`; this script gives them Desk's address and sends Forms, Lists, Reports and
  Workspaces opened from them back to Crema. See crema-desk's
  [`docs/DEPLOY.md`](https://github.com/Ashutosh-Neupane/crema-desk/blob/main/docs/DEPLOY.md).

Settings: **Crema AI Settings** (drafts only, logging, Crema's address, roles that may create their own API key).

## Install

```bash
bench get-app https://github.com/Ashutosh-Neupane/crema
bench --site <site> install-app crema
bench build --app crema
```

Requires Frappe v16 (ERPNext optional; the tools for Claude need it).

## Develop against a bench in Docker

`scripts/sync-bench.sh` copies the app into the bench container (`CONTAINER`, `SITE` override the defaults):

```bash
scripts/sync-bench.sh            # copy and restart (the bench runs without auto-reload)
scripts/sync-bench.sh migrate    # copy, migrate, restart
scripts/sync-bench.sh noreload   # copy only
```

## Tests

`bench --site <site> run-tests --app crema` (the site needs `allow_tests`). Modules:
`crema.crema_home.test_home` (the home's learning), `crema.crema_home.test_search` (opening a document by its ID),
`crema.ai.test_tools` (tools on seeded data, permissions),
`crema.ai.test_ai` (Connect Claude, guard), `crema.crema_ai.test_desk_redirect` (Frappe's /desk → Crema).
Crema's end-to-end suites `e2e/p2.ai.mcp.mjs` (MCP with a Claude token) and `e2e/oneserver.mjs` (nginx) exercise the
app from the browser.

## Contributing and review

Issues, reviews and security reports go through the crema-desk repository: see its
[CONTRIBUTING.md](https://github.com/Ashutosh-Neupane/crema-desk/blob/main/CONTRIBUTING.md) and
[SECURITY.md](https://github.com/Ashutosh-Neupane/crema-desk/blob/main/SECURITY.md).

## License

MIT
