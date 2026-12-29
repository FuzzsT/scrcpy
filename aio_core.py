"""Shared, testable command construction for the Windows AIO."""
from __future__ import annotations

import ipaddress
import re
from pathlib import Path
from dataclasses import dataclass

COMPAT_PROFILE = "Compatibility (H.264 / CPU decode)"
SOFTWARE_PROFILE = "Compatibility (CPU renderer)"
PROFILES = {
    "Balanced": ["--max-size=1080", "--max-fps=60", "--video-bit-rate=8M"],
    "Low latency": ["--max-size=1280", "--max-fps=60", "--video-bit-rate=8M",
                    "--video-buffer=0", "--audio-buffer=50"],
    "High quality": ["--max-size=1920", "--max-fps=60", "--video-bit-rate=16M"],
    "Device farm": ["--max-size=480", "--max-fps=15", "--video-bit-rate=500K", "--no-audio"],
    "4K (device dependent)": ["--max-size=3840", "--max-fps=60", "--video-bit-rate=40M"],
    COMPAT_PROFILE: ["--max-size=1280", "--max-fps=30", "--video-bit-rate=4M", "--video-buffer=0"],
    SOFTWARE_PROFILE: ["--max-size=1280", "--max-fps=30", "--video-bit-rate=4M", "--video-buffer=0"],
}
DECODERS = ("auto", "disabled", "d3d11va")
RENDERERS = ("auto", "direct3d11", "opengl", "software")
MAX_SESSIONS = 8
VALID_SERIAL = re.compile(r"^[A-Za-z0-9._:\[\]%-]+$")
VALID_PACKAGE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+$")


@dataclass(frozen=True)
class Device:
    serial: str
    state: str
    model: str
    transport: str


def parse_devices(output: str) -> list[Device]:
    result = []
    for line in output.splitlines():
        parts = line.strip().split()
        if len(parts) < 2 or line.startswith(("List of devices", "*")):
            continue
        serial, state = parts[:2]
        if not VALID_SERIAL.fullmatch(serial):
            continue
        if state not in {"device", "offline", "unauthorized", "recovery", "sideload", "bootloader", "no", "authorizing"}:
            continue
        model = next((p[6:].replace("_", " ") for p in parts[2:] if p.startswith("model:")), "")
        transport = "USB" if any(p.startswith("usb:") for p in parts[2:]) else "TCP / other"
        result.append(Device(serial, "no permissions" if state == "no" else state, model, transport))
    return result


def endpoint(value: str) -> str:
    value = value.strip()
    if value.startswith("["):
        m = re.fullmatch(r"\[([0-9A-Fa-f:.]+)\]:(\d{1,5})", value)
        if not m:
            raise ValueError("Use [IPv6]:port")
        ipaddress.IPv6Address(m[1])
        port = int(m[2])
    else:
        m = re.fullmatch(r"([A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?):(\d{1,5})", value)
        if not m:
            raise ValueError("Use host:port (e.g. 192.168.1.20:5555)")
        port = int(m[2])
    if not 1 <= port <= 65535:
        raise ValueError("Port must be 1..65535")
    return value


def serial(value: str) -> str:
    if not VALID_SERIAL.fullmatch(value) or value.startswith("-"):
        raise ValueError("Invalid device serial")
    return value


def package(value: str) -> str:
    if not VALID_PACKAGE.fullmatch(value):
        raise ValueError("Invalid Android package name")
    return value


def video_options(hwdec: str = "auto", renderer: str = "auto",
                  display_id: str = "", video_encoder: str = "") -> list[str]:
    if hwdec not in DECODERS:
        raise ValueError("Unsupported hardware decoder")
    if renderer not in RENDERERS:
        raise ValueError("Unsupported renderer")
    args = ["--hwdec=" + hwdec]
    if renderer != "auto":
        args.append("--render-driver=" + renderer)
    if display_id:
        if not re.fullmatch(r"[0-9]{1,10}", display_id) or int(display_id) > 2147483647:
            raise ValueError("Display ID must be a non-negative integer")
        args.append("--display-id=" + str(int(display_id)))
    if video_encoder:
        if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,180}", video_encoder):
            raise ValueError("Invalid encoder name")
        args.append("--video-encoder=" + video_encoder)
    return args


def mirror_args(device: str, profile: str, *, audio: bool = True,
                uhid: bool = False, codec: str = "h264",
                record: Path | None = None, hwdec: str = "auto",
                renderer: str = "auto", display_id: str = "",
                video_encoder: str = "") -> list[str]:
    if codec not in {"h264", "h265", "av1"}:
        raise ValueError("Unsupported codec")
    if profile in (COMPAT_PROFILE, SOFTWARE_PROFILE):
        # Do not keep a forced device encoder or GPU backend in recovery mode.
        codec = "h264"
        hwdec = "disabled"
        renderer = "software" if profile == SOFTWARE_PROFILE else "auto"
        video_encoder = ""
    args = ["-s", serial(device), *PROFILES[profile], "--video-codec=" + codec,
            *video_options(hwdec, renderer, display_id, video_encoder),
            "--window-title=Scrcpy AIO - " + device]
    if not audio and "--no-audio" not in args:
        args.append("--no-audio")
    if uhid:
        args.extend(["--keyboard=uhid", "--mouse=uhid"])
    if record:
        args.append("--record=" + str(record.resolve()))
    return args


def safe_filename(value: str) -> str:
    # Prefix makes Windows reserved names (CON etc.) harmless.
    return "device-" + re.sub(r"[^a-zA-Z0-9_-]", "_", value)[:80]

