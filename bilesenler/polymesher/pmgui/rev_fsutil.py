"""Low-level, fault-injectable filesystem helpers of the revision store (no Qt, standard library only).

Every MUTATING filesystem operation of the store goes through :class:`FS`.  After each completed operation
the optional ``hook(op_name, path)`` is called; the tests raise :class:`SimulatedCrash` (a BaseException, so
no ``except Exception`` clean-up code runs - like a real power loss) from the hook to prove that the store is
recoverable after a crash at ANY point between two filesystem operations.

Windows specifics handled here: sharing violations / access denied on ``os.replace`` & friends are retried and
turned into a clear :class:`StoreBusyError`; read-only stored files are made writable before they are removed;
long paths get the ``\\\\?\\`` prefix; no symlinks are ever used.
"""
import errno
import hashlib
import json
import os
import shutil
import stat
import time

IS_WIN = os.name == "nt"
RETRIES = 6          # attempts for operations that fail because another program holds the file
RETRY_DELAY = 0.25   # seconds between attempts (tests set 0)


class StoreError(Exception):
    """Base class of all revision store errors."""


class StoreBusyError(StoreError):
    """A file could not be replaced/removed because another program (ParaView, OpenFOAM, a virus scanner,
    the Explorer preview ...) holds it open.  ``path`` names the file."""

    def __init__(self, message, path=""):
        super().__init__(message)
        self.path = path


class IncompleteOutput(StoreError):
    """The job output is missing or truncated; nothing was committed.  ``problems`` lists the reasons."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("incomplete job output: " + "; ".join(self.problems))


class InvalidRevision(StoreError):
    """The output is complete but declared invalid (invalid cells, protection violated ...)."""

    def __init__(self, reason, revision=None):
        super().__init__(reason)
        self.reason = reason
        self.revision = revision  # set when the invalid output was kept for inspection (not active)


class ActivationError(StoreError):
    """The revision is stored but could not be made active (e.g. a legacy file is locked); the previous active
    revision is untouched.  ``rev_id`` can be activated later with ``restore(rev_id)``."""

    def __init__(self, message, rev_id=None):
        super().__init__(message)
        self.rev_id = rev_id


class DamagedRevision(StoreError):
    """A stored artefact no longer matches its manifest (modified in place through a hard link, disk error)."""


class UnknownRevision(StoreError, KeyError):
    pass


class NothingToUndo(StoreError):
    pass


class SimulatedCrash(BaseException):
    """Raised by test hooks to emulate a crash; deliberately NOT an Exception subclass."""


def lp(path):
    """Windows long-path form (\\\\?\\ prefix) for long absolute paths; identity elsewhere."""
    if not IS_WIN:
        return path
    p = os.path.abspath(path)
    if p.startswith("\\\\?\\") or len(p) < 240:
        return p
    if p.startswith("\\\\"):
        return "\\\\?\\UNC\\" + p[2:]
    return "\\\\?\\" + p


def _busy(e):
    return isinstance(e, PermissionError) or getattr(e, "winerror", None) in (5, 32, 33) \
        or e.errno in (errno.EBUSY, errno.ETXTBSY)


def same_file(a, b):
    """True when both paths are hard links of one file (or the same path)."""
    try:
        sa, sb = os.stat(lp(a)), os.stat(lp(b))
    except OSError:
        return False
    if sa.st_ino == 0 or sb.st_ino == 0:  # file systems without file ids (FAT, some shares)
        return False
    return os.path.samestat(sa, sb)


def sha256_file(path, fsync=False, chunk=4 << 20):
    """(hex sha256, size).  With ``fsync`` the file is flushed to disk in the same pass."""
    h = hashlib.sha256()
    n = 0
    f = None
    if fsync:
        try:
            f = open(lp(path), "r+b")  # Windows needs write access for FlushFileBuffers
        except OSError:
            f = None
    if f is None:
        f = open(lp(path), "rb")
    with f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
            n += len(b)
        if fsync and f.mode != "rb":
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
    return h.hexdigest(), n


def fsync_dir(path):
    if IS_WIN:
        return
    try:
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


class FS:
    """Mutating filesystem operations with retry, Windows quirks and a crash-injection hook."""

    def __init__(self, hook=None, durable=True):
        self.hook = hook
        self.durable = durable
        self.nops = 0
        self.link_fallbacks = 0

    def _tick(self, op, path):
        self.nops += 1
        if self.hook is not None:
            self.hook(op, path)

    def _retry(self, fn, path, what):
        last = None
        n = max(1, RETRIES)
        for i in range(n):
            try:
                return fn()
            except OSError as e:
                if not _busy(e):
                    raise
                last = e
                if i + 1 < n and RETRY_DELAY > 0:
                    time.sleep(RETRY_DELAY)
        raise StoreBusyError(
            f"Cannot {what} '{path}': the file is in use by another program (for example ParaView, an OpenFOAM "
            f"run, an Explorer preview or a virus scanner) or access is denied. Close it and try again. ({last})",
            path) from last

    # ---------------------------------------------------------------- directories
    def makedirs(self, path):
        if os.path.isdir(lp(path)):
            return
        os.makedirs(lp(path), exist_ok=True)
        self._tick("mkdir", path)

    def rename(self, src, dst):
        self._retry(lambda: os.rename(lp(src), lp(dst)), dst, "rename")
        self._tick("rename", dst)
        if self.durable:
            fsync_dir(os.path.dirname(dst))

    def replace(self, src, dst):
        def go():
            try:
                os.replace(lp(src), lp(dst))
            except PermissionError:
                # Windows: replacing a read-only file fails; clear the attribute once and retry
                if os.path.exists(lp(dst)) and not os.access(lp(dst), os.W_OK):
                    os.chmod(lp(dst), stat.S_IREAD | stat.S_IWRITE)
                    os.replace(lp(src), lp(dst))
                else:
                    raise
        self._retry(go, dst, "replace")
        self._tick("replace", dst)

    # ---------------------------------------------------------------- files
    def remove(self, path):
        def go():
            try:
                os.remove(lp(path))
            except FileNotFoundError:
                return False
            except PermissionError:
                if os.path.exists(lp(path)):
                    os.chmod(lp(path), stat.S_IREAD | stat.S_IWRITE)
                    os.remove(lp(path))
                else:
                    return False
            return True
        if self._retry(go, path, "delete"):
            self._tick("remove", path)

    def rmtree(self, path):
        """Remove a directory tree (one tick per removed entry so crashes in the middle are testable)."""
        if not os.path.lexists(lp(path)):
            return
        for root, dirs, files in os.walk(lp(path), topdown=False):
            for f in files:
                self.remove(os.path.join(root, f))
            for d in dirs:
                p = os.path.join(root, d)
                self._retry(lambda p=p: os.rmdir(p) if os.path.isdir(p) else None, p, "remove folder")
                self._tick("rmdir", p)
        self._retry(lambda: os.rmdir(lp(path)), path, "remove folder")
        self._tick("rmdir", path)

    def link_or_copy(self, src, dst):
        """Hard link, or a copy when linking is impossible (other volume, FAT/exFAT, some network shares)."""
        try:
            os.link(lp(src), lp(dst))  # no retry: ANY failure (EXDEV, EPERM on FAT/SMB ...) falls back to a copy
            mode = "link"
        except (OSError, NotImplementedError, AttributeError):
            self.link_fallbacks += 1
            self.copyfile(src, dst, tick=False)
            mode = "copy"
        self._tick(mode, dst)
        return mode

    def copyfile(self, src, dst, tick=True):
        def go():
            shutil.copyfile(lp(src), lp(dst))
            try:
                st = os.stat(lp(src))
                os.utime(lp(dst), ns=(st.st_atime_ns, st.st_mtime_ns))
            except OSError:
                pass
            if self.durable:
                try:
                    with open(lp(dst), "r+b") as f:
                        os.fsync(f.fileno())
                except OSError:
                    pass
        self._retry(go, dst, "copy")
        if tick:
            self._tick("copy", dst)

    def write_atomic(self, path, data):
        """write-new-then-os.replace; ``data`` is bytes."""
        tmp = path + ".tmp"

        def go():
            with open(lp(tmp), "wb") as f:
                f.write(data)
                f.flush()
                if self.durable:
                    os.fsync(f.fileno())
        self._retry(go, tmp, "write")
        self._tick("write", tmp)
        self.replace(tmp, path)
        if self.durable:
            fsync_dir(os.path.dirname(path))

    def write_json_atomic(self, path, obj):
        self.write_atomic(path, json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=False).encode("utf-8"))

    def append_line(self, path, text):
        data = (text.rstrip("\n") + "\n").encode("utf-8")

        def go():
            with open(lp(path), "ab") as f:
                f.write(data)
                f.flush()
                if self.durable:
                    os.fsync(f.fileno())
        self._retry(go, path, "append to")
        self._tick("append", path)

    def set_readonly(self, path):
        try:
            mode = os.stat(lp(path)).st_mode
            if mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH):
                os.chmod(lp(path), mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
                self._tick("chmod", path)
        except OSError:
            pass

    def set_writable(self, path):
        try:
            os.chmod(lp(path), stat.S_IREAD | stat.S_IWRITE)
            self._tick("chmod", path)
        except OSError:
            pass
