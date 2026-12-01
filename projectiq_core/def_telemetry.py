"""Private, non-authoritative performance measurements. No grading policy changes."""
from __future__ import annotations
from contextlib import contextmanager
import json
import math
from pathlib import Path
import os
import threading
import time
import warnings


def _sample():
    import psutil
    proc=psutil.Process(os.getpid())
    # RSS is a sum, not unique physical pages. Children may share memory.
    rss=0; count=0; missed=0
    for p in [proc,*proc.children(recursive=True)]:
        try:
            rss+=p.memory_info().rss;count+=1
        except psutil.Error:
            missed+=1
    return rss, psutil.virtual_memory().available, count, missed


class Sampler:
    def __init__(self, interval=.25, sample=None):
        self.interval=interval;self.sample=sample or _sample
        self.stop=threading.Event();self.worker=None
        self.peak=None;self.min_available=None;self.samples=0;self.missed=0;self.errors=0;self.start=None
    def _take(self):
        try:
            rss,available,count,missed=self.sample()
            if min(rss,available,count,missed)<0:raise ValueError('invalid memory sample')
            self.peak=max(self.peak or 0,rss);self.min_available=available if self.min_available is None else min(self.min_available,available)
            self.samples+=1;self.missed+=missed
        except Exception:
            self.errors+=1
    def _loop(self):
        while not self.stop.wait(self.interval):self._take()
    def __enter__(self):
        self.start=time.perf_counter();self._take()
        if self.samples:
            self.worker=threading.Thread(target=self._loop,daemon=True);self.worker.start()
        return self
    def __exit__(self,*exc):
        self.stop.set()
        if self.worker:self.worker.join()
        self._take()
        self.result={'seconds':round(time.perf_counter()-self.start,4),'sampled_peak_tree_rss_bytes':self.peak,
                     'sampled_min_system_available_bytes':self.min_available,'samples':self.samples,'missed_process_samples':self.missed,
                     'sample_errors':self.errors,'memory_status':'UNAVAILABLE' if not self.samples else 'PARTIAL' if self.errors or self.missed else 'SAMPLED',
                     'exception_type':exc[0].__name__ if exc[0] else None}
        return False


@contextmanager
def stage(records,name):
    sampler=Sampler()
    try:
        with sampler:yield
    finally:
        if hasattr(sampler,'result'):records[name]=sampler.result


def write_telemetry(path, value):
    """Never overwrite a historical measurement or invalidate a successful grade."""
    path=Path(path)
    try:
        data=json.dumps(value,allow_nan=False,indent=2).encode('utf-8')
        # Exclusive create. Remove incomplete new file on an I/O error.
        with path.open('xb') as f:
            try:f.write(data)
            except OSError:
                f.close();path.unlink(missing_ok=True);raise
        return True
    except (OSError,ValueError,TypeError):
        warnings.warn('PROJECTIQ_TELEMETRY_NOT_SAVED',RuntimeWarning)
        return False


def ollama_metric(response,elapsed):
    keys={'total_ns':'total_duration','load_ns':'load_duration','prompt_ns':'prompt_eval_duration','eval_ns':'eval_duration','prompt_tokens':'prompt_eval_count','generated_tokens':'eval_count'}
    row={'http_seconds':round(elapsed,4)}
    for key,src in keys.items():
        v=response.get(src);row[key]=v if type(v) is int and v>=0 else None
    return row


def measured_ms(record):
    if not isinstance(record,dict):return None
    s=record.get('seconds')
    return round(s*1000) if type(s) in (int,float) and math.isfinite(s) and 0<=s<=86400 else None


def model_metrics(client):
    """A legacy/injected client may not expose telemetry; keep its contract unchanged."""
    rows=getattr(client,'call_metrics',None)
    return list(rows) if isinstance(rows,(list,tuple)) else []
