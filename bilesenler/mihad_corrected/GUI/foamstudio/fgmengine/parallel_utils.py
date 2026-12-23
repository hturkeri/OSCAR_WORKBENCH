"""Bounded, ordered multiprocessing with one numerical thread per worker."""
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, ThreadPoolExecutor, wait
from collections import deque
import multiprocessing
import os


def ordered_thread_map(function, jobs, max_cpu=1):
    """Bounded shared-memory execution; no multiprocessing queue handles."""
    jobs = iter(jobs)
    sentinel = object()
    with ThreadPoolExecutor(max_workers=max_cpu, thread_name_prefix='fgm-pdf') as pool:
        pending = deque()
        try:
            for _ in range(max_cpu):
                item = next(jobs, sentinel)
                if item is not sentinel:
                    pending.append(pool.submit(function, item))
            while pending:
                yield pending.popleft().result()
                item = next(jobs, sentinel)
                if item is not sentinel:
                    pending.append(pool.submit(function, item))
        finally:
            for future in pending:
                future.cancel()


class JobQueue:
    """Jobs for completed_map that may be added while results are being consumed.

    Add the jobs a result makes possible before asking for the next result.
    """

    def __init__(self, jobs=()):
        self.jobs = deque(jobs)

    def add(self, job):
        self.jobs.append(job)

    def __iter__(self):
        return self

    def __next__(self):
        if not self.jobs:
            raise StopIteration
        return self.jobs.popleft()


def worker_count(max_cpu, jobs):
    if isinstance(max_cpu, bool) or not isinstance(max_cpu, int) or max_cpu < 1:
        raise ValueError('max_cpu must be an integer >= 1')
    return min(max_cpu, os.cpu_count() or 1, max(1, jobs), 61 if os.name == 'nt' else max_cpu)


def ordered_map(function, jobs, max_cpu=1, initializer=None, initargs=()):
    """Keep at most one pending result per worker; preserve input ordering."""
    return _process_map(function, jobs, max_cpu, initializer, initargs, ordered=True)


def completed_map(function, jobs, max_cpu=1, initializer=None, initargs=()):
    """Same bounded pool; yield results as they finish so no worker waits."""
    return _process_map(function, jobs, max_cpu, initializer, initargs, ordered=False)


def _process_map(function, jobs, max_cpu, initializer, initargs, ordered):
    jobs = iter(jobs)
    keys = ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
            'NUMEXPR_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS', 'BLIS_NUM_THREADS')
    previous = {key: os.environ.get(key) for key in keys}
    try:
        # Spawn imports NumPy/Cantera after inheriting these limits.
        for key in keys:
            os.environ[key] = '1'
        with ProcessPoolExecutor(max_workers=max_cpu,
                mp_context=multiprocessing.get_context('spawn'),
                initializer=initializer, initargs=initargs) as pool:
            pending = deque()
            for _ in range(max_cpu):
                item = next(jobs, None)
                if item is not None:
                    pending.append(pool.submit(function, item))
            while pending:
                if ordered:
                    future = pending.popleft()
                else:
                    future = next(iter(wait(pending, return_when=FIRST_COMPLETED).done))
                    pending.remove(future)
                yield future.result()
                # Refill every free worker: the consumer may have added jobs that
                # depend on the result it was just given (see JobQueue).
                while len(pending) < max_cpu:
                    item = next(jobs, None)
                    if item is None:
                        break
                    pending.append(pool.submit(function, item))
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
