"""The packaged knowledge base: authorities, rules, issue catalog and firm policies."""
from __future__ import annotations

from dataclasses import dataclass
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

    @classmethod
    def load(cls, root: Path | None = None) -> "KnowledgeBase":
        root = Path(root) if root else KNOWLEDGE_DIR
        store, registry = AuthorityStore.load(root), Registry.load(root / "rules")
        registry.bind_authorities(store.authorities)
        return cls(store, registry, IssueCatalog.load(root / "issues"), load_policies(root / "policies"), root)

    def validate(self) -> list[str]:
        """Authority verification + rule validation + issue catalog + planning action + coverage map checks."""
        from .capabilities import validate_coverage
        from .planner import load_actions, validate_actions
        actions, _ = load_actions(self.root / "planning")
        return (self.store.verify() + self.registry.validate(set(self.store.authorities))
                + self.issues.validate(self.registry) + validate_actions(actions, self) + validate_coverage(self))


@lru_cache(maxsize=4)
def load_knowledge(root: str | None = None) -> KnowledgeBase:
    return KnowledgeBase.load(Path(root) if root else None)
