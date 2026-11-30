#!/usr/bin/env python3
"""Bundle the latest stable and latest prerelease ARM64 Android GPU driver per repository.
Run only in trusted CI; never execute downloaded driver code on the runner.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import urllib.parse
import urllib.request
import zipfile

REPOS = {
    "malisx2": ("bmdhacks/malisx2", r"malisx2-.*\.zip"),
    "faux123": ("faux123/panvk-faux123-driver-rg556", r"panvk_faux123_.*\.adpkg\.zip"),
    "jimvulkan": ("JimVulkan/mali-panvk", r"mali-panvk-.*\.zip"),
    "fristone": ("FristOneRR/FristOneRR-Panvk-Driver", r"(?:PanVK-FristOneRR-.*|Panvk-Mali-G57-beta_[0-9]+\.[0-9]+\.[0-9]+)\.zip"),
    "turnipz": ("AlexSanz0902/turnip-sd865-z", r"(?:TurnipZ-.*|Turnip-Z-.*|Turnip-SD865-.*)\.zip"),
}
MAX_ZIP = 100 * 1024 * 1024
MAX_UNPACKED = 250 * 1024 * 1024

def api(path):
    return json.loads(subprocess.check_output(["gh", "api", path]))

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

def validate(path):
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        require(len(infos) <= 1000, "Too many ZIP entries")
        require(sum(i.file_size for i in infos) <= MAX_UNPACKED, "ZIP too large when unpacked")
        names = set()
        for i in infos:
            n = PurePosixPath(i.filename)
            require(not n.is_absolute() and ".." not in n.parts and "\\" not in i.filename
                    and not re.match(r"^[A-Za-z]:", i.filename)
                    and not stat.S_ISLNK(i.external_attr >> 16), "Unsafe ZIP path")
            require(i.filename not in names, "Duplicate ZIP entry")
            names.add(i.filename)
        require("meta.json" in names, "Missing root meta.json (not an Eden driver package)")
        require(z.getinfo("meta.json").file_size <= 500000, "Oversized meta.json")
        m = json.loads(z.read("meta.json"))
        for k in ("name", "description", "author", "vendor", "driverVersion", "libraryName"):
            require(isinstance(m.get(k), str) and bool(m[k].strip()), "Invalid metadata: " + k)
        require(1 <= int(m["minApi"]) <= 100, "Invalid minApi")
        lib = m["libraryName"]
        require(re.fullmatch(r"[A-Za-z0-9_.+-]+\.so", lib) and lib in names,
                "Missing root Vulkan library")
        with z.open(lib) as source:
            elf = source.read(64)
        require(elf[:6] == b"\x7fELF\x02\x01" and int.from_bytes(elf[18:20], "little") == 183,
                "Driver is not ARM64 ELF")
        require(z.testzip() is None, "Bad ZIP CRC")
        return m

def fetch_notices(repo, tag, out):
    # Obtain licensing material at the exact selected release, not moving main.
    q = urllib.parse.quote(tag, safe="")
    commit = api(f"repos/{repo}/commits/{q}")["sha"]
    tree = api(f"repos/{repo}/git/trees/{commit}?recursive=1")
    require(not tree.get("truncated"), "Truncated license inventory")
    paths = []
    for e in tree["tree"]:
        if e["type"] != "blob":
            continue
        p = e["path"]
        name = PurePosixPath(p).name.lower()
        if (p == "LICENSE" or p.startswith("LICENSES/") or
            name in ("third_party_notices.md", "vendored.md", "notice.md", "notice.txt") or
            p == "docs/license.rst"):
            paths.append(p)
    require("LICENSE" in paths, "Missing release LICENSE")
    require(len(paths) <= 100, "Unexpected notice inventory")
    for p in paths:
        require(".." not in PurePosixPath(p).parts, "Unsafe license path")
        response = api(f"repos/{repo}/contents/{urllib.parse.quote(p, safe='/')}?ref={q}")
        data = base64.b64decode(response["content"])
        require(0 < len(data) <= 2 * 1024 * 1024, "Invalid license file")
        dest = out / p
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    return commit

def install_seed_hook(root):
    p = root / "src/android/app/src/main/java/org/yuzu/yuzu_emu/utils/GpuDriverHelper.kt"
    s = p.read_text()
    marker = "    fun getDrivers(): MutableList<Pair<String, GpuDriverMetadata>> {"
    require(s.count(marker) == 1, "Upstream changed GPU driver list; review port")
    hook = r'''    // Bundled archives are optional choices, not automatically selected drivers.
    @Synchronized
    private fun seedBundledGpuDrivers() {
        val context = YuzuApplication.appContext
        val gpu = runCatching { NativeLibrary.getGpuModel() }.getOrNull().orEmpty()
        val isMali = gpu.contains("Mali", ignoreCase = true) ||
            gpu.contains("Immortalis", ignoreCase = true) ||
            File("/dev/mali0").exists()
        val isAdreno = !isMali && gpu.contains("Adreno", ignoreCase = true)
        if (!isMali && !isAdreno) return
        val prefs = context.getSharedPreferences("bundled_mali_drivers", 0)
        try {
            val storage = File(driverStoragePath)
            if (!storage.exists() && !storage.mkdirs()) return
            for (name in context.assets.list("bundled_mali_drivers").orEmpty()) {
                if (!name.matches(Regex("[A-Za-z0-9_.-]+\\.zip"))) continue
                val isTurnip = name.startsWith("turnipz-")
                if ((isTurnip && !isAdreno) || (!isTurnip && !isMali)) continue
                if (prefs.getBoolean(name, false)) continue
                val dest = File(storage, name)
                if (dest.exists()) {
                    if (getMetadataFromZip(dest).name != null) {
                        prefs.edit().putBoolean(name, true).apply()
                    }
                    continue
                }
                val tmp = File.createTempFile(".bundled-mali-", ".tmp", storage)
                try {
                    context.assets.open("bundled_mali_drivers/$name").use { input ->
                        tmp.outputStream().use { output -> input.copyTo(output) }
                    }
                    val metadata = getMetadataFromZip(tmp)
                    if (metadata.name != null && metadata.minApi <= Build.VERSION.SDK_INT &&
                        !dest.exists() && tmp.renameTo(dest)) {
                        prefs.edit().putBoolean(name, true).apply()
                    }
                } finally {
                    tmp.delete()
                }
            }
        } catch (e: Exception) {
            android.util.Log.w("BundledGpuDrivers", "Unable to seed optional drivers", e)
        }
    }

'''
    s = s.replace(marker, hook + marker + "\n        seedBundledGpuDrivers()", 1)
    # Prefer the required package manifest, not an unrelated JSON included in an archive.
    anchor = "            ZipFile(driver).use { zf ->\n"
    require(s.count(anchor) == 1, "Upstream metadata reader changed")
    s = s.replace(anchor, anchor + '''                zf.getEntry(META_JSON_FILENAME)?.let { entry ->
                    if (!entry.isDirectory) {
                        zf.getInputStream(entry).use {
                            return GpuDriverMetadata(it, entry.size)
                        }
                    }
                }
''', 1)
    p.write_text(s)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    out = args.source / "src/android/app/src/main/assets/bundled_mali_drivers"
    out.mkdir(parents=True, exist_ok=True)
    require(not list(out.glob("*.zip")), "Bundled directory unexpectedly contains archives")
    manifest = []
    for key, (repo, pattern) in REPOS.items():
        pages = json.loads(subprocess.check_output(
            ["gh", "api", "--paginate", "--slurp", f"repos/{repo}/releases?per_page=100"]))
        releases = sorted((r for page in pages for r in page
                           if not r["draft"] and r.get("published_at")),
                          key=lambda r: (r["published_at"], r["id"]), reverse=True)
        require(bool(releases), "No published releases: " + repo)
        for channel, is_prerelease in (("stable", False), ("prerelease", True)):
            release = next((r for r in releases if r["prerelease"] == is_prerelease), None)
            if release is None:
                print(f"{key}: no published {channel}; skipping this channel")
                continue
            assets = [a for a in release["assets"] if re.fullmatch(pattern, a["name"], re.I)
                      and a.get("state") == "uploaded"]
            require(len(assets) == 1, "Latest release lacks a unique expected Android ZIP: " + repo)
            a = assets[0]
            digest = a.get("digest") or ""
            require(re.fullmatch(r"sha256:[0-9a-f]{64}", digest), "Missing GitHub SHA256: " + repo)
            require(0 < a["size"] <= MAX_ZIP, "Unexpected driver ZIP size")
            url = a["browser_download_url"]
            require(url.startswith("https://github.com/" + repo + "/releases/download/"), "Unexpected download URL")
            filename = key + "-" + channel + "-" + digest[7:19] + "-" + a["name"]
            require(re.fullmatch(r"[A-Za-z0-9_.-]+\.zip", filename), "Unsafe asset filename")
            dest = out / filename
            cache_dir = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "nextendo-mali-cache"
            cache_dir.mkdir(parents=True, exist_ok=True)
            cached = cache_dir / digest[7:]
            if not cached.exists() or hashlib.sha256(cached.read_bytes()).hexdigest() != digest[7:]:
                req = urllib.request.Request(url, headers={"User-Agent": "Eden-Nextendo-CI"})
                with urllib.request.urlopen(req, timeout=90) as response:
                    data = response.read(MAX_ZIP + 1)
                require(len(data) == a["size"] and hashlib.sha256(data).hexdigest() == digest[7:],
                        "Driver checksum or size mismatch: " + repo)
                cached.write_bytes(data)
            data = cached.read_bytes()
            require(len(data) == a["size"], "Cached asset size mismatch")
            dest.write_bytes(data)
            meta = validate(dest)
            notices = out / "licenses" / key / channel
            commit = fetch_notices(repo, release["tag_name"], notices)
            record = dict(repository=repo, tag=release["tag_name"], prerelease=release["prerelease"],
                          channel=channel, gpu_family="adreno" if key == "turnipz" else "mali",
                          source_commit=commit, published_at=release["published_at"],
                          asset=a["name"], bundled_file=filename, sha256=digest[7:],
                          source_url=release["html_url"], driver_version=meta["driverVersion"],
                          license_notice_dir="licenses/" + key + "/" + channel)
            manifest.append(record)
            print(f"{key}: {record['tag']} prerelease={record['prerelease']} {meta['name']}")
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    if not args.probe:
        install_seed_hook(args.source)

if __name__ == "__main__":
    main()
