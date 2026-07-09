import http.server
import os
import json
import time
import glob
import random
import string
import tempfile
import datetime
import threading
import fcntl

PORT = 3001
DIRECTORY = os.path.dirname(os.path.abspath(__file__))
JOBS_PATH = os.path.join(DIRECTORY, 'jobs.json')
LOCK_PATH = os.path.join(DIRECTORY, 'jobs.lock')
TOMBSTONE_PATH = os.path.join(DIRECTORY, 'tombstones.json')
BACKUP_GLOB = os.path.join(DIRECTORY, 'jobs.prewrite-*.backup.json')
BACKUP_KEEP = 20
LOCK_TIMEOUT = 2.0  # seconds to wait for the write lock before returning 503

BOOL_FIELDS = ('isNew', 'applied', 'followedUp', 'interview', 'rejected', 'expired', 'onHold')
STR_FIELDS = ('title', 'company', 'cycle', 'source', 'location', 'locationType', 'pay',
              'payType', 'field', 'link', 'category', 'leadName', 'leadUrl',
              'appliedAt', 'interviewDate', 'addedAt', 'updatedAt')
LOCATION_TYPES = ('', 'In-person', 'Hybrid', 'Remote')
PAY_TYPES = ('', 'per hour', 'per month', 'per year')


def gen_id():
    chars = string.digits + 'abcdefghijklmnopqrstuvwxyz'
    t = int(time.time() * 1000)
    ts = ''
    while t > 0:
        ts = chars[t % 36] + ts
        t //= 36
    rand = ''.join(random.choices(chars, k=6))
    return f'j-{ts}-{rand}'


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def normalize(job):
    """Ensure a job entry is self-consistent. Preserves unknown fields."""
    if not job.get('id'):
        job['id'] = gen_id()
    for f in BOOL_FIELDS:
        job[f] = bool(job.get(f, False))
    for f in STR_FIELDS:
        if f not in job or job[f] is None:
            job[f] = ''
    return job


class FileLock:
    """Exclusive flock on jobs.lock, honored by both the API and the pipeline."""

    def __init__(self, timeout=LOCK_TIMEOUT):
        self.timeout = timeout
        self.fd = None

    def __enter__(self):
        self.fd = open(LOCK_PATH, 'w')
        deadline = time.time() + self.timeout
        while True:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError:
                if time.time() >= deadline:
                    self.fd.close()
                    self.fd = None
                    raise TimeoutError('jobs.lock busy')
                time.sleep(0.05)

    def __exit__(self, *exc):
        if self.fd:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
            self.fd.close()
            self.fd = None


def read_jobs():
    if not os.path.exists(JOBS_PATH):
        return []
    with open(JOBS_PATH, 'r', encoding='utf-8') as f:
        data = json.load(f)
    if isinstance(data, dict):
        data = data.get('jobs', [])
    return data if isinstance(data, list) else []


def _backup_and_prune():
    if not os.path.exists(JOBS_PATH):
        return
    ts = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    dest = os.path.join(DIRECTORY, f'jobs.prewrite-{ts}.backup.json')
    if not os.path.exists(dest):
        with open(JOBS_PATH, 'rb') as src, open(dest, 'wb') as out:
            out.write(src.read())
    backups = sorted(glob.glob(BACKUP_GLOB))
    for old in backups[:-BACKUP_KEEP]:
        try:
            os.remove(old)
        except OSError:
            pass


def write_jobs(jobs):
    """Backup + atomic write. Caller MUST hold the FileLock."""
    _backup_and_prune()
    fd, tmp = tempfile.mkstemp(dir=DIRECTORY, prefix='jobs.json.', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(jobs, f, ensure_ascii=False, indent=2)
        os.replace(tmp, JOBS_PATH)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


# ---- Excel mirror ----
# After any change, regenerate 'APHRA Status.xlsx' so the app's statuses (incl. On Hold,
# which never existed in the hand-maintained workbook) are viewable in a spreadsheet.
# Trailing-debounced so a burst of toggles produces one write reflecting the final state.
_export_timer = [None]
_export_timer_lock = threading.Lock()


def _do_export():
    # Regenerate the on-disk feeds. aphra-state.json is the contract file for external
    # readers; the xlsx is the human-viewable mirror. Failures never affect the API.
    try:
        import export_state
        export_state.export()
    except Exception:
        pass
    try:
        import export_to_xlsx
        export_to_xlsx.export()
    except Exception:
        pass


def schedule_export(delay=1.0):
    with _export_timer_lock:
        if _export_timer[0]:
            _export_timer[0].cancel()
        t = threading.Timer(delay, _do_export)
        t.daemon = True
        _export_timer[0] = t
        t.start()


def load_tombstones():
    if not os.path.exists(TOMBSTONE_PATH):
        return []
    try:
        with open(TOMBSTONE_PATH, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def record_tombstone(job_id):
    ids = load_tombstones()
    if job_id not in ids:
        ids.append(job_id)
        fd, tmp = tempfile.mkstemp(dir=DIRECTORY, prefix='tombstones.', suffix='.tmp')
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(ids, f)
        os.replace(tmp, TOMBSTONE_PATH)


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=DIRECTORY, **kwargs)

    def log_message(self, fmt, *args):
        pass  # quiet

    # ---- helpers ----
    def _send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def _cors(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, PATCH, PUT, DELETE, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')

    def _read_body(self):
        length = int(self.headers.get('Content-Length') or 0)
        if not length:
            return None
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode('utf-8'))
        except ValueError:
            return None

    def _job_id_from_path(self):
        # /api/jobs/{id}
        parts = self.path.split('?', 1)[0].rstrip('/').split('/')
        if len(parts) == 4 and parts[1] == 'api' and parts[2] == 'jobs':
            return parts[3]
        return None

    # ---- routing ----
    def do_OPTIONS(self):
        if self.path.startswith('/api/'):
            self.send_response(204)
            self._cors()
            self.end_headers()
        else:
            self.send_response(204)
            self.end_headers()

    def do_GET(self):
        path = self.path.split('?', 1)[0]
        if path == '/api/health':
            return self._send_json({'ok': True, 'count': len(read_jobs())})
        if path == '/api/jobs':
            jobs = [normalize(j) for j in read_jobs()]
            return self._send_json({'jobs': jobs, 'count': len(jobs)})
        jid = self._job_id_from_path()
        if jid is not None:
            for j in read_jobs():
                if j.get('id') == jid:
                    return self._send_json(normalize(j))
            return self._send_json({'error': 'not found'}, 404)
        # fall through to static file serving
        return super().do_GET()

    def do_PATCH(self):
        jid = self._job_id_from_path()
        if jid is None:
            return self._send_json({'error': 'bad path'}, 400)
        patch = self._read_body()
        if patch is None or not isinstance(patch, dict):
            return self._send_json({'error': 'invalid body'}, 400)
        try:
            with FileLock():
                jobs = read_jobs()
                target = None
                for j in jobs:
                    if j.get('id') == jid:
                        target = j
                        break
                if target is None:
                    return self._send_json({'error': 'not found'}, 404)
                was_applied = bool(target.get('applied'))
                for k, v in patch.items():
                    if k == 'id':
                        continue
                    target[k] = v
                normalize(target)
                if target.get('applied') and not was_applied and not target.get('appliedAt'):
                    target['appliedAt'] = now_iso()
                if not target.get('applied'):
                    target['appliedAt'] = ''
                target['updatedAt'] = now_iso()
                write_jobs(jobs)
                schedule_export()
                return self._send_json(target)
        except TimeoutError:
            return self._send_json({'error': 'lock busy'}, 503)

    def do_POST(self):
        path = self.path.split('?', 1)[0]
        if path in ('/api/export-xlsx', '/api/export'):
            try:
                import export_state
                import export_to_xlsx
                state = export_state.export()
                xlsx = export_to_xlsx.export()
                return self._send_json({'ok': True, 'state': state, 'xlsx': xlsx})
            except Exception as e:
                return self._send_json({'ok': False, 'error': str(e)}, 500)
        if path != '/api/jobs':
            return self._send_json({'error': 'bad path'}, 400)
        body = self._read_body()
        if body is None:
            return self._send_json({'error': 'invalid body'}, 400)
        incoming = body.get('jobs') if isinstance(body, dict) and 'jobs' in body else body
        if isinstance(incoming, dict):
            incoming = [incoming]
        if not isinstance(incoming, list):
            return self._send_json({'error': 'invalid body'}, 400)
        for j in incoming:
            if j.get('locationType', '') not in LOCATION_TYPES:
                return self._send_json({'error': f"invalid locationType: {j.get('locationType')}"}, 400)
            if j.get('payType', '') not in PAY_TYPES:
                return self._send_json({'error': f"invalid payType: {j.get('payType')}"}, 400)
        try:
            with FileLock():
                jobs = read_jobs()
                created = []
                for j in incoming:
                    j['id'] = gen_id()
                    j['isNew'] = True
                    if not j.get('addedAt'):
                        j['addedAt'] = now_iso()
                    j['updatedAt'] = now_iso()
                    normalize(j)
                    created.append(j)
                jobs = created + jobs
                write_jobs(jobs)
                schedule_export()
                return self._send_json({'created': created, 'count': len(created)}, 201)
        except TimeoutError:
            return self._send_json({'error': 'lock busy'}, 503)

    def do_PUT(self):
        # Bulk replace — used by the one-time localStorage migration.
        path = self.path.split('?', 1)[0]
        if path != '/api/jobs':
            return self._send_json({'error': 'bad path'}, 400)
        body = self._read_body()
        incoming = body.get('jobs') if isinstance(body, dict) else body
        if not isinstance(incoming, list):
            return self._send_json({'error': 'invalid body'}, 400)
        try:
            with FileLock():
                prev = {j.get('id'): j for j in read_jobs()}
                stamp = now_iso()
                track = BOOL_FIELDS + ('interviewDate', 'interviewTime', 'appliedAt')
                jobs = []
                for j in incoming:
                    j = normalize(dict(j))
                    old = prev.get(j['id'])
                    changed = old is None or any(
                        (bool(old.get(f)) if f in BOOL_FIELDS else (old.get(f) or '')) !=
                        (bool(j.get(f)) if f in BOOL_FIELDS else (j.get(f) or ''))
                        for f in track)
                    # Stamp on a real change; otherwise carry the prior timestamp forward
                    # (back-filling now for entries that never had one).
                    j['updatedAt'] = stamp if changed else (old.get('updatedAt') or stamp)
                    jobs.append(j)
                write_jobs(jobs)
                schedule_export()
                return self._send_json({'jobs': jobs, 'count': len(jobs)})
        except TimeoutError:
            return self._send_json({'error': 'lock busy'}, 503)

    def do_DELETE(self):
        jid = self._job_id_from_path()
        if jid is None:
            return self._send_json({'error': 'bad path'}, 400)
        try:
            with FileLock():
                jobs = read_jobs()
                new_jobs = [j for j in jobs if j.get('id') != jid]
                if len(new_jobs) == len(jobs):
                    return self._send_json({'error': 'not found'}, 404)
                record_tombstone(jid)
                write_jobs(new_jobs)
                schedule_export()
                return self._send_json({'ok': True})
        except TimeoutError:
            return self._send_json({'error': 'lock busy'}, 503)


if __name__ == '__main__':
    with http.server.HTTPServer(('127.0.0.1', PORT), Handler) as httpd:
        print(f"Serving {DIRECTORY} at http://127.0.0.1:{PORT} (API: /api/jobs)")
        httpd.serve_forever()
