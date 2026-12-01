#!/usr/bin/env python3
"""Prepare a new, isolated runtime from the selected exact lock. Never upgrade in place."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from runtime_info import check_platform


def hashes(path):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(path.glob('*.whl'))}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--offline-from', type=Path, help='Existing release directory with wheelhouse and SHA-256 manifest')
    args = p.parse_args()
    check_platform()
    venv, wheelhouse, manifest = (ROOT / name for name in ('.venv', 'wheelhouse', 'wheelhouse.sha256.json'))
    targets = (venv, wheelhouse, manifest)
    if any(t.exists() or t.is_symlink() for t in targets):
        raise SystemExit('Runtime already exists. Use a fresh checkout; nothing changed.')
    lock = ROOT/'requirements.lock.txt'
    if args.offline_from:
        source = args.offline_from.resolve()
        if lock.read_bytes() != (source/'requirements.lock.txt').read_bytes():
            raise SystemExit('Offline source lock differs')
        expected = json.loads((source/'wheelhouse.sha256.json').read_text())
        if not expected or hashes(source/'wheelhouse') != expected:
            raise SystemExit('Offline source wheel hashes differ')
    def run(*cmd):
        subprocess.run([str(x) for x in cmd], cwd=ROOT, check=True)
    try:
        run(sys.executable, '-m', 'venv', venv)
        py = venv/'bin/python'
        if args.offline_from:
            wheelhouse.mkdir()
            for name in expected:
                shutil.copy2(source/'wheelhouse'/name, wheelhouse/name)
            if hashes(wheelhouse) != expected:
                raise RuntimeError('Copied wheel hashes differ')
        else:
            wheelhouse.mkdir()
            run(py, '-m', 'pip', 'wheel', '--no-deps', '--wheel-dir', wheelhouse, '-r', lock)
        manifest.write_text(json.dumps(hashes(wheelhouse), indent=2)+'\n')
        run(py, '-m', 'pip', 'install', '--no-index', '--no-deps', '--find-links', wheelhouse, '-r', lock)
        run(py, '-m', 'pip', 'check')
        run(py, ROOT/'runtime_info.py')
        run(py, '-m', 'unittest', 'discover', '-s', 'tests', '-v')
    except BaseException:
        for t in targets:
            if t.is_dir(): shutil.rmtree(t)
            elif t.exists(): t.unlink()
        raise
    print('PREPARED: run the hardware probe before starting the server. No service or network settings changed.')


if __name__ == '__main__':
    main()
