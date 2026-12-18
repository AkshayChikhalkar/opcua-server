from __future__ import annotations

from pathlib import Path

import pytest

from nodes import (
    checked_tailscale,
    env_from_identity,
    fail,
    load_fleet,
    resolve,
    slugify,
    write_env,
)


def test_fleet_loads_known_nodes() -> None:
    fleet = load_fleet()
    assert "cargo" in fleet["nodes"]
    assert "heinrich" in fleet["nodes"]
    assert fleet["nodes"]["cargo"]["ip"] == "192.168.140.21"
    assert fleet["nodes"]["cargo"]["tailscale"].startswith("100.")


def test_slugify_vehicle_names() -> None:
    assert slugify("Cargo") == "cargo"
    assert slugify("New Vehicle") == "new-vehicle"


def test_tailscale_rejects_lan() -> None:
    with pytest.raises(SystemExit):
        checked_tailscale("192.168.140.21", "test")


def test_resolve_cargo() -> None:
    identity = resolve("cargo")
    assert identity["node"] == "cargo"
    assert identity["vehicle"] == "Cargo"
    assert identity["slug"] == "cargo"
    assert identity["home_dashboard"] == "br-x90"
    assert identity["tailscale"] == "100.88.112.77"


def test_env_from_identity_keeps_lan_and_localhost_db() -> None:
    identity = resolve("cargo")
    env = env_from_identity(identity)
    assert env["GRAFANA_ROOT_URL"] == "http://192.168.140.21/"
    assert env["POSTGRES_HOST"] == "127.0.0.1"
    assert env["TAILSCALE_IP"] == "100.88.112.77"
    assert env["VEHICLE"] == "Cargo"


def test_write_env_quotes_vehicle(tmp_path: Path) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text("POSTGRES_PASSWORD=secret\n", encoding="utf-8")
    write_env(
        {
            "VEHICLE": "New Vehicle",
            "GRAFANA_DOMAIN": "192.168.140.23",
        },
        env_path,
    )
    text = env_path.read_text(encoding="utf-8")
    assert 'VEHICLE="New Vehicle"' in text
    assert "POSTGRES_PASSWORD=secret" in text


def test_fail_exits() -> None:
    with pytest.raises(SystemExit):
        fail("boom")


def test_vehicle_name_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    from recorder_common import vehicle_name

    monkeypatch.setenv("VEHICLE", "Heinrich")
    monkeypatch.delenv("VEHICLE_SLUG", raising=False)
    monkeypatch.delenv("NODE", raising=False)
    assert vehicle_name() == "Heinrich"
