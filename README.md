# Crema

The Frappe app behind [Crema](https://github.com/Ashutosh-Neupane/crema-desk), the Next.js desk for Frappe v16 sites.
Crema runs without it; the app adds what needs the server:

- **Connect Claude.** Claude (claude.ai, Desktop, mobile) connects to the site over Frappe's built-in MCP endpoint
  (`/api/v2/mcp`) with OAuth.
  - Crema's **Connect Claude** page checks the site and creates one "Claude" OAuth client. Dynamic client
    registration goes off, because it's open to anyone on the internet.
  - It lists who is connected, with revoke.
  - It gives each person an API key for Claude Code / Claude Desktop on their own computer.
- **Drafts only through Claude.** For requests that come through MCP, submitting, cancelling and deleting are refused
  with a link to the document in Crema, where people do those (`crema/ai/guard.py`).
- **"via Claude" on the timeline.** Changes made with the Claude client get a "Created / Updated via Claude" note.
- **AI activity.** One *Crema AI Log* row per MCP tool call: user, tool, document, result. Everyone sees their own
  rows; System Managers see all of them.

Settings: **Crema AI Settings** (drafts only, logging, Crema's address, roles that may create their own API key).

## Install

```bash
bench get-app https://github.com/Ashutosh-Neupane/crema
bench --site <site> install-app crema
```

Requires Frappe v16.

## Develop against a bench in Docker

`scripts/sync-bench.sh` copies the app into the bench container (`CONTAINER`, `SITE` override the defaults):

```bash
scripts/sync-bench.sh            # copy and restart (the bench runs without auto-reload)
scripts/sync-bench.sh migrate    # copy, migrate, restart
scripts/sync-bench.sh noreload   # copy only
```

Tests: `bench --site <site> run-tests --app crema` (the site needs `allow_tests`). Crema's end-to-end suite
`e2e/p2.ai.mcp.mjs` calls the MCP endpoint with a Claude token.

## License

MIT
