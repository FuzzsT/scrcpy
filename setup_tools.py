"""Install official, version-pinned Windows runtimes to a local folder."""
from __future__ import annotations

import argparse
import hashlib
import pathlib
import platform
import shutil
import tempfile
import urllib.request
import zipfile

SCRCPY_RELEASE = "https://github.com/Genymobile/scrcpy/releases/download/v5.2/"
GNIREHTET_RELEASE = "https://github.com/Genymobile/gnirehtet/releases/download/v2.5.1/"
ASSETS = {
    "x64": ("scrcpy-win64-v5.2.zip", "f5f70ed1f7fa09577f1b6d79743623bfd52f325c5e4d3c37eec6771d8234e0fa"),
    "x86": ("scrcpy-win32-v5.2.zip", "4b2b02cf94ff2d8357bd68def2316c613c68ec0229612bbce76253c246129a56"),
    "arm64": ("scrcpy-winarm64-v5.2.zip", "c29af4472dc33d1258188de00f576f8237b654a14e32593b04552bfa3b6c97d4"),
}
GNIREHTET = ("gnirehtet-rust-win64-v2.5.1.zip", "7f5b1063e7895182aa60def1437e50363c3758144088dcd079037bb7c3c46a1c")


def install(url: str, expected: str, dest: pathlib.Path, executable: str):
    if dest.exists():
        raise FileExistsError(f"{dest} already exists; choose an empty tools folder")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        folder = pathlib.Path(tmp)
        archive = folder / "release.zip"
        digest = hashlib.sha256()
        with urllib.request.urlopen(url, timeout=60) as response, archive.open("wb") as stream:
            while chunk := response.read(1024 * 1024):
                digest.update(chunk)
                stream.write(chunk)
        if digest.hexdigest() != expected:
            raise RuntimeError(f"SHA256 mismatch: {url}")
        extract = folder / "extract"
        extract.mkdir()
        with zipfile.ZipFile(archive) as z:
            for entry in z.infolist():
                target = (extract / entry.filename).resolve()
                if not target.is_relative_to(extract.resolve()):
                    raise RuntimeError("Unsafe ZIP path")
                if (entry.external_attr >> 16) & 0o170000 == 0o120000:
                    raise RuntimeError("Unexpected symlink in ZIP")
            z.extractall(extract)
        candidates = list(extract.rglob(executable))
        if len(candidates) != 1:
            raise RuntimeError(f"Expected exactly one {executable}")
        shutil.move(str(candidates[0].parent), str(dest))
    print(f"Verified and installed {dest}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=pathlib.Path, default=pathlib.Path("tools"))
    parser.add_argument("--arch", choices=ASSETS, default={
        "amd64": "x64", "x86_64": "x64", "arm64": "arm64",
        "aarch64": "arm64", "x86": "x86", "i386": "x86",
    }.get(platform.machine().lower(), "x64"))
    parser.add_argument("--no-gnirehtet", action="store_true")
    args = parser.parse_args()
    name, checksum = ASSETS[args.arch]
    install(SCRCPY_RELEASE + name, checksum, args.dest / "scrcpy", "scrcpy.exe")
    if args.arch == "x64" and not args.no_gnirehtet:
        name, checksum = GNIREHTET
        install(GNIREHTET_RELEASE + name, checksum, args.dest / "gnirehtet", "gnirehtet.exe")


if __name__ == "__main__":
    main()
