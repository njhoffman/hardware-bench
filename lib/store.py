"""Run records: one JSON file per host and run, and the notes file their summary goes into.

Results: HB_RESULTS, default $XDG_DATA_HOME/hardware-bench/results, laid out
as <host>/<YYYY-MM-DD-HHMM>.json. Notes: HB_NOTES, default
$XDG_DATA_HOME/hardware-bench/hardware.md. Point both into a repo to keep the
runs under version control.
"""
import json
import os
from pathlib import Path
import socket



def _data():
    base = os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share')
    return Path(base) / 'hardware-bench'


def results_root():
    return Path(os.environ.get('HB_RESULTS') or _data() / 'results')


def notes_file():
    return Path(os.environ.get('HB_NOTES') or _data() / 'hardware.md')


def hostname():
    return os.environ.get('HB_HOST') or socket.gethostname().split('.')[0]


def save(record, root=None):
    root = Path(root or results_root())
    d = root / record['host']
    d.mkdir(parents=True, exist_ok=True)
    path = d / (record['started'][:16].replace('T', '-').replace(':', '') + '.json')
    path.write_text(json.dumps(record, indent=1) + '\n')
    return path


def runs(host, root=None):
    d = Path(root or results_root()) / host
    return sorted(d.glob('*.json')) if d.is_dir() else []


def load(path):
    return json.loads(Path(path).read_text())


def latest(host, root=None, complete=False):
    """The newest run; with complete, the newest quick or full run (else the newest)."""
    recs = [load(p) for p in reversed(runs(host, root))]
    if complete:
        recs = [r for r in recs if r.get('set') != 'only'] or recs
    return recs[0] if recs else None


def add(target, rec):
    """Put rec's results (a run of some tests) into target, an earlier run; the keys added.

    A test that gave no result this time keeps its earlier one, or gets the new reason it was skipped.
    """
    new = {t['key']: t for t in rec['tests']}
    old = {t['key'] for t in target['tests']}
    target['tests'] = [new.get(t['key'], t) for t in target['tests']] + [t for k, t in new.items() if k not in old]
    keys = list(new)
    if rec.get('passmark'):
        target['passmark'] = rec['passmark']
        keys.append('passmark')
    why = {s['key']: s for s in rec['skipped']}
    target['skipped'] = [why.get(s['key'], s) for s in target.get('skipped', []) if s['key'] not in keys]
    earlier = [a for a in target.get('added', []) if a['key'] not in keys]
    target['added'] = earlier + [{'key': k, 'at': rec['started'], 'conditions': rec['conditions'],
                                  'warnings': rec['warnings']} for k in keys]
    return keys


def hosts(root=None):
    root = Path(root or results_root())
    return sorted(p.name for p in root.iterdir() if p.is_dir() and any(p.glob('*.json'))) if root.is_dir() else []
