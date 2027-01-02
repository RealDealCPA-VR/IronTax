"""Optional language-model help, behind a narrow, validated interface.

The engine never needs a model. When one is configured it may only:

* propose facts from free text: each one must name a known input, quote the text it came from
  (the quote is checked against the text) and pass the input's type check; it enters the case as
  an *assumption* that a preparer must confirm;
* point at catalog issues: only ids that exist in the issue catalog are kept;
* raise questions for the reviewer: free text that is shown, never used to certify anything.

Confidentiality: identifiers (SSN/ITIN including spaced forms, EIN, credit card numbers, emails,
phone and account numbers) are redacted before any call without corrupting dollar amounts. A
remote provider must be enabled explicitly (``allow_remote=True`` or ``IRONTAX_ALLOW_REMOTE=1``)
and every remote call is written, as sent, to an audit log. Answers are cached by a hash of the
request, so a resolved question never costs inference twice.

Providers: ``anthropic[:model]`` (the official ``anthropic`` SDK, optional extra ``irontax[llm]``),
``openai:<model>``, ``vllm:<model>``, ``ollama:<model>``, and ``local:<model>`` for OpenAI-compatible
servers (standard library HTTP, optional Bearer token via ``IRONTAX_LLM_API_KEY`` / ``OPENAI_API_KEY``).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlparse

from .authority import normalize
from .engine import coerce
from .errors import IronTaxError

# Direct AnthropicModel() keeps backward compatibility; make_model("anthropic") and
# IRONTAX_ZERO_DATA_RETENTION=1 default to ZERO_RETENTION_ANTHROPIC_MODEL (zero-retention eligible).
DEFAULT_ANTHROPIC_MODEL = "claude-opus-5-6"
ZERO_RETENTION_ANTHROPIC_MODEL = "claude-opus-5-5"
_RETENTION_MODELS = frozenset({"claude-opus-5-6"})

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
MAX_QUESTIONS = 10
MAX_QUESTION_CHARS = 500
DEFAULT_MAX_TOKENS = 4096
MAX_RESPONSE_BYTES = 5_000_000
DEFAULT_MAX_EXTRACT_INPUTS = 250
_RETRYABLE_HTTP_STATUS = frozenset({429, 500, 502, 503, 504})

# Mirrors pipeline.RETURNS without importing pipeline at module load time.
_RETURN_PREFIXES: dict[str, tuple[str, ...]] = {
    "1040": ("fed.ind.",),
    "1120": ("fed.corp.",),
    "1041": ("fed.fid.",),
    "1065": ("fed.pship.",),
    "1120S": ("fed.scorp.",),
    "941": ("fed.f941.",),
    "944": ("fed.f944.",),
    "940": ("fed.f940.",),
    "945": ("fed.f945.",),
    "943": ("fed.f943.",),
    "941X": ("fed.f941x.",),
    "944X": ("fed.f944x.",),
    "943X": ("fed.f943x.",),
    "CT1X": ("fed.ct1x.",),
    "CT1": ("fed.ct1.",),
    "709": ("fed.gift.",),
    "706": ("fed.estate.",),
    "990T": ("fed.eo.",),
    "2290": ("fed.hvut.",),
    "720": ("fed.excise.",),
    "8849": ("fed.f8849.",),
}

# Core Form 1040 rules kept in every individual extraction prompt so common facts stay compact.
_CORE_1040_RULES = frozenset({
    "fed.ind.income",
    "fed.ind.total_income",
    "fed.ind.agi",
    "fed.ind.standard_deduction",
    "fed.ind.schedule_a",
    "fed.ind.deduction",
    "fed.ind.regular_tax",
    "fed.ind.taxable_income",
    "fed.ind.payments",
    "fed.ind.total_tax",
    "fed.ind.child_tax_credit",
    "fed.ind.earned_income",
    "fed.ind.earned_income_credit",
    "fed.ind.se_tax",
    "fed.ind.qbi_deduction",
    "fed.ind.schedule_d",
    "fed.ind.form_8960",
    "fed.ind.form_8959",
    "fed.ind.ira_deduction",
    "fed.ind.form_8889",
})

_WORD_RE = re.compile(r"[a-z0-9]{2,}")


# ---------------------------------------------------------------------------- redaction
_PATTERNS = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    # Credit/debit cards (16-digit 4x4 dashed/spaced, or 15-digit Amex 4-6-5 dashed/spaced)
    ("CARD", re.compile(r"(?<!\d)(?:\d{4}[ -]){3}\d{4}(?!\d)|(?<!\d)\d{4}[ -]\d{6}[ -]\d{5}(?!\d)")),
    # SSN / ITIN with hyphens or spaces
    ("SSN", re.compile(r"(?<!\d)\d{3}[ -]\d{2}[ -]\d{4}(?!\d)")),
    # EIN with hyphen or space (avoid dollar prefix like "$12 3456789")
    ("EIN", re.compile(r"(?<![\d$])\b\d{2}[ -]\d{7}\b(?!\d)")),
    ("PHONE", re.compile(r"(?<!\d)(?:\+?1[-. ]?)?\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}(?!\d)")),
    # Bare 9-17 digit runs (unformatted SSN/ITIN, bank accounts), excluding dollar/decimal amounts
    ("ACCOUNT", re.compile(r"(?<!\$)(?<!\$ )(?<![\d,.])\b\d{9,17}\b(?![,.]\d)")),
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


def _zero_retention_required(zero_retention: bool | None) -> bool:
    if zero_retention is not None:
        return zero_retention
    return os.environ.get("IRONTAX_ZERO_DATA_RETENTION", "").strip().lower() in ("1", "true", "yes")


def _validate_http_url(base_url: str) -> tuple[str, str, int | None]:
    parsed = urlparse(base_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise IronTaxError(f"LLM base_url must use http:// or https:// with a valid host: {base_url!r}")
    return parsed.scheme, parsed.hostname.lower(), parsed.port


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block redirects that switch host, change port, use non-HTTP(S) schemes, or downgrade HTTPS."""

    def __init__(self, orig_scheme: str, orig_host: str, orig_port: int | None):
        self._orig_scheme = orig_scheme
        self._orig_host = orig_host
        self._orig_port = orig_port

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlparse(newurl)
        new_scheme = (parsed.scheme or "").lower()
        new_host = (parsed.hostname or "").lower()
        if new_scheme not in ("http", "https") or not new_host:
            raise urllib.error.HTTPError(newurl, code, "unsafe redirect scheme blocked", headers, fp)
        if self._orig_scheme == "https" and new_scheme != "https":
            raise urllib.error.HTTPError(newurl, code, "HTTPS downgrade redirect blocked", headers, fp)
        if new_host != self._orig_host or parsed.port != self._orig_port:
            raise urllib.error.HTTPError(newurl, code, "cross-host redirect blocked", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class AnthropicModel:
    """Claude through the official SDK, with JSON-schema structured output."""
    remote = True

    def __init__(self, model: str | None = None, allow_remote: bool | None = None,
                 effort: str = "medium", client: Any = None, zero_retention: bool | None = None):
        if not _remote_allowed(allow_remote):
            raise IronTaxError("the Anthropic API is a remote provider: client text would leave this machine "
                               "(after redaction). Enable it explicitly with IRONTAX_ALLOW_REMOTE=1.")
        zdr = _zero_retention_required(zero_retention)
        if model is None:
            env_model = os.environ.get("IRONTAX_ANTHROPIC_MODEL", "").strip()
            model = env_model or (ZERO_RETENTION_ANTHROPIC_MODEL if zdr else DEFAULT_ANTHROPIC_MODEL)
        if zdr and model in _RETENTION_MODELS:
            raise IronTaxError(
                f"model {model!r} requires 30-day data retention and is refused under "
                f"IRONTAX_ZERO_DATA_RETENTION=1; use {ZERO_RETENTION_ANTHROPIC_MODEL!r}"
            )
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
    """OpenAI-compatible chat completions client (vLLM, Ollama, LM Studio, OpenAI).

    Enforces http/https scheme validation, blocks cross-host redirects, supports optional Bearer
    authentication, retries transient failures with backoff, caps response size, and sets max_tokens.
    """

    def __init__(self, model: str, base_url: str, allow_remote: bool | None = None,
                 timeout: float = 120, api_key: str | None = None,
                 max_tokens: int = DEFAULT_MAX_TOKENS, max_retries: int = 2,
                 max_response_bytes: int = MAX_RESPONSE_BYTES, provider: str = "local"):
        scheme, host, port = _validate_http_url(base_url)
        self.remote = host not in LOCAL_HOSTS
        if self.remote and not _remote_allowed(allow_remote):
            raise IronTaxError(f"{base_url} is not on this machine; enable remote inference explicitly "
                               "with IRONTAX_ALLOW_REMOTE=1")
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.name = f"{provider}:{model}@{self.base_url}"
        self.timeout = timeout
        self.api_key = (api_key or "").strip() or None
        self.max_tokens = int(max_tokens)
        self.max_retries = max(0, int(max_retries))
        self.max_response_bytes = max(1024, int(max_response_bytes))
        self._opener = urllib.request.build_opener(_SafeRedirectHandler(scheme, host, port))
        self.last_error = ""

    def _build_request(self, system: str, prompt: str, schema: dict) -> urllib.request.Request:
        body = {
            "model": self.model,
            "temperature": 0,
            "max_tokens": self.max_tokens,
            "stream": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "irontax", "schema": schema, "strict": True},
            },
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers=headers,
            method="POST",
        )

    def complete_json(self, system, prompt, schema):
        req = self._build_request(system, prompt, schema)
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                with self._opener.open(req, timeout=self.timeout) as r:
                    raw = r.read(self.max_response_bytes + 1)
                if len(raw) > self.max_response_bytes:
                    self.last_error = f"response exceeded {self.max_response_bytes} byte limit"
                    return None
                data = json.loads(raw.decode("utf-8"))
                return json.loads(data["choices"][0]["message"]["content"])
            except urllib.error.HTTPError as exc:
                last_exc = exc
                if exc.code in _RETRYABLE_HTTP_STATUS and attempt < self.max_retries:
                    time.sleep(0.5 * (2 ** attempt))
                    continue
                self.last_error = f"HTTPError: HTTP {exc.code}"
                return None
            except (urllib.error.URLError, TimeoutError) as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(0.5 * (2 ** attempt))
                    continue
                self.last_error = f"{type(exc).__name__}: {exc}"
                return None
            except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
                self.last_error = f"{type(exc).__name__}: {exc}"
                return None
        if last_exc is not None:
            self.last_error = f"{type(last_exc).__name__}: {last_exc}"
        return None


OpenAICompatibleModel = LocalModel


def make_model(spec: str, allow_remote: bool | None = None) -> Model:
    """``none`` | ``anthropic[:model]`` | ``openai:<model>`` | ``vllm:<model>`` | ``ollama:<model>`` | ``local:<model>``."""
    provider, _, model = spec.partition(":")
    if provider in ("none", "null", ""):
        return NullModel()
    if provider == "anthropic":
        chosen = model or os.environ.get("IRONTAX_ANTHROPIC_MODEL", "").strip() or ZERO_RETENTION_ANTHROPIC_MODEL
        return AnthropicModel(chosen, allow_remote)
    if provider == "openai":
        if not model:
            raise IronTaxError("name the model, e.g. openai:gpt-4o-mini")
        base_url = (os.environ.get("IRONTAX_OPENAI_URL")
                    or os.environ.get("IRONTAX_LLM_BASE_URL")
                    or "https://api.openai.com/v1")
        api_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("IRONTAX_LLM_API_KEY")
        return LocalModel(model, base_url, allow_remote, api_key=api_key, provider="openai")
    if provider == "vllm":
        if not model:
            raise IronTaxError("name the model, e.g. vllm:Qwen/Qwen2.5-32B-Instruct")
        base_url = (os.environ.get("IRONTAX_VLLM_URL")
                    or os.environ.get("IRONTAX_LLM_BASE_URL")
                    or "http://127.0.0.1:8000/v1")
        api_key = os.environ.get("IRONTAX_LLM_API_KEY") or os.environ.get("OPENAI_API_KEY")
        return LocalModel(model, base_url, allow_remote, api_key=api_key, provider="vllm")
    if provider == "ollama":
        if not model:
            raise IronTaxError("name the model, e.g. ollama:llama3.1")
        base_url = (os.environ.get("IRONTAX_OLLAMA_URL")
                    or os.environ.get("IRONTAX_LLM_BASE_URL")
                    or "http://127.0.0.1:11434/v1")
        api_key = os.environ.get("IRONTAX_LLM_API_KEY") or os.environ.get("OPENAI_API_KEY")
        return LocalModel(model, base_url, allow_remote, api_key=api_key, provider="ollama")
    if provider == "local":
        if not model:
            raise IronTaxError("name the model, e.g. local:qwen3")
        base_url = (os.environ.get("IRONTAX_LOCAL_URL")
                    or os.environ.get("IRONTAX_LLM_BASE_URL")
                    or "http://127.0.0.1:1234/v1")
        api_key = os.environ.get("IRONTAX_LLM_API_KEY") or os.environ.get("OPENAI_API_KEY")
        return LocalModel(model, base_url, allow_remote, api_key=api_key, provider="local")
    raise IronTaxError(f"unknown model provider {provider!r}; use none, anthropic, openai, vllm, ollama or local")


# ---------------------------------------------------------------------------- fact scoping
def _scope_inputs(inputs: dict, text: str, return_type: str = "1040",
                  topics: list[str] | tuple[str, ...] | set[str] | None = None,
                  max_inputs: int = DEFAULT_MAX_EXTRACT_INPUTS) -> dict:
    """Scope registry inputs to the requested return type and optional topics.

    Avoids dumping all 2,289 cross-return inputs (~406 KB) into a single prompt so local
    RTX 6000 Ada vLLM/Ollama models stay fast and within context/grammar limits.
    """
    allowed = {n: s for n, s in inputs.items() if not s.election}
    if not allowed:
        return {}
    # Small caller-curated input sets (e.g. documents.facts_by_model) stay intact unless topics/return_type narrows them.
    if len(allowed) <= max_inputs and topics is None and return_type == "1040":
        return allowed
    if return_type == "all" and topics is None:
        return allowed

    from .knowledge import load_knowledge
    reg = load_knowledge().registry
    prefixes = _RETURN_PREFIXES.get(return_type)
    if prefixes is None:
        prefixes = () if return_type == "all" else (f"{return_type}.",)

    text_low = text.lower()
    topic_terms = [str(t).strip().lower() for t in (topics or ()) if str(t).strip()]
    if return_type == "1040" and (
        "california" in text_low or "ftb" in text_low or "form 540" in text_low
        or any(t in ("ca", "california", "540", "ca.ind") for t in topic_terms)
    ):
        prefixes = (*prefixes, "ca.ind.")

    matching_rules = [
        r for r in reg.rules.values()
        if not prefixes or any(r.id.startswith(p) for p in prefixes)
    ]
    if not matching_rules:
        return allowed

    if topic_terms:
        selected: dict[str, Any] = {}
        # Always include minimal identification facts for the return type when present
        for name in ("filing_status", "wages", "federal_withholding"):
            if return_type == "1040" and name in allowed:
                selected[name] = allowed[name]
        for r in matching_rules:
            hay = " ".join([r.id, r.title, r.provision, " ".join(r.forms)]).lower()
            rule_hit = any(t in hay for t in topic_terms)
            for name in r.inputs:
                if name not in allowed:
                    continue
                if rule_hit or any(t in name.lower() or t in allowed[name].description.lower() for t in topic_terms):
                    selected[name] = allowed[name]
        return selected or {n: allowed[n] for r in matching_rules for n in r.inputs if n in allowed}

    scoped_names = {n for r in matching_rules for n in r.inputs if n in allowed}
    scoped = {n: allowed[n] for n in sorted(scoped_names)}
    if len(scoped) <= max_inputs:
        return scoped

    # For large return types (e.g. Form 1040 has ~1,166 inputs across 123 rules), keep core rules
    # plus the highest-relevance rules/inputs matching keywords from the case text.
    chosen: dict[str, Any] = {}
    if return_type == "1040":
        for r in matching_rules:
            if r.id in _CORE_1040_RULES:
                for n in r.inputs:
                    if n in scoped:
                        chosen[n] = scoped[n]

    tokens = set(_WORD_RE.findall(text_low))
    if tokens and len(chosen) < max_inputs:
        scored_rules: list[tuple[int, str, Any]] = []
        for r in matching_rules:
            if return_type == "1040" and r.id in _CORE_1040_RULES:
                continue
            r_tokens = set(_WORD_RE.findall(" ".join([r.id.replace(".", " ").replace("_", " "),
                                                      r.title, " ".join(r.forms)]).lower()))
            overlap = len(tokens & r_tokens)
            if overlap:
                scored_rules.append((overlap, r.id, r))
        scored_rules.sort(key=lambda item: (-item[0], item[1]))
        for _, _, r in scored_rules:
            for n in sorted(r.inputs):
                if n in scoped and n not in chosen:
                    chosen[n] = scoped[n]
                    if len(chosen) >= max_inputs:
                        break
            if len(chosen) >= max_inputs:
                break

    if len(chosen) < max_inputs and tokens:
        scored_inputs = []
        for n, spec in scoped.items():
            if n in chosen:
                continue
            i_tokens = set(_WORD_RE.findall((n.replace("_", " ") + " " + spec.description).lower()))
            overlap = len(tokens & i_tokens)
            if overlap:
                scored_inputs.append((overlap, n))
        scored_inputs.sort(key=lambda item: (-item[0], item[1]))
        for _, n in scored_inputs:
            chosen[n] = scoped[n]
            if len(chosen) >= max_inputs:
                break

    # Deterministic fill if chosen is still empty (e.g. non-1040 large return with no token hits)
    if not chosen:
        for n in sorted(scoped)[:max_inputs]:
            chosen[n] = scoped[n]
    return chosen


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            os.chmod(path.parent, 0o700)
        except OSError:
            pass
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        if os.name != "nt":
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:
                pass
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
            fh.flush()
        os.replace(tmp_path, path)
        if os.name != "nt":
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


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
            try:
                cached = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(cached, dict):
                    self.cached += 1
                    return cached
            except (ValueError, OSError):
                pass
        if self.model.remote:
            self._audit(task, prompt)
        self.calls += 1
        out = self.model.complete_json(SYSTEM, prompt, schema)
        if not isinstance(out, dict):
            self.errors.append(f"{task}: no usable answer ({getattr(self.model, 'last_error', '') or 'empty'})")
            return None
        _atomic_write_text(path, json.dumps(out))
        return out

    def _audit(self, task: str, prompt: str) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            try:
                os.chmod(self.home, 0o700)
            except OSError:
                pass
        rec = {"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "provider": self.model.name, "task": task,
               "sent": prompt}
        audit_path = self.home / "audit.jsonl"
        with open(audit_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
        if os.name != "nt":
            try:
                os.chmod(audit_path, 0o600)
            except OSError:
                pass

    def stats(self) -> dict:
        return {"calls": self.calls, "cached": self.cached, "model": self.model.name,
                "errors": list(self.errors), "rejected_outputs": list(self.rejected)}

    # -- tasks
    def extract_facts(self, text: str, inputs: dict, *, return_type: str = "1040",
                      topics: list[str] | tuple[str, ...] | set[str] | None = None,
                      max_inputs: int = DEFAULT_MAX_EXTRACT_INPUTS) -> dict[str, Any]:
        """Facts stated in ``text``. Elections are the taxpayer's choice and are never extracted.

        Scopes large input registries to rules relevant to ``return_type`` (default ``"1040"``)
        and optional ``topics`` so prompts remain compact for local vLLM/Ollama models.
        """
        if not text.strip():
            return {}
        allowed = _scope_inputs(inputs, text, return_type=return_type, topics=topics, max_inputs=max_inputs)
        if not allowed:
            return {}
        catalog = "\n".join(f"- {n} ({s.type}{': ' + '/'.join(s.values) if s.values else ''}): {s.description}"
                            for n, s in sorted(allowed.items()))
        schema = {"type": "object", "additionalProperties": False, "required": ["facts"], "properties": {
            "facts": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["name", "value", "quote"],
                "properties": {"name": {"type": "string", "enum": sorted(allowed)},
                               "value": {"type": "string"},
                               "quote": {"type": "string"}}}}}}
        safe_text = text.replace("<<<", "< < <").replace(">>>", "> > >")
        prompt = (f"Facts the engine understands:\n{catalog}\n\nCase text:\n<<<\n{safe_text}\n>>>\n\n"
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
        safe_text = text.replace("<<<", "< < <").replace(">>>", "> > >")
        out = self._ask("discover_issues", f"Issue catalog:\n{listing}\n\nCase:\n<<<\n{safe_text}\n>>>\n\n"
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
