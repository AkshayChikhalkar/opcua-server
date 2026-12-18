"""Apply one vehicle from nodes.json onto this PC.

  python apply_node.py
  python apply_node.py --node cargo
  python apply_node.py --nic

node.local.json selects the node. nodes.json holds its address, vehicle
name, and any other fields. Dashboard titles, folders, and tags are rendered
from that name. --nic sets the address on the Windows adapter and refuses
when that address already answers from another device.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from nodes import ROOT

GRAFANA = ROOT / "deploy" / "grafana"
RENDERED = GRAFANA / "rendered"
NGINX_TEMPLATE = ROOT / "deploy" / "nginx" / "templates" / "default.conf.template"
NGINX_CONF = ROOT / "deploy" / "nginx" / "default.conf"
TEMPLATE_ROOTS = (
    ("provisioning/dashboards", GRAFANA / "provisioning" / "dashboards"),
    ("dashboards", GRAFANA / "dashboards"),
)


def render_dashboards(vehicle: str, slug: str, dest: Path | None = None) -> Path:
    root = dest or RENDERED
    if root.exists():
        shutil.rmtree(root)
    for folder, src in TEMPLATE_ROOTS:
        if not src.is_dir():
            print("Missing dashboard templates in %s" % src)
            sys.exit(1)
        for path in src.rglob("*"):
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            text = text.replace("__VEHICLE_SLUG__", slug).replace("__VEHICLE__", vehicle)
            if "__VEHICLE" in text:
                print("Unresolved vehicle token in %s" % path)
                sys.exit(1)
            target = root / folder / path.relative_to(src)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8", newline="\n")
    return root


def render_nginx(home_dashboard: str) -> None:
    if not NGINX_TEMPLATE.is_file():
        print("Missing %s" % NGINX_TEMPLATE)
        sys.exit(1)
    text = NGINX_TEMPLATE.read_text(encoding="utf-8").replace("__HOME_DASHBOARD__", home_dashboard)
    if "__HOME_DASHBOARD__" in text:
        print("Unresolved home dashboard token in nginx template")
        sys.exit(1)
    NGINX_CONF.write_text(text, encoding="utf-8", newline="\n")


def set_windows_address(ip: str, prefix: int, gateway: str) -> None:
    if sys.platform != "win32":
        print("--nic sets the address on the Windows node itself.")
        sys.exit(1)
    if not 1 <= prefix <= 32:
        print("nodes.json prefix must be 1-32")
        sys.exit(1)
    mask_bits = (0xFFFFFFFF << (32 - prefix)) & 0xFFFFFFFF
    mask = "%d.%d.%d.%d" % (
        (mask_bits >> 24) & 255,
        (mask_bits >> 16) & 255,
        (mask_bits >> 8) & 255,
        mask_bits & 255,
    )
    script = """
$ErrorActionPreference = 'Stop'
$ip = $env:NODE_IP
$prefix = $env:NODE_PREFIX
$gateway = $env:NODE_GATEWAY
$mask = $env:NODE_MASK
$mine = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -eq $ip })
if ($mine.Count -gt 0) {
    Write-Host ("Already {0} on {1}" -f $ip, $mine[0].InterfaceAlias)
    exit 0
}
$ping = & ping -n 1 -w 1000 $ip | Out-String
if ($ping -match 'TTL=') {
    Write-Host "$ip already answers on the network. This PC was not changed."
    exit 2
}
$current = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -like '192.168.140.*' })
if ($current.Count -ne 1) {
    Write-Host ("This PC needs exactly one 192.168.140 address before it can be set. Found {0}." -f $current.Count)
    exit 3
}
$alias = $current[0].InterfaceAlias
Write-Host ("Setting {0} from {1} to {2}/{3}, gateway {4}" -f $alias, $current[0].IPAddress, $ip, $prefix, $gateway)
$proc = Start-Process -FilePath netsh -ArgumentList @('interface','ip','set','address',"name=$alias",'static',$ip,$mask,$gateway) -Wait -PassThru -NoNewWindow
exit $proc.ExitCode
"""
    env = os.environ.copy()
    env.update({
        "NODE_IP": ip,
        "NODE_PREFIX": str(prefix),
        "NODE_GATEWAY": gateway,
        "NODE_MASK": mask,
    })
    completed = subprocess.run(
        ["powershell", "-NoProfile", "-Command", "-"],
        input=script,
        text=True,
        env=env,
        check=False,
    )
    if completed.returncode != 0:
        sys.exit(completed.returncode)


def main(argv: list[str] | None = None) -> int:
    from fleet_cli import main as fleet_main

    return fleet_main(["apply", *(argv if argv is not None else sys.argv[1:])])


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nStopped.")
        raise SystemExit(1)
