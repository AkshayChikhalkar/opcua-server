"""Build the recorder image once and start it on one or all nodes.

  python deploy.py
  python deploy.py --node cargo
  python deploy.py --node heinrich

deploy.local.json lists SSH logins per node. nodes.json supplies addresses.
Each node gets its own .env (vehicle/node tags) while sharing local device files.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import paramiko

from nodes import ROOT, env_from_identity, read_env, resolve, write_env

CONFIG_PATH = ROOT / "deploy.local.json"
IMAGE = "opcua-recorders:latest"
UPLOADS = (
    "docker-compose.recorders.yml",
    "ecu.local.json",
    "lynx.local.json",
)
OPTIONAL_UPLOADS = (
    "br.local.json",
)
# Lynx runs on the Windows host (USB Bluetooth). Docker only runs B&R + ECU.
HOST_LYNX_UPLOADS = (
    ("lynx_recorder.py", "lynx_recorder.py"),
    ("recorder_common.py", "recorder_common.py"),
    ("requirements-lynx.txt", "requirements-lynx.txt"),
    ("deploy/windows/start-lynx.ps1", "start-lynx.ps1"),
)


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    sys.exit(1)


def load_targets(selected: str | None) -> list[dict]:
    if not CONFIG_PATH.is_file():
        fail("Missing deploy.local.json. Copy deploy.local.example.json and set node logins.")
    raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    targets: list[dict] = []

    if isinstance(raw.get("nodes"), dict) and raw["nodes"]:
        for name, entry in raw["nodes"].items():
            if selected and name != selected:
                continue
            if not isinstance(entry, dict):
                fail("deploy.local.json nodes.%s must be an object" % name)
            missing = [key for key in ("user", "password", "remote_dir") if not entry.get(key)]
            if missing:
                fail("deploy.local.json nodes.%s missing: %s" % (name, ", ".join(missing)))
            targets.append({"node": name, **entry})
    else:
        missing = [key for key in ("node", "user", "password", "remote_dir") if not raw.get(key)]
        if missing:
            fail("deploy.local.json is missing: %s" % ", ".join(missing))
        if selected and raw["node"] != selected:
            fail("deploy.local.json only has node %s" % raw["node"])
        targets.append(raw)

    if not targets:
        fail("No deploy targets matched.")

    resolved: list[dict] = []
    for target in targets:
        identity = resolve(str(target["node"]))
        resolved.append(
            {
                **target,
                "node": identity["node"],
                "host": identity.get("tailscale") or identity["ip"],
                "hall_ip": identity["ip"],
                "vehicle": identity["vehicle"],
            }
        )
    return resolved


def node_env_file(node_id: str, directory: Path) -> Path:
    identity = resolve(node_id)
    values = read_env()
    values.update(env_from_identity(identity))
    path = directory / (".env.%s" % node_id)
    write_env(values, path)
    return path


def run_local(command: list[str]) -> None:
    print("+", " ".join(command), flush=True)
    subprocess.run(command, cwd=ROOT, check=True)


def remote_command(client: paramiko.SSHClient, command: str, timeout: int = 600) -> None:
    print("$", command, flush=True)
    _stdin, stdout, stderr = client.exec_command(command, timeout=timeout)
    out = stdout.read().decode("utf-8", "replace")
    err = stderr.read().decode("utf-8", "replace")
    code = stdout.channel.recv_exit_status()
    if out:
        print(out, end="" if out.endswith("\n") else "\n")
    if err:
        print(err, end="" if err.endswith("\n") else "\n", file=sys.stderr)
    if code != 0:
        raise RuntimeError("Remote command failed (%s): %s" % (code, command))


def deploy_one(target: dict, tar_path: Path, env_path: Path) -> str:
    node = target["node"]
    host = target["host"]
    remote_dir = str(target["remote_dir"]).replace("\\", "/")
    print("[%s] Connecting to %s" % (node, host), flush=True)
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(
        host,
        username=target["user"],
        password=target["password"],
        timeout=20,
        allow_agent=False,
        look_for_keys=False,
    )
    try:
        sftp = client.open_sftp()
        try:
            sftp.mkdir(remote_dir)
        except OSError:
            pass

        def progress(sent: int, total: int) -> None:
            if total and (sent == total or sent % (25 * 1024 * 1024) < 1024 * 1024):
                print("[%s] uploaded %.0f / %.0f MB" % (node, sent / 1e6, total / 1e6), flush=True)

        for name in (*UPLOADS, *OPTIONAL_UPLOADS):
            path = ROOT / name
            if not path.is_file():
                continue
            print("[%s] upload %s" % (node, name), flush=True)
            sftp.put(str(path), remote_dir + "/" + name)
        for src_name, dest_name in HOST_LYNX_UPLOADS:
            path = ROOT / src_name
            if not path.is_file():
                raise RuntimeError("Missing %s" % src_name)
            print("[%s] upload %s" % (node, dest_name), flush=True)
            sftp.put(str(path), remote_dir + "/" + dest_name)
        print("[%s] upload .env" % node, flush=True)
        sftp.put(str(env_path), remote_dir + "/.env")
        print("[%s] upload image" % node, flush=True)
        remote_tar = remote_dir + "/opcua-recorders.tar"
        sftp.put(str(tar_path), remote_tar, callback=progress)
        sftp.close()

        windows_dir = remote_dir.replace("/", "\\")
        remote_command(client, "docker load -i %s\\opcua-recorders.tar" % windows_dir)
        remote_command(client, "del /q %s\\opcua-recorders.tar" % windows_dir)
        remote_command(
            client,
            "cd /d %s && docker compose -f docker-compose.recorders.yml up -d" % windows_dir,
        )
        remote_command(client, "docker compose -f %s\\docker-compose.recorders.yml ps" % windows_dir)
        remote_command(client, "docker logs --tail 20 opcua-recorders-recorders-1")
        print("[%s] starting host Lynx (Bluetooth dongle)" % node, flush=True)
        remote_command(
            client,
            'powershell -NoProfile -ExecutionPolicy Bypass -File "%s\\start-lynx.ps1"' % windows_dir,
            timeout=300,
        )
    finally:
        client.close()
    return node


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deploy recorder image to one or all fleet nodes.")
    parser.add_argument("--node", help="Deploy only this node id from deploy.local.json")
    args = parser.parse_args(argv)

    targets = load_targets(args.node)
    for name in UPLOADS:
        if not (ROOT / name).is_file():
            fail("Missing %s" % name)
    if not (ROOT / "br.local.json").is_file() and (ROOT / "br.local.example.json").is_file():
        (ROOT / "br.local.json").write_text(
            (ROOT / "br.local.example.json").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        print("Created br.local.json from example", flush=True)

    print(
        "Deploying to %s"
        % ", ".join("%s (%s)" % (item["node"], item["host"]) for item in targets),
        flush=True,
    )
    run_local(["docker", "build", "-t", IMAGE, "."])
    with tempfile.TemporaryDirectory(prefix="opcua-deploy-") as tmp:
        tmp_dir = Path(tmp)
        tar_path = tmp_dir / "opcua-recorders.tar"
        print("+ docker save %s" % IMAGE, flush=True)
        with tar_path.open("wb") as handle:
            subprocess.run(["docker", "save", IMAGE], stdout=handle, cwd=ROOT, check=True)
        print("Image archive is %.0f MB" % (tar_path.stat().st_size / 1e6), flush=True)

        env_files = {item["node"]: node_env_file(item["node"], tmp_dir) for item in targets}
        errors: list[str] = []
        workers = min(len(targets), 4)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {
                pool.submit(deploy_one, item, tar_path, env_files[item["node"]]): item["node"]
                for item in targets
            }
            for future in as_completed(futures):
                node = futures[future]
                try:
                    future.result()
                    print("[%s] Deployed." % node, flush=True)
                except Exception as exc:
                    errors.append("%s: %s" % (node, exc))
                    print("[%s] FAILED: %s" % (node, exc), file=sys.stderr, flush=True)

    if errors:
        print("Deploy finished with errors:", file=sys.stderr)
        for item in errors:
            print("  %s" % item, file=sys.stderr)
        return 1
    print("Deployed to %d node(s)." % len(targets), flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as exc:
        raise SystemExit(exc.returncode)
    except KeyboardInterrupt:
        print("\nStopped.")
        raise SystemExit(1)
