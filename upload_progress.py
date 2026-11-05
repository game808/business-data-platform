"""Short-lived, in-memory progress for a single synchronous upload; no business data."""
import re
import threading
import time

_lock = threading.Lock()
_jobs = {}
_STAGES = {'reading', 'checking', 'saving', 'done', 'error'}

def update(token, stage):
    if not re.fullmatch(r'[a-f0-9]{32}', token or '') or stage not in _STAGES:
        return
    with _lock:
        now = time.monotonic()
        for key in list(_jobs):
            if now - _jobs[key][1] > 600:
                del _jobs[key]
        if token not in _jobs and len(_jobs) >= 128:
            del _jobs[min(_jobs, key=lambda k: _jobs[k][1])]
        _jobs[token] = (stage, now)

def status(token):
    with _lock:
        value = _jobs.get(token)
        return {'stage': value[0] if value and time.monotonic()-value[1] <= 600 else 'pending'}
