"""Client workspaces: one folder per client under ``clients/`` (git-ignored), nothing shared.

A workspace holds that client's cases and work products and never reads or writes outside its
own folder: client ids and file names are checked, so ``..`` or a path cannot escape it.

Encryption at rest is optional. With a key (``IRONTAX_KEY`` or ``key=``) every file is written
with Fernet (AES-128-CBC + HMAC-SHA256) from the ``cryptography`` package, extra
``irontax[crypto]``. IronTax does not implement cryptography itself. Generate a key with
``irontax client keygen`` and keep it outside the workspace.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from .errors import IronTaxError
from .money import to_jsonable

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
DEFAULT_ROOT = "clients"


def _fernet(key: str | bytes | None):
    if not key:
        return None
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        raise IronTaxError("encryption at rest needs the cryptography package: pip install 'irontax[crypto]'") from None
    try:
        return Fernet(key.encode() if isinstance(key, str) else key)
    except (ValueError, TypeError):
        raise IronTaxError("the encryption key is not a valid Fernet key (use `irontax client keygen`)") from None


def generate_key() -> str:
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        raise IronTaxError("key generation needs the cryptography package: pip install 'irontax[crypto]'") from None
    return Fernet.generate_key().decode()


def _check(name: str, what: str) -> str:
    if not _ID.match(name or ""):
        raise IronTaxError(f"invalid {what} {name!r}: use letters, digits, '-' or '_' (max 64)")
    return name


class Workspace:
    def __init__(self, client_id: str, root: str | Path | None = None, key: str | bytes | None = None):
        self.client_id = _check(client_id, "client id")
        self.root = Path(root or os.environ.get("IRONTAX_CLIENTS", DEFAULT_ROOT))
        self.dir = self.root / self.client_id
        self._f = _fernet(key if key is not None else os.environ.get("IRONTAX_KEY"))
        self.encrypted = self._f is not None

    # -- files
    def _path(self, kind: str, name: str, ext: str) -> Path:
        return self.dir / kind / (_check(name, "name") + ext + (".enc" if self.encrypted else ""))

    def _write(self, path: Path, text: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = text.encode("utf-8")
        path.write_bytes(self._f.encrypt(data) if self._f else data)
        return path

    def _read(self, kind: str, name: str, ext: str) -> str:
        plain = self.dir / kind / (_check(name, "name") + ext)
        enc = Path(str(plain) + ".enc")
        path, other = (enc, plain) if self.encrypted else (plain, enc)
        if not path.exists():
            if other.exists():
                raise IronTaxError(f"{other.name} is stored {'unencrypted' if self.encrypted else 'encrypted'}; "
                                   f"{'read it without a key' if self.encrypted else 'give the key to read it'}")
            raise IronTaxError(f"no such file in workspace {self.client_id}: {path.name}")
        data = path.read_bytes()
        if self._f:
            from cryptography.fernet import InvalidToken
            try:
                data = self._f.decrypt(data)
            except InvalidToken:
                raise IronTaxError(f"cannot decrypt {path.name}: wrong key or damaged file") from None
        return data.decode("utf-8")

    # -- API
    def init(self) -> Path:
        for sub in ("cases", "work"):
            (self.dir / sub).mkdir(parents=True, exist_ok=True)
        return self.dir

    def save_case(self, name: str, case: dict) -> Path:
        return self._write(self._path("cases", name, ".json"), json.dumps(to_jsonable(case), indent=2, default=str))

    def load_case(self, name: str) -> dict:
        return json.loads(self._read("cases", name, ".json"))

    def save_work_product(self, name: str, wp) -> list[Path]:
        return [self._write(self._path("work", name, ".json"), json.dumps(wp.to_dict(), indent=2, default=str)),
                self._write(self._path("work", name, ".md"), wp.to_markdown())]

    def load_work_product(self, name: str) -> dict:
        return json.loads(self._read("work", name, ".json"))

    def update_work_product(self, name: str, wp: dict) -> list[Path]:
        """Store an edited work product dict (e.g. with sign-offs) and refresh its HTML memo."""
        from .review import to_html
        return [self._write(self._path("work", name, ".json"), json.dumps(wp, indent=2, default=str)),
                self._write(self._path("work", name, ".html"), to_html(wp))]

    def files(self) -> dict[str, list[str]]:
        return {sub: sorted(p.name for p in (self.dir / sub).glob("*")) if (self.dir / sub).exists() else []
                for sub in ("cases", "work")}


def list_clients(root: str | Path | None = None) -> list[str]:
    r = Path(root or os.environ.get("IRONTAX_CLIENTS", DEFAULT_ROOT))
    return sorted(p.name for p in r.iterdir() if p.is_dir() and _ID.match(p.name)) if r.exists() else []


def case_name(case: dict[str, Any], fallback: str) -> str:
    """A safe file name for a case: its id if valid, else the fallback."""
    cid = str(case.get("id") or "")
    return cid if _ID.match(cid) else fallback
