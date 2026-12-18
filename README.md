# Monocab fleet telemetry

Per-vehicle appliance: OPC UA (Safety ECU, B&R X90) and Lynx BMS into TimescaleDB, with Grafana dashboards. Each hall PC is one vehicle. This repo is the source of truth for fleet addresses and vehicle names.

**Version:** see [VERSION](VERSION) · **Changelog:** [CHANGELOG.md](CHANGELOG.md) · **Ops:** [docs/OPERATIONS.md](docs/OPERATIONS.md)

## Architecture

```text
Hall PC (one vehicle)
  recorders  →  TimescaleDB (localhost:5432)
                     ↓
                  Grafana (:3000) ← nginx (:80)  →  home board /d/br-x90
```

Remote access uses Tailscale (`100.x:3000`). Hall access uses `192.168.140.x`. Grafana root URL stays on the hall IP so local traffic does not go through Tailscale.

## Fleet

[`nodes.json`](nodes.json) lists every node:

| Node | Hall | Tailscale | Vehicle |
| --- | --- | --- | --- |
| cargo | 192.168.140.21 | 100.88.112.77 | Cargo |
| heinrich | 192.168.140.22 | 100.70.120.118 | Heinrich |

Device logins stay on the PC in gitignored files: `ecu.local.json`, `lynx.local.json`, `br.local.json`, `deploy.local.json`, `.env`.

## Quickstart (hall PC)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

copy node.local.example.json node.local.json
# set "node": "cargo" or "heinrich"

python -m fleet_cli apply
docker compose up -d
```

Open:

- Hall: `http://192.168.140.21/`
- Remote: `http://100.88.112.77:3000/`

Both land on the home board. Change `home_dashboard` in `nodes.json` if needed (`br-x90`, `lynx-bms`, `safety-control-ecu`).

Set the static hall address (Administrator):

```powershell
python -m fleet_cli apply --nic
```

## CLI

```powershell
python -m fleet_cli version
python -m fleet_cli list
python -m fleet_cli validate
python -m fleet_cli apply [--node NAME] [--nic]
python -m fleet_cli status [--node NAME]
```

After `pip install -e .`, the `fleet` command is also available.

`python apply_node.py` still works; it calls `fleet apply`.

## Recorders

B&R and ECU run in Docker. Lynx runs on the Windows host so the USB Bluetooth dongle works (`lynx.local.json` → `"source": "bluetooth"`).

```powershell
python deploy.py
# or locally:
docker compose -f docker-compose.recorders.yml up -d --build
python lynx_recorder.py
```

Deploy recorders to the fleet (build once, push in parallel):

```powershell
copy deploy.local.example.json deploy.local.json
# set SSH logins for each node
python deploy.py
python deploy.py --node cargo
```

## OPC UA client (lab)

Controller credentials live in `ecu.local.json` (gitignored).

```powershell
python ecu_client.py
python ecu_client.py --scan --subnet 192.168.1.0/24
```

## Security model (this release)

- Hall kiosk: Grafana anonymous Viewer over HTTP on the office LAN.
- Remote: Tailscale only; do not publish Postgres on the LAN (bound to `127.0.0.1`).
- On hall nodes: `tailscale set --accept-routes=false` so office traffic stays local.
- Secrets are local files, not committed. TLS and mandatory Grafana login are out of scope for 0.1.0.

## Develop

```powershell
pip install -r requirements-dev.txt
ruff check .
pytest -q
```

CI runs ruff and pytest on GitHub Actions.
