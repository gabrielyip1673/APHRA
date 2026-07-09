"""Generate aphra-state.json — the on-disk contract feed for external readers.

jobs.json is APHRA's source of truth (the local API persists every status change to it,
including onHold which never reached the old jobs.json). This derives a stable,
fully-populated mirror at aphra-state.json so a separate file-only assistant can read
the live job statuses without touching the browser.

Guarantees per entry: a stable id (generated in APHRA's j-<base36 time>-<6 base36>
format if missing), all contract fields present, every original/unknown field preserved,
and an updatedAt (ISO8601) — carried over from jobs.json when set, else stamped now.

Run standalone:  python3 export_state.py
Or import:       from export_state import export
"""
import os
import json
import time
import random
import string
import tempfile
import datetime

DIRECTORY = os.path.dirname(os.path.abspath(__file__))
JOBS_PATH = os.path.join(DIRECTORY, 'jobs.json')
OUT_PATH = os.path.join(DIRECTORY, 'aphra-state.json')

# Contract schema, in order. (field, default)
CONTRACT = [
    ('id', None),
    ('title', ''), ('company', ''), ('cycle', ''), ('source', ''),
    ('location', ''), ('locationType', ''), ('pay', ''), ('payType', ''),
    ('field', ''), ('link', ''),
    ('applied', False), ('followedUp', False), ('interview', False),
    ('rejected', False), ('expired', False), ('onHold', False),
    ('interviewDate', ''), ('interviewTime', ''),
    ('statusNotes', {}),
    ('updatedAt', ''),
]
BOOL_FIELDS = ('applied', 'followedUp', 'interview', 'rejected', 'expired', 'onHold')


def gen_id():
    chars = string.digits + 'abcdefghijklmnopqrstuvwxyz'
    t = int(time.time() * 1000)
    ts = ''
    while t > 0:
        ts = chars[t % 36] + ts
        t //= 36
    rand = ''.join(random.choices(chars, k=6))
    return f'j-{ts}-{rand}'


def _read_jobs(path):
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    if isinstance(data, dict):
        data = data.get('jobs', [])
    return data if isinstance(data, list) else []


def export(jobs_path=JOBS_PATH, out_path=OUT_PATH):
    jobs = _read_jobs(jobs_path)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    out = []
    for j in jobs:
        entry = {}
        # contract fields first, in order
        for field, default in CONTRACT:
            if field == 'id':
                entry['id'] = j.get('id') or gen_id()
            elif field in BOOL_FIELDS:
                entry[field] = bool(j.get(field, default))
            elif field == 'updatedAt':
                entry['updatedAt'] = j.get('updatedAt') or now
            else:
                v = j.get(field, default)
                entry[field] = default if v is None else v
        # preserve every other (unknown) field — never drop data
        for k, v in j.items():
            if k not in entry:
                entry[k] = v
        out.append(entry)

    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(out_path), prefix='.aphra_state_', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        os.replace(tmp, out_path)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return {'path': out_path, 'count': len(out), 'written': now}


if __name__ == '__main__':
    info = export()
    print(f"Wrote {info['count']} jobs to {info['path']} (at {info['written']})")
