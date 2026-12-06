#!/usr/bin/env python3
"""Local pre-publication audit and backup. Never changes repository visibility."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile

REPO = "millee91/Eden-Nextendo"
MIRROR = "millee91/NexDen-Releases"
BASE = f"repos/{REPO}"

def gh(*args, output=None):
    cmd = ["gh", *args]
    if output is None:
        return subprocess.check_output(cmd)
    with output.open("wb") as stream:
        subprocess.run(cmd, stdout=stream, check=True)

def api(endpoint):
    return json.loads(gh("api", endpoint))

def pages(endpoint, key=None):
    sep = "&" if "?" in endpoint else "?"
    result = []
    for page in range(1, 10001):
        payload = api(f"{endpoint}{sep}per_page=100&page={page}")
        values = payload[key] if key else payload
        result.extend(values)
        if len(values) < 100:
            return result
    raise RuntimeError("Pagination limit reached")

def inventory():
    if not api(f"repos/{MIRROR}")["private"]:
        raise RuntimeError("Release repository must remain private")
    if not api(BASE)["private"]:
        print("WARNING: source repository is public; existing assets may already be exposed.", file=sys.stderr)
    return {
        "releases": pages(f"{BASE}/releases"),
        "artifacts": pages(f"{BASE}/actions/artifacts", "artifacts"),
        "runs": pages(f"{BASE}/actions/runs", "workflow_runs"),
        "caches": pages(f"{BASE}/actions/caches", "actions_caches"),
    }

def digest(path):
    with path.open("rb") as stream:
        h = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def validate_zip(path):
    with zipfile.ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise RuntimeError(f"Corrupt archive: {path}")

def download(endpoint, path, *, expected_size=None, expected_digest=None, zipped=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    gh("api", "-H", "Accept: application/octet-stream", endpoint, output=path)
    if expected_size is not None and path.stat().st_size != expected_size:
        raise RuntimeError(f"Size mismatch: {path}")
    if expected_digest and expected_digest.startswith("sha256:") and digest(path) != expected_digest[7:]:
        raise RuntimeError(f"Digest mismatch: {path}")
    if zipped:
        validate_zip(path)

def snapshot(root, items):
    if root.exists():
        raise RuntimeError("Backup directory must not already exist")
    root.mkdir(parents=True)
    subprocess.run(["git", "clone", "--mirror", f"https://github.com/{REPO}.git", str(root / "source.git")], check=True)
    subprocess.run(["git", "-C", str(root / "source.git"), "fsck", "--full"], check=True)
    (root / "inventory.json").write_text(json.dumps(items, indent=2), encoding="utf-8")
    for release in items["releases"]:
        for asset in release["assets"]:
            name = asset["name"]
            if Path(name).name != name or name in (".", "..") or "\\" in name:
                raise RuntimeError("Unsafe release asset name")
            download(f"{BASE}/releases/assets/{asset['id']}", root / "releases" / str(release["id"]) / name,
                     expected_size=asset["size"], expected_digest=asset.get("digest"))
    for artifact in items["artifacts"]:
        if not artifact["expired"]:
            download(f"{BASE}/actions/artifacts/{artifact['id']}/zip", root / "artifacts" / f"{artifact['id']}.zip", zipped=True)
    # Logs can be unavailable after retention expiry. Fail closed if download fails.
    for run in items["runs"]:
        if run["status"] != "completed":
            raise RuntimeError("A workflow is still active; disable Actions and retry")
        download(f"{BASE}/actions/runs/{run['id']}/logs", root / "logs" / f"{run['id']}.zip", zipped=True)
    manifest = {}
    for folder in ("releases", "artifacts", "logs"):
        for path in (root / folder).rglob("*"):
            if path.is_file():
                manifest[str(path.relative_to(root))] = digest(path)
    (root / "checksums.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("Backup complete. Cache contents cannot be exported with this script. Keep the backup private.")
    print("Scan full history with: gitleaks git --log-opts=--all --redact " + str(root / "source.git"))
    print("Scan archived logs, binaries and release notes separately. No deletion performed.")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup", type=Path, help="New local private backup directory; default is read-only inventory")
    args = parser.parse_args()
    items = inventory()
    print(json.dumps({key: len(value) for key, value in items.items()}, indent=2))
    print("Active workflows:", sum(run["status"] != "completed" for run in items["runs"]))
    if args.backup:
        if api(f"{BASE}/actions/permissions")["enabled"]:
            raise RuntimeError("Disable source repository Actions before backup to prevent new runs")
        snapshot(args.backup, items)

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Audit stopped: {exc}", file=sys.stderr)
        sys.exit(1)
