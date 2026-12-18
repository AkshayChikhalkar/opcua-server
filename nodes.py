"""Fleet catalog. nodes.json is the list of vehicles and their addresses."""

from __future__ import annotations

import ipaddress
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FLEET_PATH = ROOT / "nodes.json"
LOCAL_PATH = ROOT / "node.local.json"
ENV_PATH = ROOT / ".env"

NODE_ID = re.compile(r"[a-z][a-z0-9-]{0,31}")
VEHICLE_TEXT = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._'()-]{0,63}")
ENV_NAME = re.compile(r"[A-Z][A-Z0-9_]{0,31}")
ENV_BARE = re.compile(r"[A-Za-z0-9_.:/-]+")
IDENTITY_FIELDS = ("ip", "tailscale", "vehicle", "home_dashboard")
HOME_DASHBOARDS = {
    "br-x90": "/var/lib/grafana/dashboards/br/br-x90.json",
    "lynx-bms": "/var/lib/grafana/dashboards/lynx/lynx-bms.json",
    "safety-control-ecu": "/var/lib/grafana/dashboards/ecu/safety-control-ecu.json",
}
DEFAULT_HOME_DASHBOARD = "br-x90"
TAILSCALE_CGNAT = ipaddress.ip_network("100.64.0.0/10")


def fail(message: str) -> None:
    print(message)
    sys.exit(1)


def checked_ip(value: object, label: str) -> str:
    if not isinstance(value, str):
        fail("%s must be an IP address" % label)
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        fail("%s is not an IP address: %s" % (label, value))


def slugify(vehicle: str) -> str:
    folded = unicodedata.normalize("NFKD", vehicle).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", folded.lower()).strip("-")
    if not slug:
        fail("vehicle name %r needs a letter or number" % vehicle)
    return slug


def checked_vehicle(value: object, label: str) -> str:
    if not isinstance(value, str) or VEHICLE_TEXT.fullmatch(value) is None:
        fail("%s must be a short name of letters, numbers, spaces, and . _ ' ( ) -" % label)
    return value


def checked_home(value: object, label: str) -> str:
    if not isinstance(value, str) or value not in HOME_DASHBOARDS:
        known = ", ".join(sorted(HOME_DASHBOARDS))
        fail("%s must be one of: %s" % (label, known))
    return value


def checked_tailscale(value: object, label: str) -> str:
    address = checked_ip(value, label)
    if ipaddress.ip_address(address) not in TAILSCALE_CGNAT:
        fail("%s must be a Tailscale address (100.x): %s" % (label, address))
    return address


def load_fleet() -> dict:
    if not FLEET_PATH.is_file():
        fail("Missing nodes.json")
    fleet = json.loads(FLEET_PATH.read_text(encoding="utf-8"))
    nodes = fleet.get("nodes")
    if not isinstance(nodes, dict) or not nodes:
        fail("nodes.json needs a nodes object")
    prefix = fleet.get("prefix")
    if not isinstance(prefix, int) or not 1 <= prefix <= 32:
        fail("nodes.json prefix must be a number from 1 to 32")
    fleet["gateway"] = checked_ip(fleet.get("gateway"), "nodes.json gateway")
    if "home_dashboard" in fleet:
        fleet["home_dashboard"] = checked_home(fleet.get("home_dashboard"), "nodes.json home_dashboard")
    else:
        fleet["home_dashboard"] = DEFAULT_HOME_DASHBOARD
    seen: dict[str, str] = {}
    for name, entry in nodes.items():
        if NODE_ID.fullmatch(name) is None:
            fail("Node id %r must be lowercase letters, numbers, and hyphens" % name)
        if not isinstance(entry, dict):
            fail("nodes.json entry %s must be an object" % name)
        entry["ip"] = checked_ip(entry.get("ip"), "nodes.json %s ip" % name)
        entry["vehicle"] = checked_vehicle(entry.get("vehicle"), "nodes.json %s vehicle" % name)
        if "tailscale" in entry and entry.get("tailscale") not in (None, ""):
            entry["tailscale"] = checked_tailscale(entry.get("tailscale"), "nodes.json %s tailscale" % name)
        elif "tailscale" in entry:
            del entry["tailscale"]
        if "home_dashboard" in entry:
            entry["home_dashboard"] = checked_home(
                entry.get("home_dashboard"),
                "nodes.json %s home_dashboard" % name,
            )
        other = seen.get(entry["ip"])
        if other:
            fail("nodes.json uses %s for both %s and %s" % (entry["ip"], other, name))
        seen[entry["ip"]] = name
        for key, value in entry.items():
            if key in IDENTITY_FIELDS:
                continue
            if isinstance(value, bool) or not isinstance(value, (str, int, float)):
                fail("nodes.json %s.%s must be text or a number" % (name, key))
            if ENV_NAME.fullmatch(key.upper()) is None:
                fail("nodes.json field %s cannot be used as a setting name" % key)
    return fleet


def node_entry(fleet: dict, name: str) -> dict:
    entry = fleet["nodes"].get(name)
    if not isinstance(entry, dict):
        known = ", ".join(sorted(fleet["nodes"]))
        fail("Unknown node %s. nodes.json has: %s" % (name, known))
    return entry


def read_local() -> dict | None:
    if not LOCAL_PATH.is_file():
        return None
    local = json.loads(LOCAL_PATH.read_text(encoding="utf-8"))
    if not isinstance(local, dict):
        fail("node.local.json must be an object")
    node = local.get("node")
    if not isinstance(node, str) or NODE_ID.fullmatch(node) is None:
        fail("node.local.json needs a node id")
    if "vehicle" in local:
        local["vehicle"] = checked_vehicle(local.get("vehicle"), "node.local.json vehicle")
    return local


def resolve(node_id: str | None = None) -> dict:
    """The selected node, with a local vehicle name overriding the catalog."""
    fleet = load_fleet()
    local = read_local()
    selected = node_id or (None if local is None else local.get("node"))
    if not isinstance(selected, str) or not selected:
        fail("Missing node.local.json. Copy node.local.example.json and set node, or pass --node.")
    entry = node_entry(fleet, selected)
    vehicle = entry["vehicle"]
    if local is not None and local.get("node") == selected and local.get("vehicle"):
        vehicle = local["vehicle"]
    home = entry.get("home_dashboard") or fleet["home_dashboard"]
    identity = {
        "node": selected,
        "ip": entry["ip"],
        "vehicle": vehicle,
        "slug": slugify(vehicle),
        "gateway": fleet["gateway"],
        "prefix": fleet["prefix"],
        "home_dashboard": home,
        "home_dashboard_path": HOME_DASHBOARDS[home],
    }
    if entry.get("tailscale"):
        identity["tailscale"] = entry["tailscale"]
    for key, value in entry.items():
        if key in IDENTITY_FIELDS:
            continue
        identity[key] = value
    return identity


def read_env(path: Path | None = None) -> dict[str, str]:
    env_path = path or ENV_PATH
    if not env_path.is_file():
        return {}
    found: dict[str, str] = {}
    for line in env_path.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        found[key.strip()] = value.strip().strip('"')
    return found


def write_env(values: dict[str, str], path: Path | None = None) -> None:
    env_path = path or ENV_PATH
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.is_file() else []
    seen: set[str] = set()
    updated: list[str] = []
    for line in lines:
        key = line.split("=", 1)[0] if "=" in line and not line.startswith("#") else ""
        if key in values:
            updated.append("%s=%s" % (key, env_literal(values[key])))
            seen.add(key)
        else:
            updated.append(line)
    for key, value in values.items():
        if key not in seen:
            updated.append("%s=%s" % (key, env_literal(value)))
    env_path.write_text("\n".join(updated).rstrip() + "\n", encoding="utf-8")


def env_literal(value: str) -> str:
    if ENV_BARE.fullmatch(value):
        return value
    return '"%s"' % value.replace('"', "")


def env_from_identity(identity: dict) -> dict[str, str]:
    ip = identity["ip"]
    values = {
        "NODE": identity["node"],
        "VEHICLE": identity["vehicle"],
        "VEHICLE_SLUG": identity["slug"],
        "GRAFANA_DOMAIN": ip,
        "GRAFANA_ROOT_URL": "http://%s/" % ip,
        "HOME_DASHBOARD": identity["home_dashboard"],
        "HOME_DASHBOARD_PATH": identity["home_dashboard_path"],
        # Keep DB on the node. Recorders must not send samples over Tailscale.
        "POSTGRES_HOST": "127.0.0.1",
    }
    if identity.get("tailscale"):
        values["TAILSCALE_IP"] = identity["tailscale"]
    for key, value in identity.items():
        if key in (
            "node",
            "ip",
            "tailscale",
            "vehicle",
            "slug",
            "gateway",
            "prefix",
            "home_dashboard",
            "home_dashboard_path",
        ):
            continue
        values[key.upper()] = str(value)
    return values
