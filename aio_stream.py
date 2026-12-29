"""Local MPEG-TS streaming: FFmpeg Windows capture / VLC playlist -> HTTP receiver."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Lock, Thread
from queue import Queue, Empty, Full
import ctypes
import hashlib
import ipaddress
import os
import re
import secrets
import shutil
import socket
import subprocess as sp
import tempfile
import time
import urllib.request
import zipfile

PRIVATE = tuple(ipaddress.IPv4Network(x) for x in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))
PROFILES = {'720p / 30 fps': (1280,720,30,3500), '1080p / 30 fps': (1920,1080,30,6000), '1080p / 60 fps': (1920,1080,60,9000)}
FFMPEG_URL = 'https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/autobuild-2026-12-29-12-42/ffmpeg-n8.1.4-54-gc9f829d653-win64-gpl-shared-8.1.zip'
FFMPEG_SHA256 = 'aee8a88cfcf4047157c3aab79e1a89568ac73de4c884f90491721ce419278fa2'
FFMPEG_SIZE = 92843540
NO_WINDOW = getattr(sp, 'CREATE_NO_WINDOW', 0)


def private_ipv4(value: str) -> str:
    ip = ipaddress.IPv4Address(value)
    if not any(ip in net for net in PRIVATE):
        raise ValueError('Select a private LAN IPv4 address')
    return str(ip)


def executable(name: str, root: Path, data: Path) -> Path | None:
    candidates = [root / 'tools' / name / (name + '.exe'), root / (name + '.exe')]
    if name == 'ffmpeg':
        candidates.extend(sorted((data / 'tools' / 'ffmpeg').rglob('ffmpeg.exe')))
    if name == 'vlc':
        for env in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA'):
            if os.getenv(env):
                candidates.append(Path(os.environ[env]) / 'VideoLAN' / 'VLC' / 'vlc.exe')
    found = shutil.which(name + '.exe')
    if found:
        candidates.append(Path(found))
    return next((p for p in candidates if p.is_file()), None)


def install_ffmpeg(data: Path) -> Path:
    """Download a pinned upstream archive on explicit request, without modifying system PATH."""
    dest = data / 'tools' / 'ffmpeg'
    if dest.exists():
        existing = list(dest.rglob('ffmpeg.exe'))
        if len(existing) == 1:
            return existing[0]
        raise FileExistsError('Remove or rename the incomplete local FFmpeg folder first')
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        folder = Path(tmp)
        archive = folder / 'ffmpeg.zip'
        size = 0
        digest = hashlib.sha256()
        with urllib.request.urlopen(FFMPEG_URL, timeout=60) as response, archive.open('wb') as f:
            while chunk := response.read(1024 * 1024):
                size += len(chunk)
                if size > FFMPEG_SIZE:
                    raise RuntimeError('Unexpected FFmpeg archive size')
                digest.update(chunk)
                f.write(chunk)
        if size != FFMPEG_SIZE or digest.hexdigest() != FFMPEG_SHA256:
            raise RuntimeError('FFmpeg SHA-256 verification failed')
        target = folder / 'extract'
        target.mkdir()
        with zipfile.ZipFile(archive) as z:
            total = 0
            for info in z.infolist():
                path = (target / info.filename).resolve()
                if not path.is_relative_to(target.resolve()) or ':' in info.filename or info.external_attr >> 16 & 0o170000 == 0o120000:
                    raise RuntimeError('Unsafe archive entry')
                total += info.file_size
                if total > 1200 * 1024 * 1024:
                    raise RuntimeError('Archive expansion limit exceeded')
            z.extractall(target)
        candidates = list(target.rglob('ffmpeg.exe'))
        if len(candidates) != 1:
            raise RuntimeError('FFmpeg executable missing from archive')
        relative = candidates[0].relative_to(target)
        shutil.move(str(target), str(dest))
    return dest / relative


@dataclass(frozen=True)
class Window:
    hwnd: int
    title: str


def windows() -> list[Window]:
    if os.name != 'nt':
        raise OSError('Windows window enumeration requires Windows')
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    prototype = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    results = []
    @prototype
    def callback(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            if buf.value.strip():
                results.append(Window(int(hwnd), buf.value))
        return True
    user32.EnumWindows.argtypes = [prototype, wintypes.LPARAM]
    user32.EnumWindows(callback, 0)
    return sorted(results, key=lambda x: x.title.casefold())


def parse_audio_devices(text: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r'"([^"\r\n]+)"\s*\(audio\)', text)))


def audio_devices(ffmpeg: Path) -> list[str]:
    result = sp.run([str(ffmpeg), '-hide_banner', '-list_devices', 'true', '-f', 'dshow', '-i', 'dummy'],
                    cwd=ffmpeg.parent, capture_output=True, encoding='utf-8', errors='replace', timeout=20, creationflags=NO_WINDOW)
    # FFmpeg intentionally exits nonzero after device listing.
    return parse_audio_devices(result.stderr + '\n' + result.stdout)


def ffmpeg_args(profile: str, udp_port: int, *, hwnd: int | None = None, audio: str = '') -> list[str]:
    w,h,fps,rate = PROFILES[profile]
    if hwnd is not None and (not isinstance(hwnd, int) or not 0 < hwnd < 2**64):
        raise ValueError('Invalid capture window')
    if not 1 <= udp_port <= 65535:
        raise ValueError('Invalid relay port')
    args = ['-hide_banner','-nostdin','-loglevel','warning','-thread_queue_size','256',
            '-f','gdigrab','-framerate',str(fps),'-draw_mouse','1','-i','desktop' if hwnd is None else f'hwnd={hwnd}']
    if audio:
        if any(c in audio for c in '\r\n\x00'):
            raise ValueError('Invalid audio input')
        args += ['-thread_queue_size','256','-f','dshow','-i','audio='+audio]
    args += ['-map','0:v:0','-vf',f'scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2',
             '-c:v','libx264','-preset','ultrafast','-tune','zerolatency','-pix_fmt','yuv420p',
             '-g',str(fps),'-bf','0','-b:v',f'{rate}k','-maxrate',f'{rate}k','-bufsize',f'{rate//2}k']
    args += ['-map','1:a:0','-c:a','aac','-b:a','128k','-ar','48000','-ac','2'] if audio else ['-an']
    args += ['-f','mpegts','-mpegts_flags','+resend_headers','-muxdelay','0','-muxpreload','0','-flush_packets','1',
             f'udp://127.0.0.1:{udp_port}?pkt_size=1316']
    return args


def vlc_args(profile: str, udp_port: int, playlist: Path) -> list[str]:
    _w,_h,_fps,rate = PROFILES[profile]
    if not 1 <= udp_port <= 65535:
        raise ValueError('Invalid relay port')
    playlist = playlist.resolve()
    if not playlist.is_file():
        raise ValueError('Select an existing video or playlist file')
    # VLC stays open as player/playlist controller, preserving the output across tracks.
    sout = f'#transcode{{vcodec=h264,vb={rate},acodec=mp4a,ab=128,channels=2,samplerate=48000}}:std{{access=udp,mux=ts,dst=127.0.0.1:{udp_port}}}'
    return ['--no-one-instance','--sout-keep','--sout='+sout, str(playlist)]


class Relay:
    """Bounded local UDP -> HTTP MPEG-TS relay. No public bind; client URL uses a random token."""
    def __init__(self, address: str, port: int = 0, *, _test_loopback=False):
        self.address = address if _test_loopback and address == '127.0.0.1' else private_ipv4(address)
        self.token = secrets.token_urlsafe(18)
        self.path = '/live/' + self.token + '.ts'
        self.lock = Lock()
        self.stop_event = Event()
        self.clients = set()
        self.bytes_received = 0
        self.last_packet = 0.0
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.bind(('127.0.0.1',0))
        self.udp.settimeout(0.25)
        self.udp.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,1024*1024)
        self.udp_port = self.udp.getsockname()[1]
        relay = self
        class Handler(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.0'
            def log_message(self, *_):
                pass
            def do_HEAD(self):
                if self.path != relay.path:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header('Content-Type','video/mp2t')
                self.end_headers()
            def do_GET(self):
                if self.path != relay.path:
                    self.send_error(404)
                    return
                q = Queue(maxsize=256)
                with relay.lock:
                    if len(relay.clients) >= 4:
                        self.send_error(503)
                        return
                    relay.clients.add(q)
                try:
                    self.connection.settimeout(2)
                    self.send_response(200)
                    self.send_header('Content-Type','video/mp2t')
                    self.send_header('Cache-Control','no-store')
                    self.send_header('Connection','close')
                    self.end_headers()
                    while not relay.stop_event.is_set():
                        try:
                            block = q.get(timeout=0.5)
                        except Empty:
                            continue
                        if block is None:
                            break
                        self.wfile.write(block)
                except OSError:
                    pass
                finally:
                    with relay.lock:
                        relay.clients.discard(q)
        try:
            self.http = ThreadingHTTPServer((self.address,port), Handler)
        except Exception:
            self.udp.close()
            raise
        self.http.daemon_threads = True
        self.url = f'http://{self.address}:{self.http.server_port}{self.path}'
        self.worker = Thread(target=self._read, daemon=True)
        self.web = Thread(target=self.http.serve_forever, kwargs={'poll_interval':0.1}, daemon=True)
        self.worker.start()
        self.web.start()

    def _read(self):
        while not self.stop_event.is_set():
            try:
                data,_ = self.udp.recvfrom(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            if not data:
                continue
            with self.lock:
                self.bytes_received += len(data)
                self.last_packet = time.monotonic()
                for q in list(self.clients):
                    try:
                        q.put_nowait(data)
                    except Full:
                        # Disconnect a slow client instead of letting latency grow without bound.
                        self.clients.discard(q)
                        try:
                            while True:
                                q.get_nowait()
                        except Empty:
                            pass
                        try:
                            q.put_nowait(None)
                        except Full:
                            pass

    def stats(self):
        with self.lock:
            return self.bytes_received, len(self.clients), self.last_packet

    def close(self):
        if self.stop_event.is_set():
            return
        self.stop_event.set()
        self.udp.close()
        self.http.shutdown()
        self.http.server_close()
        self.worker.join(timeout=1)
        self.web.join(timeout=1)


class StreamSession:
    def __init__(self, exe: Path, address: str, profile: str, logfile: Path, *, mode: str,
                 window: int | None = None, audio: str = '', playlist: Path | None = None):
        self.relay = Relay(address)
        self.logfile = logfile
        self.mode = mode
        try:
            if mode == 'VLC playlist':
                if playlist is None:
                    raise ValueError('Choose a video or playlist first')
                args = vlc_args(profile,self.relay.udp_port,playlist)
            elif mode in ('Desktop','Window / Chrome / VLC'):
                if mode == 'Window / Chrome / VLC' and window is None:
                    raise ValueError('Choose an application window first')
                args = ffmpeg_args(profile,self.relay.udp_port,hwnd=window,audio=audio)
            else:
                raise ValueError('Unknown streaming source')
            logfile.parent.mkdir(parents=True,exist_ok=True)
            with logfile.open('wb') as stream:
                self.process = sp.Popen([str(exe),*args],cwd=exe.parent,stdin=sp.DEVNULL,stdout=stream,stderr=sp.STDOUT,
                                        creationflags=NO_WINDOW if mode != 'VLC playlist' else 0)
        except Exception:
            self.relay.close()
            raise

    def stop(self):
        try:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=3)
                except sp.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=3)
        finally:
            self.relay.close()
