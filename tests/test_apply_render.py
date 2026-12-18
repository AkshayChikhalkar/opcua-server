from __future__ import annotations

import json
from pathlib import Path

import pytest

from apply_node import render_dashboards, render_nginx
from fleet_cli import main
from recorder_common import version


def test_version_file() -> None:
    assert version() == "0.1.0"


def test_fleet_list_and_validate() -> None:
    assert main(["version"]) == 0
    assert main(["list"]) == 0
    assert main(["validate"]) == 0


def test_render_dashboards_replaces_vehicle(tmp_path: Path) -> None:
    dest = tmp_path / "rendered"
    render_dashboards("New Vehicle", "new-vehicle", dest)
    br = json.loads((dest / "dashboards/br/br-x90.json").read_text(encoding="utf-8"))
    lynx = json.loads((dest / "dashboards/lynx/lynx-bms.json").read_text(encoding="utf-8"))
    ecu = json.loads((dest / "dashboards/safety-control-ecu.json").read_text(encoding="utf-8"))
    assert br["title"] == "New Vehicle · B&R X90"
    assert br["tags"][0] == "new-vehicle"
    assert lynx["title"] == "New Vehicle · Lynx BMS"
    assert ecu["spec"]["title"] == "New Vehicle · Safety ECU"
    assert "new-vehicle" in ecu["spec"]["tags"]
    for path in (dest / "provisioning/dashboards").glob("*.yml"):
        text = path.read_text(encoding="utf-8")
        assert 'folder: "New Vehicle"' in text
        assert "__VEHICLE" not in text
    blob = "".join(path.read_text(encoding="utf-8") for path in dest.rglob("*") if path.is_file())
    assert "__VEHICLE" not in blob


def test_render_nginx_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import apply_node

    out = tmp_path / "default.conf"
    monkeypatch.setattr(apply_node, "NGINX_CONF", out)
    render_nginx("lynx-bms")
    text = out.read_text(encoding="utf-8")
    assert "return 302 /d/lynx-bms;" in text
    assert "__HOME_DASHBOARD__" not in text
