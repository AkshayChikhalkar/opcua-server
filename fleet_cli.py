"""Operator CLI for the monocab fleet appliance.

  fleet version
  fleet list
  fleet validate
  fleet apply [--node NAME] [--nic]
  fleet status [--node NAME]
"""

from __future__ import annotations

import argparse
import socket
import subprocess
import sys

from apply_node import render_dashboards, render_nginx, set_windows_address
from nodes import (
    ENV_PATH,
    ROOT,
    env_from_identity,
    load_fleet,
    read_env,
    read_local,
    resolve,
    write_env,
)
from recorder_common import connect_postgres, load_env_file, postgres_enabled, version


def cmd_version(_args: argparse.Namespace) -> int:
    print(version())
    return 0


def cmd_list(_args: argparse.Namespace) -> int:
    fleet = load_fleet()
    home = fleet["home_dashboard"]
    print("%-14s %-16s %-16s %-16s %s" % ("NODE", "HALL", "TAILSCALE", "VEHICLE", "HOME"))
    for name, entry in sorted(fleet["nodes"].items()):
        print(
            "%-14s %-16s %-16s %-16s %s"
            % (
                name,
                entry["ip"],
                entry.get("tailscale") or "-",
                entry["vehicle"],
                entry.get("home_dashboard") or home,
            )
        )
    return 0


def cmd_validate(_args: argparse.Namespace) -> int:
    fleet = load_fleet()
    print("nodes.json OK (%d node(s))" % len(fleet["nodes"]))
    local = read_local()
    if local is None:
        print("node.local.json missing (ok until apply on a hall PC)")
    else:
        identity = resolve(local["node"])
        print("node.local.json -> %s (%s)" % (identity["node"], identity["vehicle"]))
    for name in ("ecu.local.json", "lynx.local.json", "br.local.json", "deploy.local.json", ".env"):
        path = ROOT / name
        print("%s %s" % (name, "present" if path.is_file() else "missing"))
    if not (ROOT / "deploy" / "grafana" / "dashboards").is_dir():
        print("dashboard templates missing", file=sys.stderr)
        return 1
    print("validate OK")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    identity = resolve(args.node)
    write_env(env_from_identity(identity))
    render_dashboards(identity["vehicle"], identity["slug"])
    render_nginx(identity["home_dashboard"])
    print("%s is %s" % (identity["node"], identity["ip"]))
    print("vehicle %s" % identity["vehicle"])
    print("hall http://%s/d/%s" % (identity["ip"], identity["home_dashboard"]))
    remote = identity.get("tailscale")
    if remote:
        print("remote http://%s:3000/d/%s" % (remote, identity["home_dashboard"]))
        print("remote http://%s/d/%s" % (remote, identity["home_dashboard"]))
    if args.nic:
        set_windows_address(identity["ip"], int(identity["prefix"]), identity["gateway"])
    return 0


def _ping(host: str) -> bool:
    flag = "-n" if sys.platform == "win32" else "-c"
    try:
        completed = subprocess.run(
            ["ping", flag, "1", "-w", "1000" if sys.platform == "win32" else "1", host],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return False
    out = (completed.stdout or "") + (completed.stderr or "")
    return "TTL=" in out or "ttl=" in out


def _tcp(host: str, port: int, timeout: float = 0.8) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _probe(label: str, host: str) -> None:
    ping = "up" if _ping(host) else "down"
    http = "open" if _tcp(host, 80) else "closed"
    grafana = "open" if _tcp(host, 3000) else "closed"
    db = "open" if _tcp(host, 5432) else "closed"
    print("%-10s %s  ping=%s  :80=%s  :3000=%s  :5432=%s" % (label, host, ping, http, grafana, db))


def cmd_status(args: argparse.Namespace) -> int:
    load_env_file()
    env = read_env(ENV_PATH)
    try:
        identity = resolve(args.node or env.get("NODE"))
    except SystemExit:
        if args.node:
            raise
        print("No applied node. Run: fleet apply --node <name>")
        return 1

    print("node %s" % identity["node"])
    print("vehicle %s" % identity["vehicle"])
    print("version %s" % version())
    _probe("hall", identity["ip"])
    if identity.get("tailscale"):
        _probe("tailscale", identity["tailscale"])

    if not postgres_enabled():
        print("postgres credentials missing in .env")
        return 0
    try:
        connection = connect_postgres()
    except Exception as exc:
        print("postgres connect failed: %s" % exc)
        return 1
    try:
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT c.name, rs.listening, rs.last_seen
                FROM recorder_status rs
                JOIN controllers c ON c.id = rs.controller_id
                ORDER BY c.name
                """
            )
            rows = cur.fetchall()
    finally:
        connection.close()
    if not rows:
        print("recorder_status: no rows")
        return 0
    print("recorders:")
    for name, listening, last_seen in rows:
        print("  %-24s listening=%s last_seen=%s" % (name, listening, last_seen))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fleet", description="Monocab fleet operator CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("version", help="Print product version").set_defaults(func=cmd_version)
    sub.add_parser("list", help="List nodes from nodes.json").set_defaults(func=cmd_list)
    sub.add_parser("validate", help="Validate fleet and local files").set_defaults(func=cmd_validate)

    apply_parser = sub.add_parser("apply", help="Apply node identity to this checkout")
    apply_parser.add_argument("--node", help="Node id from nodes.json")
    apply_parser.add_argument("--nic", action="store_true", help="Set the Windows adapter address")
    apply_parser.set_defaults(func=cmd_apply)

    status_parser = sub.add_parser("status", help="Probe hall/Tailscale ports and recorder_status")
    status_parser.add_argument("--node", help="Node id from nodes.json")
    status_parser.set_defaults(func=cmd_status)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nStopped.")
        raise SystemExit(1)
