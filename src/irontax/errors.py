"""Exceptions. Missing facts and abstentions are normal outcomes, not crashes."""
from __future__ import annotations


class IronTaxError(Exception):
    """Base class for IronTax errors."""


class ExprError(IronTaxError):
    """An expression is malformed (compile time) or cannot be evaluated (run time)."""


class RuleError(IronTaxError):
    """The rule registry or a rule file is invalid."""


class AuthorityError(IronTaxError):
    """The authority store or a source snapshot is invalid."""


class Missing(IronTaxError):
    """One or more facts needed to finish a calculation were not provided."""

    def __init__(self, names):
        self.names = frozenset(names)
        super().__init__("missing facts: " + ", ".join(sorted(self.names)))


class Abstain(IronTaxError):
    """IronTax will not produce a value: the rule or parameter is not effective, or unsupported."""

    def __init__(self, name: str, reason: str):
        self.name = name
        self.reason = reason
        super().__init__(f"{name}: {reason}")
