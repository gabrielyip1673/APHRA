#!/usr/bin/env python3
"""Query APHRA's live application data by status.

jobs.json (in this folder) is the on-disk source of truth — it now carries the real
statuses that used to live only in the browser, including On Hold and Progress. This
reads it (no server required) and filters, so you never have to hand-write the filter.

Examples:
    python3 aphra_read.py --status onhold          # everything on hold
    python3 aphra_read.py --status progress         # in-progress (followed up)
    python3 aphra_read.py --status applied --cycle 2
    python3 aphra_read.py --company clicktime
    python3 aphra_read.py --search "sales development"
    python3 aphra_read.py --counts                  # summary of every status
    python3 aphra_read.py --status onhold --json     # machine-readable output
    python3 aphra_read.py --status interview --api    # read the live server instead

Statuses: applied, reachedout, progress, interview, rejected, onhold, expired, unchecked
"""
import os
import sys
import json
import argparse
import urllib.request

DIRECTORY = os.path.dirname(os.path.abspath(__file__))
JOBS_PATH = os.path.join(DIRECTORY, 'jobs.json')
API_URL = 'http://localhost:3001/api/jobs'

# CLI name -> job field
STATUS_FIELDS = {
    'applied': 'applied',
    'reachedout': 'reachedOut',
    'progress': 'followedUp',
    'interview': 'interview',
    'rejected': 'rejected',
    'onhold': 'onHold',
    'expired': 'expired',
}
ALL_FLAGS = ('applied', 'reachedOut', 'followedUp', 'interview', 'rejected', 'onHold', 'expired')


def load_jobs(use_api=False):
    if use_api:
        with urllib.request.urlopen(API_URL, timeout=5) as r:
            return json.loads(r.read().decode('utf-8')).get('jobs', [])
    with open(JOBS_PATH, 'r', encoding='utf-8') as f:
        data = json.load(f)
    if isinstance(data, dict):
        data = data.get('jobs', [])
    return data if isinstance(data, list) else []


def matches(job, args):
    if args.status:
        if args.status == 'unchecked':
            if any(job.get(f) for f in ALL_FLAGS):
                return False
        elif not job.get(STATUS_FIELDS[args.status]):
            return False
    if args.cycle and str(job.get('cycle', '')) != str(args.cycle):
        return False
    if args.source and args.source.lower() not in str(job.get('source', '')).lower():
        return False
    if args.company and args.company.lower() not in str(job.get('company', '')).lower():
        return False
    if args.search:
        hay = ' '.join(str(job.get(k, '')) for k in ('title', 'company', 'field', 'location')).lower()
        if args.search.lower() not in hay:
            return False
    return True


def status_tags(job):
    order = [('onHold', 'ON-HOLD'), ('rejected', 'REJECTED'), ('interview', 'INTERVIEW'),
             ('followedUp', 'PROGRESS'), ('reachedOut', 'REACHED-OUT'),
             ('applied', 'APPLIED'), ('expired', 'EXPIRED')]
    tags = [label for field, label in order if job.get(field)]
    return ','.join(tags) if tags else 'UNCHECKED'


def print_counts(jobs):
    print(f"Total jobs: {len(jobs)}")
    for cli, field in STATUS_FIELDS.items():
        print(f"  {cli:11} {sum(1 for j in jobs if j.get(field))}")
    unchecked = sum(1 for j in jobs if not any(j.get(f) for f in ALL_FLAGS))
    print(f"  {'unchecked':11} {unchecked}")


def print_table(jobs):
    if not jobs:
        print("(no matching jobs)")
        return
    for j in jobs:
        title = (j.get('title') or '')[:42]
        company = (j.get('company') or '')[:24]
        print(f"{title:44}{company:26}{status_tags(j)}")
        if j.get('leadName'):
            lead = j['leadName'] + (f"  {j['leadUrl']}" if j.get('leadUrl') else '')
            print(f"    lead: {lead}")
    print(f"\n{len(jobs)} job(s).")


def main():
    p = argparse.ArgumentParser(description="Query APHRA application data by status.")
    p.add_argument('--status', choices=list(STATUS_FIELDS) + ['unchecked'],
                   help='filter to a single status')
    p.add_argument('--cycle', help='filter by application cycle')
    p.add_argument('--source', help='substring match on source')
    p.add_argument('--company', help='substring match on company')
    p.add_argument('--search', help='substring match on title/company/field/location')
    p.add_argument('--counts', action='store_true', help='print status counts and exit')
    p.add_argument('--json', action='store_true', help='emit matching jobs as JSON')
    p.add_argument('--api', action='store_true', help='read the live server instead of jobs.json')
    args = p.parse_args()

    try:
        jobs = load_jobs(use_api=args.api)
    except Exception as e:
        print(f"Could not load jobs ({'API' if args.api else JOBS_PATH}): {e}", file=sys.stderr)
        return 1

    if args.counts:
        print_counts(jobs)
        return 0

    result = [j for j in jobs if matches(j, args)]
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_table(result)
    return 0


if __name__ == '__main__':
    sys.exit(main())
