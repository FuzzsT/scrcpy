"""Per-user package management for authorized Android devices."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import hashlib
import json
import re
import tempfile
import zipfile

PKG = re.compile(r'[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)*')
COMPONENT = re.compile(r'([A-Za-z0-9_.]+/[A-Za-z0-9_.$]+)')


@dataclass(frozen=True)
class InstalledApp:
    package: str
    third_party: bool


def package_name(value: str) -> str:
    if not PKG.fullmatch(value):
        raise ValueError('Invalid package name')
    return value


def android_user(raw: str) -> str:
    user = raw.strip()
    if not re.fullmatch(r'[0-9]{1,10}', user) or int(user) > 2147483647:
        raise ValueError('Cannot identify the current Android user')
    return str(int(user))


def parse_packages(raw: str) -> set[str]:
    return {p for line in raw.splitlines() if line.startswith('package:')
            and PKG.fullmatch(p := line[len('package:'):].strip())}


def installed_apps(all_raw: str, user_raw: str) -> list[InstalledApp]:
    third_party = parse_packages(user_raw)
    return [InstalledApp(p, p in third_party) for p in sorted(parse_packages(all_raw))]


def component_name(value: str, pkg: str) -> str:
    package_name(pkg)
    if not COMPONENT.fullmatch(value) or value.split('/', 1)[0] != pkg:
        raise ValueError('Invalid activity for selected package')
    return value


def parse_activities(raw: str, pkg: str, *, resolver_only: bool = False) -> list[str]:
    package_name(pkg)
    active = not resolver_only
    items = []
    for line in raw.splitlines():
        if resolver_only:
            if line.strip() == 'Activity Resolver Table:':
                active = True
                continue
            if active and line and not line[0].isspace():
                active = False
        if not active:
            continue
        for candidate in COMPONENT.findall(line):
            if candidate.startswith(pkg + '/') and candidate not in items:
                items.append(candidate)
    return items


def activity_query(user: str, pkg: str, category: str) -> list[str]:
    return ['shell', 'cmd', 'package', 'query-activities', '--brief', '--components', '--user',
            android_user(user), '-a', 'android.intent.action.MAIN', '-c', category, '-p', package_name(pkg)]


def activity_start(user: str, pkg: str, activity: str) -> list[str]:
    return ['shell', 'am', 'start', '--user', android_user(user), '-n', component_name(activity, pkg)]


def apk_paths(raw: str) -> list[str]:
    paths = []
    for line in raw.splitlines():
        if not line.startswith('package:'):
            continue
        value = line[len('package:'):].strip()
        p = PurePosixPath(value)
        if p.is_absolute() and '..' not in p.parts and p.suffix.lower() == '.apk' and not any(ord(c) < 32 for c in value):
            if value not in paths:
                paths.append(value)
    if not paths:
        raise RuntimeError('No readable APK paths returned by Package Manager')
    return paths


def backup_apks(pkg: str, device: str, user: str, paths: list[str], output: Path, pull) -> Path:
    """Export every APK, including splits; publish only a complete ZIP with hashes."""
    package_name(pkg)
    android_user(user)
    # Revalidate paths passed by the caller, including repeated or malformed entries.
    paths = apk_paths('\n'.join('package:' + p for p in paths))
    output = Path(output)
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp)
        entries = []
        names = set()
        for number, remote in enumerate(paths):
            basename = PurePosixPath(remote).name
            basename = re.sub(r'[^a-zA-Z0-9_.-]', '_', basename)[:140]
            # Avoid reserved Windows names and duplicate split names.
            if not basename.lower().endswith('.apk'):
                basename += '.apk'
            name = basename if basename.lower() == 'base.apk' else f'{number:03d}-{basename}'
            if name.casefold() in names:
                name = f'{number:03d}-{name}'
            names.add(name.casefold())
            local = root / name
            pull(remote, local)
            if not local.is_file() or local.stat().st_size == 0:
                raise RuntimeError(f'APK pull failed: {remote}')
            with local.open('rb') as stream:
                digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            entries.append({'file': name, 'remote': remote, 'size': local.stat().st_size, 'sha256': digest})
        manifest = {'package': pkg, 'device': device, 'android_user': user, 'apk_count': len(entries),
                    'contains_app_data': False, 'files': entries}
        archive = root / 'backup.zip'
        with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_STORED) as z:
            for entry in entries:
                z.write(root / entry['file'], entry['file'])
            z.writestr('manifest.json', json.dumps(manifest, indent=2))
        # Same-volume rename; the final file never appears partially written.
        archive.replace(output)
    return output
