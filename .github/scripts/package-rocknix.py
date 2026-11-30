#!/usr/bin/env python3
"""Build a self-contained ROCKNIX Ports archive; never execute downloaded drivers in CI."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import urllib.parse

REPO = "bmdhacks/malisx2"
LIMIT = 100 * 1024 * 1024

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

def api(path):
    return json.loads(subprocess.check_output(["gh", "api", path]))

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    cache = Path(os.environ["RUNNER_TEMP"]) / "nextendo-rocknix-drivers"
    cache.mkdir(parents=True, exist_ok=True)
    releases = json.loads(subprocess.check_output(["gh", "api", "--paginate", "--slurp",
        f"repos/{REPO}/releases?per_page=100"]))
    releases = sorted((r for page in releases for r in page if not r["draft"] and r.get("published_at")),
                      key=lambda r: (r["published_at"], r["id"]), reverse=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        app = root / "eden-nextendo"
        app.mkdir()
        image = app / "Eden-Nextendo.AppImage"
        shutil.copy2(args.image, image)
        image.chmod(0o755)
        manifest = []
        for channel, pre in (("stable", False), ("prerelease", True)):
            selected = next((r for r in releases if r["prerelease"] == pre and any(
                re.fullmatch(r"malisx2-.*-aarch64\.tar\.gz", a["name"]) and a["state"] == "uploaded"
                for a in r["assets"])), None)
            if selected is None:
                print(f"No native MaliSX2 {channel}; skipping")
                continue
            assets = [a for a in selected["assets"] if re.fullmatch(r"malisx2-.*-aarch64\.tar\.gz", a["name"]) and a["state"] == "uploaded"]
            require(len(assets) == 1, "Ambiguous native MaliSX2 archive")
            asset = assets[0]
            digest = asset.get("digest", "")
            require(re.fullmatch(r"sha256:[0-9a-f]{64}", digest), "Missing release digest")
            require(0 < asset["size"] <= LIMIT, "Unexpected archive size")
            url = asset["browser_download_url"]
            require(url.startswith(f"https://github.com/{REPO}/releases/download/"), "Unexpected URL")
            archive = cache / digest[7:]
            if not archive.exists() or sha(archive) != digest[7:]:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Eden-Nextendo-CI"}), timeout=90) as response:
                    data = response.read(LIMIT + 1)
                require(len(data) == asset["size"] and hashlib.sha256(data).hexdigest() == digest[7:], "Driver checksum mismatch")
                archive.write_bytes(data)
            require(archive.stat().st_size == asset["size"], "Driver archive size mismatch")
            dest = app / "drivers" / channel
            dest.mkdir(parents=True)
            with tarfile.open(archive, "r:gz") as tar:
                members = tar.getmembers()
                require(len(members) < 2000 and sum(m.size for m in members) < 250 * 1024 * 1024, "Driver archive exceeds limits")
                for m in members:
                    n = PurePosixPath(m.name)
                    require(not n.is_absolute() and ".." not in n.parts and (m.isfile() or m.isdir()), "Unsafe driver archive member")
                tar.extractall(dest, filter="data")
            launchers = list(dest.rglob("run-with-malisx2.sh"))
            libs = list(dest.rglob("libvulkan_malisx2.so"))
            require(len(launchers) == len(libs) == 1, "Unexpected native driver package layout")
            elf = libs[0].read_bytes()[:64]
            require(elf[:6] == b"\x7fELF\x02\x01" and int.from_bytes(elf[18:20], "little") == 183, "Driver is not Linux AArch64 ELF")
            launchers[0].chmod(0o755)
            # Retain the release's license independently of the archive's notices.
            tag = urllib.parse.quote(selected["tag_name"], safe="")
            commit = api(f"repos/{REPO}/commits/{tag}")["sha"]
            license_data = base64.b64decode(api(f"repos/{REPO}/contents/LICENSE?ref={commit}")["content"])
            require(bool(license_data), "Missing driver license")
            (dest / "LICENSE-upstream").write_bytes(license_data)
            relative = launchers[0].relative_to(app).as_posix()
            require(re.fullmatch(r"[A-Za-z0-9_./-]+", relative), "Unexpected launcher path")
            manifest.append(dict(channel=channel, tag=selected["tag_name"], sha256=digest[7:], source_commit=commit, launcher=relative))
            make_launcher(root, f"Eden-Nextendo (MaliSX2 {channel}).sh", relative)
        (app / "drivers.json").write_text(json.dumps(manifest, indent=2) + "\n")
        make_launcher(root, "Eden-Nextendo.sh", None)
        (app / "README.txt").write_text(
            "Extract this package into the ROCKNIX roms/ports directory.\n"
            "Eden-Nextendo uses the system Vulkan driver by default.\n"
            "MaliSX2 launchers are optional and only for supported Mali kbase GPUs, not Panthor/Panfrost.\n"
            "Requires glibc >= 2.34, libdrm, libgbm and compatible WSI for MaliSX2.\n"
            "Nextendo Online requires account sign-in and a browser or registered desktop OAuth client.\n"
            "No system files, firmware or ROMs are installed. Physical ROCKNIX compatibility is unverified.\n")
        with tarfile.open(args.output, "w:gz") as tar:
            for item in sorted(root.iterdir()):
                tar.add(item, arcname=item.name)
        print(json.dumps(manifest, indent=2))

def make_launcher(root, name, driver):
    lines = [
        "#!/bin/sh", "set -eu",
        'HERE="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"',
        'APP="$HERE/eden-nextendo"',
        'export APPIMAGE_EXTRACT_AND_RUN=1',
        'export XDG_DATA_HOME=/storage/.local/share',
        'export XDG_CONFIG_HOME=/storage/.config',
        'export XDG_CACHE_HOME=/storage/.cache',
        'if [ -z "${QT_QPA_PLATFORM:-}" ]; then if [ -n "${DISPLAY:-}" ]; then export QT_QPA_PLATFORM=xcb; elif [ -n "${WAYLAND_DISPLAY:-}" ]; then export QT_QPA_PLATFORM=wayland; fi; fi',
        'mkdir -p /storage/.local/share /storage/.config /storage/.cache',
        'chmod +x "$APP/Eden-Nextendo.AppImage"',
    ]
    if driver:
        lines += [
            'if [ ! -e /dev/mali0 ]; then echo "MaliSX2 requires mali_kbase (/dev/mali0)" >&2; exit 1; fi',
            'DRIVER="$APP/' + driver + '"',
            'exec "$DRIVER" -- "$APP/Eden-Nextendo.AppImage" "$@"',
        ]
    else:
        lines.append('exec "$APP/Eden-Nextendo.AppImage" "$@"')
    file = root / name
    file.write_text("\n".join(lines) + "\n")
    file.chmod(0o755)

if __name__ == "__main__":
    main()
