# Changelog

## 0.1.0 — 2026-12-18

- Fleet catalog in `nodes.json` (hall IP, Tailscale IP, vehicle name, home dashboard).
- Operator CLI: `fleet validate|list|apply|status|version`.
- Shared `recorder_common` for env and Postgres.
- Grafana at site root; `/` opens the home board.
- Postgres bound to localhost; sample retention 180 days, compression after 7 days.
- Tests and GitHub Actions CI (ruff + pytest).
- Removed legacy mDNS helper, Shelly device UI, and duplicate `br.json`. Lynx scan script lives under `deploy/lynx/`.
- Controllers store a `vehicle` column (from `VEHICLE` in `.env`) for merged fleet queries.
