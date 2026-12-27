"""Optional language-model help, behind a narrow, validated interface.

The engine never needs a model. When one is configured it may only:

* propose facts from free text: each one must name a known input, quote the text it came from
  (the quote is checked against the text) and pass the input's type check; it enters the case as
  an *assumption* that a preparer must confirm;
* point at catalog issues: only ids that exist in the issue catalog are kept;
* raise questions for the reviewer: free text that is shown, never used to certify anything.

Confidentiality: identifiers (SSN/ITIN, EIN, emails, phone and account numbers) are redacted
before any call. A remote provider must be enabled explicitly (``allow_remote=True`` or
``IRONTAX_ALLOW_REMOTE=1``) and every remote call is written, as sent, to an audit log.
Answers are cached by a hash of the request, so a resolved question never costs inference twice.

Providers: ``anthropic[:model]`` (the official ``anthropic`` SDK, optional extra ``irontax[llm]``)
and ``ollama:<model>`` / ``local:<model>`` for a model server on this machine with an
OpenAI-compatible chat endpoint (standard library HTTP).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlparse

from .authority import normalize
from .engine import coerce
from .errors import IronTaxError

DEFAULT_ANTHROPIC_MODEL = "claude-opus-5-6"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
MAX_QUESTIONS = 10
MAX_QUESTION_CHARS = 500


# ---------------------------------------------------------------------------- redaction
_PATTERNS = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("EIN", re.compile(r"\b\d{2}-\d{7}\b")),
    ("PHONE", re.compile(r"(?<!\d)(?:\+?1[-. ]?)?\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}(?!\d)")),
    ("ACCOUNT", re.compile(r"\b\d{9,17}\b")),  # bare 9+ digit runs: SSN/ITIN without dashes, accounts
]


def redact(text: str) -> str:
    for label, pattern in _PATTERNS:
        text = pattern.sub(f"[{label}]", text)
    return text


# ---------------------------------------------------------------------------- models
class Model(Protocol):
    name: str
    remote: bool

    def complete_json(self, system: str, prompt: str, schema: dict) -> dict | None:
        """Return an object matching ``schema``, or None when no usable answer was produced."""


class NullModel:
    """No inference. The engine reports missing facts instead of guessing them."""
    name, remote = "none", False

    def complete_json(self, system, prompt, schema):
        return None


def _remote_allowed(allow_remote: bool | None) -> bool:
    if allow_remote is not None:
        return allow_remote
    return os.environ.get("IRONTAX_ALLOW_REMOTE", "") == "1"


class AnthropicModel:
    """Claude through the official SDK, with JSON-schema structured output."""
    remote = True

    def __init__(self, model: str = DEFAULT_ANTHROPIC_MODEL, allow_remote: bool | None = None,
                 effort: str = "medium", client: Any = None):
        if not _remote_allowed(allow_remote):
            raise IronTaxError("the Anthropic API is a remote provider: client text would leave this machine "
                               "(after redaction). Enable it explicitly with IRONTAX_ALLOW_REMOTE=1.")
        self.name, self.effort = f"anthropic:{model}", effort
        self.model = model
        self.last_error = ""
        try:
            import anthropic
        except ImportError:
            anthropic = None
        if client is None:
            if anthropic is None:
                raise IronTaxError("the Anthropic provider needs the SDK: pip install 'irontax[llm]'")
            client = anthropic.Anthropic()  # credentials: ANTHROPIC_API_KEY or an `ant auth login` profile
        self.client = client
        self._api_errors = (anthropic.APIStatusError, anthropic.APIConnectionError) if anthropic else ()

    def complete_json(self, system, prompt, schema):
        try:
            resp = self.client.beta.messages.create(
                model=self.model, max_tokens=16000, system=system,
                messages=[{"role": "user", "content": prompt}],
                output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": schema}},
                betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        except self._api_errors as exc:  # status and connection errors (the SDK already retried)
            self.last_error = f"{type(exc).__name__}: {exc}"
            return None
        if resp.stop_reason != "end_turn":  # refusal, max_tokens, schema_enforcement_failed: no usable output
            self.last_error = f"stop_reason {resp.stop_reason}"
            return None
        text = next((b.text for b in reversed(resp.content) if b.type == "text"), "")
        try:
            return json.loads(text)
        except ValueError:
            self.last_error = "response was not JSON"
            return None


class LocalModel:
    """A model server on this machine (Ollama, LM Studio, vLLM) via its OpenAI-compatible chat endpoint."""

    def __init__(self, model: str, base_url: str, allow_remote: bool | None = None, timeout: float = 300):
        host = urlparse(base_url).hostname or ""
        self.remote = host not in LOCAL_HOSTS
        if self.remote and not _remote_allowed(allow_remote):
            raise IronTaxError(f"{base_url} is not on this machine; enable remote inference explicitly "
                               "with IRONTAX_ALLOW_REMOTE=1")
        self.name, self.model, self.base_url, self.timeout = f"local:{model}@{base_url}", model, base_url.rstrip("/"), timeout
        self.last_error = ""

    def complete_json(self, system, prompt, schema):
        body = {"model": self.model, "temperature": 0, "stream": False,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                "response_format": {"type": "json_schema",
                                    "json_schema": {"name": "irontax", "schema": schema, "strict": True}}}
        req = urllib.request.Request(self.base_url + "/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read())
            return json.loads(data["choices"][0]["message"]["content"])
        except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError, TypeError) as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            return None


def make_model(spec: str, allow_remote: bool | None = None) -> Model:
    """``none`` | ``anthropic[:model]`` | ``ollama:<model>`` | ``local:<model>`` (IRONTAX_LOCAL_URL)."""
    provider, _, model = spec.partition(":")
    if provider in ("none", "null", ""):
        return NullModel()
    if provider == "anthropic":
        return AnthropicModel(model or DEFAULT_ANTHROPIC_MODEL, allow_remote)
    if provider == "ollama":
        if not model:
            raise IronTaxError("name the model, e.g. ollama:llama3.1")
        return LocalModel(model, os.environ.get("IRONTAX_OLLAMA_URL", "http://127.0.0.1:11434/v1"), allow_remote)
    if provider == "local":
        if not model:
            raise IronTaxError("name the model, e.g. local:qwen3")
        return LocalModel(model, os.environ.get("IRONTAX_LOCAL_URL", "http://127.0.0.1:1234/v1"), allow_remote)
    raise IronTaxError(f"unknown model provider {provider!r}; use none, anthropic, ollama or local")


# ---------------------------------------------------------------------------- assistant
SYSTEM = ("You assist a deterministic U.S. tax engine. You never compute tax and never decide what the law is. "
          "Answer only with JSON matching the schema. Use only what the text states; when the text does not "
          "state something, leave it out.")


class Assistant:
    """What the pipeline calls. Validates every model output; counts calls; caches answers."""

    def __init__(self, model: Model, home: str | Path | None = None):
        self.model = model
        self.home = Path(home or os.environ.get("IRONTAX_HOME", ".irontax"))
        self.calls = self.cached = 0
        self.errors: list[str] = []
        self.rejected: list[str] = []  # model outputs dropped by validation

    # -- plumbing
    def _ask(self, task: str, prompt: str, schema: dict) -> dict | None:
        if isinstance(self.model, NullModel):
            return None
        prompt = redact(prompt)
        key = hashlib.sha256(json.dumps([self.model.name, SYSTEM, task, prompt, schema], sort_keys=True)
                             .encode()).hexdigest()
        path = self.home / "cache" / f"{key}.json"
        if path.exists():
            self.cached += 1
            return json.loads(path.read_text(encoding="utf-8"))
        if self.model.remote:
            self._audit(task, prompt)
        self.calls += 1
        out = self.model.complete_json(SYSTEM, prompt, schema)
        if not isinstance(out, dict):
            self.errors.append(f"{task}: no usable answer ({getattr(self.model, 'last_error', '') or 'empty'})")
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(out), encoding="utf-8")
        return out

    def _audit(self, task: str, prompt: str) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        rec = {"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "provider": self.model.name, "task": task,
               "sent": prompt}
        with open(self.home / "audit.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")

    def stats(self) -> dict:
        return {"calls": self.calls, "cached": self.cached, "model": self.model.name,
                "errors": list(self.errors), "rejected_outputs": list(self.rejected)}

    # -- tasks
    def extract_facts(self, text: str, inputs: dict) -> dict[str, Any]:
        """Facts stated in ``text``. Elections are the taxpayer's choice and are never extracted."""
        allowed = {n: s for n, s in inputs.items() if not s.election}
        if not allowed or not text.strip():
            return {}
        catalog = "\n".join(f"- {n} ({s.type}{': ' + '/'.join(s.values) if s.values else ''}): {s.description}"
                            for n, s in sorted(allowed.items()))
        schema = {"type": "object", "additionalProperties": False, "required": ["facts"], "properties": {
            "facts": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["name", "value", "quote"],
                "properties": {"name": {"type": "string", "enum": sorted(allowed)},
                               "value": {"type": "string"},
                               "quote": {"type": "string"}}}}}}
        prompt = (f"Facts the engine understands:\n{catalog}\n\nCase text:\n<<<\n{text}\n>>>\n\n"
                  "List each fact the text states. value: the plain value (numbers without $ or commas; "
                  "true/false; or one of the listed choices). quote: the exact words of the text it comes from.")
        out = self._ask("extract_facts", prompt, schema) or {}
        haystack = normalize(redact(text)).lower()
        facts: dict[str, Any] = {}
        for item in out.get("facts", []) if isinstance(out.get("facts"), list) else []:
            if not isinstance(item, dict):
                continue
            name, value, quote = item.get("name"), item.get("value"), str(item.get("quote", ""))
            if name not in allowed:
                self.rejected.append(f"unknown fact {name!r}")
                continue
            if not quote.strip() or normalize(quote).lower() not in haystack:
                self.rejected.append(f"{name}: quote not found in the text")
                continue
            raw = value.replace(",", "").replace("$", "").strip() if isinstance(value, str) else value
            try:
                facts[name] = coerce(allowed[name], raw, name)
            except Exception:  # noqa: BLE001 - any coercion failure means the value is not usable
                self.rejected.append(f"{name}: value {value!r} does not fit type {allowed[name].type}")
        return facts

    def discover_issues(self, text: str, catalog: list[tuple[str, str]]) -> list[str]:
        ids = [i for i, _ in catalog]
        if not ids or not text.strip():
            return []
        schema = {"type": "object", "additionalProperties": False, "required": ["issue_ids"], "properties": {
            "issue_ids": {"type": "array", "items": {"type": "string", "enum": ids}}}}
        listing = "\n".join(f"- {i}: {t}" for i, t in catalog)
        out = self._ask("discover_issues", f"Issue catalog:\n{listing}\n\nCase:\n<<<\n{text}\n>>>\n\n"
                        "Which catalog issues does the case raise?", schema) or {}
        found = out.get("issue_ids", []) if isinstance(out.get("issue_ids"), list) else []
        self.rejected += [f"unknown issue {i!r}" for i in found if i not in ids]
        return [i for i in dict.fromkeys(found) if i in ids]

    def challenge(self, summary: str) -> list[str]:
        schema = {"type": "object", "additionalProperties": False, "required": ["questions"], "properties": {
            "questions": {"type": "array", "items": {"type": "string"}}}}
        out = self._ask("challenge", "Act as a skeptical reviewing preparer. What facts, provisions or "
                        "elections could make this result wrong? Ask short, specific questions; at most "
                        f"{MAX_QUESTIONS}.\n\n{summary}", schema) or {}
        qs = out.get("questions", []) if isinstance(out.get("questions"), list) else []
        return [str(q)[:MAX_QUESTION_CHARS] for q in qs if str(q).strip()][:MAX_QUESTIONS]

    def research(self, question: str, passages: list[dict]) -> dict | None:
        """A short answer from the numbered ``passages`` only, each point cited with an exact quote.

        The caller (``irontax.research``) checks every quote against the stored text and drops what it cannot find."""
        schema = {"type": "object", "additionalProperties": False, "required": ["answer", "citations"], "properties": {
            "answer": {"type": "string"},
            "citations": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["passage", "quote"],
                "properties": {"passage": {"type": "integer"}, "quote": {"type": "string"}}}}}}
        listing = "\n\n".join(f"[{p['n']}] {p['title']} ({p['source']})\n{p['text']}" for p in passages)
        prompt = (f"Question: {question}\n\nPassages from stored official documents:\n<<<\n{listing}\n>>>\n\n"
                  "Answer the question from these passages only, in a few sentences, citing passages as [n]. For "
                  "each point give a citation: the passage number and the exact words of that passage it rests on. "
                  "If the passages do not answer the question, say so and give no citations.")
        return self._ask("research", prompt, schema)
