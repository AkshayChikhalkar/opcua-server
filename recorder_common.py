"""Shared env and Postgres helpers for the recorders."""

from __future__ import annotations

import os
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parent


def load_env_file(path: Path | None = None) -> None:
    env_path = path or (ROOT / ".env")
    if not env_path.is_file():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def postgres_enabled() -> bool:
    load_env_file()
    return bool(os.environ.get("POSTGRES_PASSWORD"))


def connect_postgres() -> psycopg.Connection:
    load_env_file()
    connection = psycopg.connect(
        host=os.environ.get("POSTGRES_HOST", "127.0.0.1"),
        port=int(os.environ.get("POSTGRES_PORT", "5432")),
        user=os.environ.get("POSTGRES_USER", "recorder"),
        password=os.environ["POSTGRES_PASSWORD"],
        dbname=os.environ.get("POSTGRES_DB", "recorder"),
        autocommit=True,
    )
    with connection.cursor() as cur:
        cur.execute(
            """
            ALTER TABLE controllers
            ADD COLUMN IF NOT EXISTS vehicle text NOT NULL DEFAULT 'unknown'
            """
        )
    return connection


def vehicle_name() -> str:
    """Vehicle label stored on controllers. Prefers display name, then slug, then node."""
    load_env_file()
    for key in ("VEHICLE", "VEHICLE_SLUG", "NODE"):
        value = (os.environ.get(key) or "").strip().strip('"')
        if value:
            return value
    return "unknown"


def upsert_controller(cur, name: str, endpoint: str, vehicle: str | None = None) -> int:
    """Insert or refresh a controller row, including its vehicle tag."""
    label = vehicle or vehicle_name()
    cur.execute(
        """
        INSERT INTO controllers (name, endpoint, vehicle)
        VALUES (%s, %s, %s)
        ON CONFLICT (endpoint) DO UPDATE
            SET name = EXCLUDED.name,
                vehicle = EXCLUDED.vehicle
        RETURNING id
        """,
        (name, endpoint, label),
    )
    return cur.fetchone()[0]


def version() -> str:
    path = ROOT / "VERSION"
    if path.is_file():
        return path.read_text(encoding="utf-8").strip()
    return "0.0.0"
