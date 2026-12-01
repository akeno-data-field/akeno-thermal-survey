"""Validate the release-local runtime without installing anything at startup."""
import hashlib
import importlib.metadata as md
import json
import platform
from pathlib import Path
import re
import sys

VERSION = '0.2.0'
ROOT = Path(__file__).resolve().parent


def expected_packages():
    return dict(line.strip().split('==', 1) for line in (ROOT/'requirements.lock.txt').read_text().splitlines() if line.strip() and not line.startswith('#'))


def runtime_profile():
    profile = json.loads((ROOT/'runtime.profile.json').read_text())
    if not isinstance(profile.get('id'), str) or not isinstance(profile.get('machine'), str) or not re.fullmatch(r'3\.\d+', profile.get('python', '')):
        raise RuntimeError('Invalid runtime.profile.json')
    return profile


def check_platform():
    profile = runtime_profile()
    actual = f'{sys.version_info.major}.{sys.version_info.minor}'
    if actual != profile['python'] or platform.machine() != profile['machine']:
        raise RuntimeError('Runtime profile does not match this Python/architecture; supply a platform-specific profile and validated lock')
    return profile


def os_release():
    try:
        return platform.freedesktop_os_release().get('PRETTY_NAME', 'unknown')
    except OSError:
        return platform.platform()


def verify():
    profile = check_platform()
    prefix = Path(sys.prefix).resolve()
    if prefix != (ROOT/'.venv').resolve() or sys.prefix == sys.base_prefix:
        raise RuntimeError('Use the release-local .venv/bin/python')
    config = (prefix/'pyvenv.cfg').read_text().lower()
    if not re.search(r'^include-system-site-packages\s*=\s*false\s*$', config, re.M):
        raise RuntimeError('OS Python packages must not be visible')
    if any(any(part in ('dist-packages','site-packages') for part in Path(p).parts) and not Path(p).resolve().is_relative_to(prefix) for p in sys.path if p):
        raise RuntimeError('External site/dist-packages visible on sys.path')
    versions = expected_packages()
    for name, version in versions.items():
        dist = md.distribution(name)
        if dist.version != version or not Path(dist.locate_file('')).resolve().is_relative_to(prefix):
            raise RuntimeError(f'Runtime mismatch: {name}; expected local {version}, got {dist.version}')
    def canon(name): return re.sub(r'[-_.]+', '-', name).lower()
    allowed = {canon(n) for n in versions} | {'pip', 'setuptools', 'wheel'}
    extra = sorted(d.metadata['Name'] for d in md.distributions() if canon(d.metadata['Name']) not in allowed)
    if extra:
        raise RuntimeError('Unexpected runtime packages: '+', '.join(extra))
    result = {'application_version': VERSION, 'python': platform.python_version(),
              'machine': platform.machine(), 'kernel': platform.release(),
              'packages': versions, 'system_site_packages': False,
              'os_release': os_release(), 'profile_id': profile['id'],
              'wheel_manifest_sha256': hashlib.sha256((ROOT/'wheelhouse.sha256.json').read_bytes()).hexdigest()}
    result['runtime_id'] = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    return result

if __name__ == '__main__':
    print(json.dumps(verify(), indent=2))
