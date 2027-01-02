"""The packaged knowledge base: authorities, rules, issue catalog and firm policies."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .authority import AuthorityStore
from .compliance import Policy, load_policies
from .issues import IssueCatalog
from .rules import Registry

KNOWLEDGE_DIR = Path(__file__).parent / "knowledge"


@dataclass
class KnowledgeBase:
    store: AuthorityStore
    registry: Registry
    issues: IssueCatalog
    policies: list[Policy]
    root: Path
    _fingerprint: str = field(default="", init=False, repr=False, compare=False)
    _actions_cache: tuple[list, list] | None = field(default=None, init=False, repr=False, compare=False)

    @classmethod
    def load(cls, root: Path | None = None) -> "KnowledgeBase":
        root = Path(root) if root else KNOWLEDGE_DIR
        store, registry = AuthorityStore.load(root), Registry.load(root / "rules")
        registry.bind_authorities(store.authorities)
        return cls(store, registry, IssueCatalog.load(root / "issues"), load_policies(root / "policies"), root)

    def actions(self) -> tuple[list, list]:
        """Cached planning actions and not_yet_modeled entries from ``self.root / 'planning'``."""
        if self._actions_cache is None:
            from .planner import load_actions
            self._actions_cache = load_actions(self.root / "planning")
        return self._actions_cache

    def fingerprint(self) -> str:
        """Deterministic SHA-256 over loaded knowledge JSONs, sources/index.json, and rule versions."""
        if not self._fingerprint:
            h = hashlib.sha256()
            for sub in ("authorities", "coverage", "issues", "planning", "policies", "rules"):
                d = self.root / sub
                if d.is_dir():
                    for p in sorted(d.rglob("*.json")):
                        h.update(p.relative_to(self.root).as_posix().encode("utf-8"))
                        h.update(b"\0")
                        h.update(p.read_bytes())
                        h.update(b"\0")
            sources_index = self.root / "sources" / "index.json"
            if sources_index.is_file():
                h.update(b"sources/index.json\0")
                h.update(sources_index.read_bytes())
                h.update(b"\0")
            for rid in sorted(self.registry.rules):
                r = self.registry.rules[rid]
                h.update(f"rule:{rid}:{r.version}:{r.status}\0".encode("utf-8"))
            self._fingerprint = h.hexdigest()
        return self._fingerprint

    def validate(self) -> list[str]:
        """Authority verification + rule validation + issue catalog + planning action + coverage map checks."""
        from .capabilities import validate_coverage
        from .planner import validate_actions
        actions, _ = self.actions()
        return (self.store.verify() + self.registry.validate(set(self.store.authorities))
                + self.issues.validate(self.registry) + validate_actions(actions, self) + validate_coverage(self))


@lru_cache(maxsize=4)
def load_knowledge(root: str | None = None) -> KnowledgeBase:
    return KnowledgeBase.load(Path(root) if root else None)


def reload_knowledge(root: str | None = None) -> KnowledgeBase:
    """Clear the cached KnowledgeBase and research index entries and reload freshly from disk."""
    load_knowledge.cache_clear()
    from . import research
    research.clear_cache()
    return load_knowledge(root)
