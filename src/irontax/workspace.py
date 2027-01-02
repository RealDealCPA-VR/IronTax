"""Client workspaces: one folder per client under ``clients/`` (git-ignored), nothing shared.

A workspace holds that client's cases and work products and never reads or writes outside its
own folder: client ids and file names are validated (``\\Z`` regex, no Windows reserved device
names, resolved-path containment check), writes are atomic with cross-platform file locking,
and POSIX permissions are restricted (``0o700`` dirs, ``0o600`` files).

Encryption at rest is enabled with ``IRONTAX_KEY`` (or ``key=``) and can be enforced with
``IRONTAX_REQUIRE_ENCRYPTION=1``. Multiple comma-separated keys are supported for key rotation
via ``MultiFernet`` (the first key encrypts; all keys decrypt). Each tenant derives its own
Fernet key via HKDF-SHA256 and binds ciphertext to ``(client_id, kind, name)`` so files cannot
be swapped across tenants or names, with automatic read fallback for legacy shared-key files.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from typing import Any

from .errors import IronTaxError
from .money import to_jsonable

_ID = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
_WINDOWS_RESERVED = frozenset({
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
})
_CONTEXT_PREFIX = b"IRONTAX_WS_V2:"
_HKDF_SALT = b"irontax-workspace-v2"
DEFAULT_ROOT = "clients"

_THREAD_LOCKS_GUARD = threading.Lock()
_THREAD_LOCKS: dict[str, threading.RLock] = {}


def _thread_lock_for(path: Path) -> threading.RLock:
    key = str(path.resolve())
    with _THREAD_LOCKS_GUARD:
        lock = _THREAD_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _THREAD_LOCKS[key] = lock
        return lock


def _chmod_safe(path: Path, mode: int) -> None:
    if os.name != "nt":
        try:
            os.chmod(path, mode)
        except OSError:
            pass


def _mkdir_secure(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    _chmod_safe(path, 0o700)


def _require_encryption_env() -> bool:
    return os.environ.get("IRONTAX_REQUIRE_ENCRYPTION", "").strip().lower() in ("1", "true", "yes")


def _parse_keys(key: str | bytes | None) -> list[bytes]:
    if key is None:
        return []
    raw = key.decode("utf-8") if isinstance(key, bytes) else str(key)
    if not raw.strip():
        return []
    parts = [p.strip().encode("utf-8") for p in raw.split(",") if p.strip()]
    if not parts:
        raise IronTaxError("the encryption key is not a valid Fernet key (use `irontax client keygen`)")
    return parts


def _derive_tenant_fernet_key(master_fernet_key: bytes, client_id: str) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    raw_master = base64.urlsafe_b64decode(master_fernet_key)
    derived = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_HKDF_SALT,
        info=f"tenant:{client_id}".encode("utf-8"),
    ).derive(raw_master)
    return base64.urlsafe_b64encode(derived)


def _build_fernets(key: str | bytes | None, client_id: str):
    keys = _parse_keys(key)
    if not keys:
        return None, None
    try:
        from cryptography.fernet import Fernet, MultiFernet
    except ImportError:
        raise IronTaxError("encryption at rest needs the cryptography package: pip install 'irontax[crypto]'") from None
    try:
        legacy_list = [Fernet(k) for k in keys]
        tenant_list = [Fernet(_derive_tenant_fernet_key(k, client_id)) for k in keys]
    except (ValueError, TypeError):
        raise IronTaxError("the encryption key is not a valid Fernet key (use `irontax client keygen`)") from None
    return MultiFernet(tenant_list), MultiFernet(legacy_list)


def generate_key() -> str:
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        raise IronTaxError("key generation needs the cryptography package: pip install 'irontax[crypto]'") from None
    return Fernet.generate_key().decode()


def _check(name: str, what: str) -> str:
    if not isinstance(name, str) or not _ID.match(name):
        raise IronTaxError(f"invalid {what} {name!r}: use letters, digits, '-' or '_' (max 64)")
    if name.upper() in _WINDOWS_RESERVED or name.split(".", 1)[0].upper() in _WINDOWS_RESERVED:
        raise IronTaxError(f"invalid {what} {name!r}: reserved device name")
    return name


def _ensure_within(root: Path, target: Path) -> None:
    resolved_root = root.resolve()
    resolved_target = target.resolve()
    if not resolved_target.is_relative_to(resolved_root):
        raise IronTaxError(f"path escapes workspace root: {target.name}")


def _atomic_write_bytes(path: Path, data: bytes) -> Path:
    _mkdir_secure(path.parent)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        _chmod_safe(tmp_path, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        _chmod_safe(tmp_path, 0o600)
        os.replace(tmp_path, path)
        _chmod_safe(path, 0o600)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return path


class Workspace:
    def __init__(self, client_id: str, root: str | Path | None = None, key: str | bytes | None = None,
                 require_encryption: bool | None = None):
        self.client_id = _check(client_id, "client id")
        self.root = Path(root if root is not None else os.environ.get("IRONTAX_CLIENTS", DEFAULT_ROOT))
        if self.root.is_dir():
            low = self.client_id.lower()
            try:
                for entry in os.scandir(self.root):
                    if entry.name != self.client_id and entry.name.lower() == low:
                        raise IronTaxError(
                            f"client id {self.client_id!r} collides case-insensitively with existing workspace {entry.name!r}"
                        )
            except OSError:
                pass
        self.dir = self.root / self.client_id
        _ensure_within(self.root, self.dir)
        effective_key = key if key is not None else os.environ.get("IRONTAX_KEY")
        must_encrypt = _require_encryption_env() if require_encryption is None else bool(require_encryption)
        self._tenant_f, self._legacy_f = _build_fernets(effective_key, self.client_id)
        if must_encrypt and self._tenant_f is None:
            raise IronTaxError("encryption is required (IRONTAX_REQUIRE_ENCRYPTION=1): "
                               "set IRONTAX_KEY or pass key=")
        self.encrypted = self._tenant_f is not None

    @contextmanager
    def _lock(self):
        tlock = _thread_lock_for(self.dir)
        with tlock:
            _mkdir_secure(self.dir)
            _ensure_within(self.root, self.dir)
            lock_path = self.dir / ".workspace.lock"
            _ensure_within(self.dir, lock_path)
            with open(lock_path, "a+b") as fh:
                _chmod_safe(lock_path, 0o600)
                if os.name == "nt":
                    import msvcrt
                    fh.seek(0, os.SEEK_END)
                    if fh.tell() == 0:
                        fh.write(b"\x00")
                        fh.flush()
                    fh.seek(0)
                    deadline = time.monotonic() + 10.0
                    while True:
                        try:
                            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                            break
                        except OSError:
                            if time.monotonic() >= deadline:
                                raise IronTaxError(f"workspace {self.client_id} is locked by another process") from None
                            time.sleep(0.02)
                    try:
                        yield
                    finally:
                        fh.seek(0)
                        try:
                            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                        except OSError:
                            pass
                else:
                    import fcntl
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
                    try:
                        yield
                    finally:
                        try:
                            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                        except OSError:
                            pass

    # -- context & crypto
    def _context(self, kind: str, name: str, ext: str) -> bytes:
        return _CONTEXT_PREFIX + f"{self.client_id}:{kind}:{name}{ext}\n".encode("utf-8")

    def _encrypt(self, data: bytes, kind: str, name: str, ext: str) -> bytes:
        assert self._tenant_f is not None
        return self._tenant_f.encrypt(self._context(kind, name, ext) + data)

    def _decrypt(self, raw: bytes, kind: str, name: str, ext: str, filename: str) -> bytes:
        assert self._tenant_f is not None and self._legacy_f is not None
        from cryptography.fernet import InvalidToken
        expected_ctx = self._context(kind, name, ext)
        try:
            plain = self._tenant_f.decrypt(raw)
        except InvalidToken:
            try:
                plain = self._legacy_f.decrypt(raw)
            except InvalidToken:
                raise IronTaxError(f"cannot decrypt {filename}: wrong key or damaged file") from None
            if plain.startswith(_CONTEXT_PREFIX):
                if not plain.startswith(expected_ctx):
                    raise IronTaxError(f"cannot decrypt {filename}: file context mismatch")
                return plain[len(expected_ctx):]
            return plain
        if plain.startswith(_CONTEXT_PREFIX):
            if not plain.startswith(expected_ctx):
                raise IronTaxError(f"cannot decrypt {filename}: file context mismatch")
            return plain[len(expected_ctx):]
        return plain

    # -- files
    def _path(self, kind: str, name: str, ext: str) -> Path:
        safe = _check(name, "name")
        p = self.dir / kind / (safe + ext + (".enc" if self.encrypted else ""))
        _ensure_within(self.dir, p)
        return p

    def _write_unlocked(self, kind: str, name: str, ext: str, text: str) -> Path:
        path = self._path(kind, name, ext)
        _ensure_within(self.root, path)
        data = text.encode("utf-8")
        payload = self._encrypt(data, kind, name, ext) if self.encrypted else data
        return _atomic_write_bytes(path, payload)

    def _write(self, kind: str, name: str, ext: str, text: str) -> Path:
        with self._lock():
            return self._write_unlocked(kind, name, ext, text)

    def _read(self, kind: str, name: str, ext: str) -> str:
        safe = _check(name, "name")
        plain = self.dir / kind / (safe + ext)
        enc = Path(str(plain) + ".enc")
        _ensure_within(self.dir, plain)
        _ensure_within(self.dir, enc)
        with self._lock():
            path, other = (enc, plain) if self.encrypted else (plain, enc)
            if not path.exists():
                if other.exists():
                    raise IronTaxError(f"{other.name} is stored {'unencrypted' if self.encrypted else 'encrypted'}; "
                                       f"{'read it without a key' if self.encrypted else 'give the key to read it'}")
                raise IronTaxError(f"no such file in workspace {self.client_id}: {path.name}")
            _ensure_within(self.root, path)
            data = path.read_bytes()
        if self.encrypted:
            data = self._decrypt(data, kind, safe, ext, path.name)
        return data.decode("utf-8")

    # -- API
    def init(self) -> Path:
        _mkdir_secure(self.dir)
        _ensure_within(self.root, self.dir)
        for sub in ("cases", "work"):
            sub_dir = self.dir / sub
            _mkdir_secure(sub_dir)
            _ensure_within(self.dir, sub_dir)
        return self.dir

    def save_case(self, name: str, case: dict) -> Path:
        return self._write("cases", name, ".json", json.dumps(to_jsonable(case), indent=2, default=str))

    def load_case(self, name: str) -> dict:
        return json.loads(self._read("cases", name, ".json"))

    def save_work_product(self, name: str, wp) -> list[Path]:
        js = json.dumps(wp.to_dict(), indent=2, default=str)
        md = wp.to_markdown()
        with self._lock():
            return [self._write_unlocked("work", name, ".json", js),
                    self._write_unlocked("work", name, ".md", md)]

    def load_work_product(self, name: str) -> dict:
        return json.loads(self._read("work", name, ".json"))

    def update_work_product(self, name: str, wp: dict) -> list[Path]:
        """Store an edited work product dict (e.g. with sign-offs) and refresh its HTML memo."""
        from .review import to_html
        js = json.dumps(wp, indent=2, default=str)
        html = to_html(wp)
        with self._lock():
            return [self._write_unlocked("work", name, ".json", js),
                    self._write_unlocked("work", name, ".html", html)]

    def rotate_keys(self) -> list[Path]:
        """Re-encrypt all encrypted files in this workspace under the current primary key."""
        if not self.encrypted:
            raise IronTaxError("cannot rotate keys on an unencrypted workspace")
        rotated: list[Path] = []
        with self._lock():
            for kind in ("cases", "work"):
                sub = self.dir / kind
                if not sub.exists():
                    continue
                for p in sorted(sub.glob("*.enc")):
                    if p.name.startswith("."):
                        continue
                    _ensure_within(self.dir, p)
                    stem_with_ext = p.name[:-4]
                    base = Path(stem_with_ext)
                    name, ext = base.stem, base.suffix
                    plain = self._decrypt(p.read_bytes(), kind, name, ext, p.name)
                    payload = self._encrypt(plain, kind, name, ext)
                    _atomic_write_bytes(p, payload)
                    rotated.append(p)
        return rotated

    def files(self) -> dict[str, list[str]]:
        return {sub: sorted(p.name for p in (self.dir / sub).glob("*") if not p.name.startswith("."))
                if (self.dir / sub).exists() else []
                for sub in ("cases", "work")}


def list_clients(root: str | Path | None = None) -> list[str]:
    r = Path(root if root is not None else os.environ.get("IRONTAX_CLIENTS", DEFAULT_ROOT))
    if not r.exists():
        return []
    resolved_root = r.resolve()
    out = []
    for p in r.iterdir():
        if p.is_dir() and _ID.match(p.name) and p.name.upper() not in _WINDOWS_RESERVED:
            try:
                if p.resolve().is_relative_to(resolved_root):
                    out.append(p.name)
            except OSError:
                continue
    return sorted(out)


def case_name(case: dict[str, Any], fallback: str) -> str:
    """A safe file name for a case: its id if valid, else the fallback."""
    cid = str(case.get("id") or "")
    if _ID.match(cid) and cid.upper() not in _WINDOWS_RESERVED:
        return cid
    return fallback
