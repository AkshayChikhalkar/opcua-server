# Operations

## Add a vehicle

1. Add an entry to `nodes.json`:

```json
"new-vehicle": {
  "ip": "192.168.140.23",
  "tailscale": "100.x.x.x",
  "vehicle": "New Vehicle"
}
```

2. On that PC, create `node.local.json`:

```json
{ "node": "new-vehicle" }
```

3. Apply and start:

```powershell
python -m pip install -r requirements.txt
python -m fleet_cli apply
docker compose up -d
```

4. On hall nodes keep Tailscale off the LAN route:

```powershell
tailscale set --accept-routes=false
```

## Rotate secrets

| Secret | File | Notes |
| --- | --- | --- |
| Grafana admin | `.env` `GRAFANA_ADMIN_PASSWORD` | Restart Grafana after change |
| Postgres | `.env` `POSTGRES_PASSWORD` | Must match the running volume or recreate DB |
| OPC UA | `ecu.local.json` | Not committed |
| Lynx ad key | `lynx.local.json` | Not committed |
| Deploy SSH | `deploy.local.json` | Not committed; copy from `deploy.local.example.json` |

Never commit `.env` or `*.local.json`.

## Deploy recorders

`deploy.local.json` lists SSH logins for every node (see `deploy.local.example.json`). Addresses come from `nodes.json`.

```powershell
python deploy.py              # all nodes in parallel
python deploy.py --node cargo # one node
```

The image is built once. Each node gets its own `.env` (`NODE` / `VEHICLE`) so vehicle tags stay correct.

## Access

| Where | URL |
| --- | --- |
| Hall | `http://192.168.140.21/` |
| Remote Grafana | `http://100.88.112.77:3000/` |
| Remote via nginx | `http://100.88.112.77/` |

Home board defaults to `br-x90` (`home_dashboard` in `nodes.json`).

## Status

```powershell
python -m fleet_cli status
python -m fleet_cli validate
```

## Backup and restore

Docker volumes on the hall PC:

- `opcua-server_timescale_data` — Timescale samples
- `opcua-server_grafana_data` — Grafana settings

Example backup (PowerShell, Docker running):

```powershell
docker run --rm -v opcua-server_timescale_data:/data -v ${PWD}:/backup alpine tar czf /backup/timescale.tgz -C /data .
docker run --rm -v opcua-server_grafana_data:/data -v ${PWD}:/backup alpine tar czf /backup/grafana.tgz -C /data .
```

Retention: samples compress after 7 days and drop after 180 days (`deploy/postgres/init/03-retention.sql`). Existing volumes need those policies applied once by hand if the DB was created before that file existed.

## Lynx Bluetooth

Docker Desktop on Windows cannot see a USB Bluetooth dongle. Deploy therefore:

1. Runs B&R + ECU inside Docker (`RECORDERS=br,ecu`)
2. Runs `lynx_recorder.py` on the Windows host via `start-lynx.ps1` (needs Python 3 on PATH)

Set `"source": "bluetooth"` in `lynx.local.json`. Do not rely on Shelly.
