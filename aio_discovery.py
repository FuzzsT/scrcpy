"""Bounded LAN discovery: local IPv4 adapters, TCP 5555 and ADB mDNS."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import ipaddress
import json
import socket
import subprocess as sp
from threading import Event

from aio_core import endpoint

_PRIVATE = tuple(ipaddress.IPv4Network(x) for x in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))
MAX_WORKERS = 32
TCP_PORT = 5555

# Restrict active scans to connected local adapters with RFC1918 IP addresses.
# Limit large subnets to the /24 containing the actual adapter address.
POWERSHELL_ADAPTERS = r"""
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$active = @(Get-NetIPInterface -AddressFamily IPv4 -ConnectionState Connected | Select-Object -ExpandProperty InterfaceIndex)
$rows = @(Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred | Where-Object { $active -contains $_.InterfaceIndex -and -not $_.SkipAsSource } | Select-Object InterfaceAlias,IPAddress,PrefixLength)
ConvertTo-Json -InputObject $rows -Compress
"""


@dataclass(frozen=True)
class Scope:
    alias: str
    address: ipaddress.IPv4Address
    network: ipaddress.IPv4Network
    actual_prefix: int

    @property
    def label(self) -> str:
        narrowed = f' (from /{self.actual_prefix})' if self.actual_prefix < 24 else ''
        return f'{self.alias} | {self.address} | {self.network}{narrowed}'


@dataclass(frozen=True)
class Finding:
    endpoint: str
    kind: str  # tcp, connect, pair, legacy
    name: str = ''

    @property
    def description(self) -> str:
        return {'tcp': 'TCP 5555 open (ADB unverified)', 'connect': 'ADB Wireless Debugging',
                'pair': 'ADB pairing service', 'legacy': 'ADB TCP service (mDNS)'}[self.kind]


def _private(ip):
    return isinstance(ip, ipaddress.IPv4Address) and any(ip in net for net in _PRIVATE)


def parse_scopes(raw: str) -> list[Scope]:
    rows = json.loads(raw)
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list):
        return []
    result = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            ip = ipaddress.IPv4Address(row['IPAddress'])
            prefix = int(row['PrefixLength'])
            if not _private(ip) or not 1 <= prefix <= 32:
                continue
            network = ipaddress.IPv4Network(f'{ip}/{max(24, prefix)}', strict=False)
        except (ValueError, KeyError, TypeError):
            continue
        if (ip, network) in seen:
            continue
        seen.add((ip, network))
        result.append(Scope(str(row.get('InterfaceAlias', 'Adapter')), ip, network, prefix))
    return result


def local_scopes() -> list[Scope]:
    proc = sp.run(['powershell.exe', '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', POWERSHELL_ADAPTERS],
                  capture_output=True, encoding='utf-8-sig', errors='replace', timeout=15,
                  creationflags=getattr(sp, 'CREATE_NO_WINDOW', 0), check=True)
    return parse_scopes(proc.stdout)


def parse_mdns(raw: str) -> list[Finding]:
    kinds = {'_adb._tcp': 'legacy', '_adb-tls-connect._tcp': 'connect', '_adb-tls-pairing._tcp': 'pair'}
    result = []
    for line in raw.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        name, service, address = parts[-3:]
        kind = kinds.get(service.lower().rstrip('.'))
        if not kind:
            continue
        try:
            # Canonicalize IP-only results. ADB may emit bare IPv6 before the port.
            host, port = address.rsplit(':', 1)
            ip = ipaddress.ip_address(host.strip('[]'))
            if isinstance(ip, ipaddress.IPv4Address):
                if not _private(ip):
                    continue
                target = endpoint(f'{ip}:{port}')
            else:
                # Scoped link-local addresses require an interface zone; the existing
                # ADB endpoint validator supports unscoped ULA only.
                if ip.scope_id or ip.is_link_local or not ip in ipaddress.IPv6Network('fc00::/7'):
                    continue
                target = endpoint(f'[{ip}]:{port}')
        except (ValueError, TypeError):
            continue
        result.append(Finding(target, kind, name))
    return merge_findings(result)


def merge_findings(*groups) -> list[Finding]:
    by_key = {}
    rank = {'tcp': 0, 'legacy': 1, 'connect': 2, 'pair': 3}
    for group in groups:
        for hit in group:
            # Keep a pairing service distinct from a connection service.
            key = (hit.endpoint, hit.kind == 'pair')
            if key not in by_key or rank[hit.kind] > rank[by_key[key].kind]:
                by_key[key] = hit
    return sorted(by_key.values(), key=lambda item: (item.endpoint, item.kind))


def _probe(ip: str, source: str, timeout: float) -> bool:
    try:
        with socket.create_connection((ip, TCP_PORT), timeout=timeout, source_address=(source, 0)):
            return True
    except OSError:
        return False


def scan_scope(scope: Scope, local_ips=(), *, timeout: float = 0.4, cancel: Event | None = None,
               probe=_probe) -> list[Finding]:
    """TCP connect only; no ADB messages or automatic authorization attempts."""
    net = scope.network
    if net.prefixlen < 24 or scope.address not in net or not _private(net.network_address) or not _private(net.broadcast_address):
        raise ValueError('Scan must be within one local private IPv4 /24 or smaller')
    if not 0.1 <= timeout <= 2:
        raise ValueError('Invalid timeout')
    excluded = set(map(str, local_ips)) | {str(scope.address)}
    targets = [str(ip) for ip in net.hosts() if str(ip) not in excluded]
    def check(ip):
        if cancel is not None and cancel.is_set():
            return None
        if probe(ip, str(scope.address), timeout):
            return Finding(f'{ip}:{TCP_PORT}', 'tcp')
        return None
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        return [hit for hit in pool.map(check, targets) if hit is not None]
