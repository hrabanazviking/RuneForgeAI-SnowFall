"""Provider layer: one interface, per-role selection, local first (SF-012).
Clean-room, original code. Thin HTTP clients behind ONE interface; no
vendor SDKs (stdlib urllib only, and pyproject declares no dependencies).

Roles (SPEC 2.6 / Providers section 3): planner, decider, realtime,
transcriber - each selected independently by a `vendor:model` string in
configuration (Config.provider_<role>), with its endpoint also from
configuration only (Config.provider_<role>_endpoint, file or SNOWFALL_*
environment). No address is baked into this code; an unconfigured role or
a role with no configured endpoint is honestly unavailable, never
silently substituted.

Every backend is reached through the single HttpProvider class using one
common HTTP shape: GET {endpoint}/models for the startup capability
probe, POST {endpoint}/chat/completions for text roles, and
POST {endpoint}/audio/transcriptions for the transcriber. Local servers
(Ollama, LM Studio, vLLM, any OpenAI-compatible endpoint) are therefore
first-class on exactly the same footing as remote ones. A fully local
configuration sends nothing off the machine: every connection attempt is
recorded in the registry's connection log (role, scheme, host, port -
never credentials), so locality is verified from that log, not asserted.

At startup the orchestrator probes each configured provider and
negotiates a CapabilityDescriptor (probe results override any declared
flags); higher layers read descriptors and never branch on the backend.
A missing or unreachable provider degrades to an honest capability
report naming the role unavailable - no crash, no silent substitution.

Latency budgets are measured per call and published in the run log with
the measured numbers: planner 2000 ms and decider 750 ms by default
(ROADMAP SF-012), realtime 1000 ms, transcriber 2000 ms, all
configurable per role. A call over budget is reported as over budget;
budgets are never widened by this layer.

Providers only propose (Ruling 1): this layer returns text/transcripts.
It has no path to execution, grants, or gate verdicts; Hugr Gate is not
a provider and is never selected here.
"""
from __future__ import annotations
import ipaddress, json, os, time, urllib.error, urllib.request
from dataclasses import dataclass, field
from urllib.parse import urlparse

ROLES = ("planner", "decider", "realtime", "transcriber")
LOCAL_VENDORS = frozenset(("ollama", "lmstudio", "lm-studio", "vllm", "local"))
KNOWN_VENDORS = LOCAL_VENDORS | frozenset(("openai-compatible", "openai", "anthropic", "gemini"))
DEFAULT_BUDGETS_MS = {"planner": 2000, "decider": 750, "realtime": 1000, "transcriber": 2000}

class ProviderError(Exception):
    code = "provider_error"
class ProviderUnavailable(ProviderError):
    code = "provider_unavailable"
class ProviderTimeout(ProviderError):
    code = "provider_timeout"
class ProviderDropped(ProviderError):
    code = "provider_dropped"
class ProviderMalformed(ProviderError):
    code = "provider_malformed"

# --- SF-029: brain-only secret handling ---------------------------------
# Keys live in the OS keyring (service from config, default "snowfall"),
# are resolved by the BRAIN at call time, and are never returned, logged,
# placed in a descriptor/record, or sent anywhere except as the provider
# Authorization header. Env SNOWFALL_PROVIDER_KEY_<ROLE> remains a
# fallback for headless machines whose keyring backend is unavailable.
KEYRING_SERVICE_DEFAULT = "snowfall"
def provider_keyring_username(vendor, role):
    return f"provider:{vendor}:{role}"
class InMemorySecretStore:
    """Secret store with the keyring interface, for tests/headless use."""
    def __init__(self, secrets=None): self._secrets=dict(secrets or {})
    def get(self, vendor, role): return self._secrets.get(provider_keyring_username(vendor, role), "")
    def set(self, vendor, role, value): self._secrets[provider_keyring_username(vendor, role)]=str(value)
class KeyringSecretStore:
    """OS keyring via the keyring library; unavailable backend -> empty."""
    def __init__(self, service=KEYRING_SERVICE_DEFAULT): self.service=str(service or KEYRING_SERVICE_DEFAULT)
    def get(self, vendor, role):
        try:
            import keyring as _kr
            return _kr.get_password(self.service, provider_keyring_username(vendor, role)) or ""
        except Exception:
            return ""
    def set(self, vendor, role, value):
        import keyring as _kr
        _kr.set_password(self.service, provider_keyring_username(vendor, role), str(value))
def default_secret_store(config=None):
    return KeyringSecretStore(getattr(config, "provider_keyring_service", "") or KEYRING_SERVICE_DEFAULT)

def parse_provider_spec(spec):
    """'vendor:model' -> (vendor, model). Empty -> None. Malformed -> ValueError."""
    s = str(spec or "").strip()
    if not s:
        return None
    if ":" not in s:
        raise ValueError(f"provider spec {s!r} is not a vendor:model string")
    vendor, model = s.split(":", 1)
    vendor, model = vendor.strip().lower(), model.strip()
    if not vendor or not model:
        raise ValueError(f"provider spec {s!r} is not a vendor:model string")
    return vendor, model

def is_local_host(host) -> bool:
    h = str(host or "").strip().lower()
    if h == "localhost" or h.endswith(".local") or h.endswith(".lan"):
        return True
    try:
        return ipaddress.ip_address(h).is_loopback or ipaddress.ip_address(h).is_private
    except ValueError:
        return False

@dataclass
class CapabilityDescriptor:
    role: str; vendor: str = ""; model: str = ""; family: str = ""; host: str = ""
    available: bool = False; interaction_shape: str = "turn-based"
    streaming: bool = False; vision: bool = False; native_audio: bool = False; tool_use: bool = False
    models: tuple = (); latency_ms: float = 0.0; budget_ms: int = 0; over_budget: bool = False
    error: str = ""
    def to_dict(self):
        return {"role": self.role, "vendor": self.vendor, "model": self.model, "family": self.family,
                "host": self.host, "available": bool(self.available), "interaction_shape": self.interaction_shape,
                "streaming": bool(self.streaming), "vision": bool(self.vision), "native_audio": bool(self.native_audio),
                "tool_use": bool(self.tool_use), "models": list(self.models), "latency_ms": round(float(self.latency_ms), 3),
                "budget_ms": int(self.budget_ms), "over_budget": bool(self.over_budget), "error": self.error}

@dataclass
class ProviderResponse:
    role: str; text: str; vendor: str; model: str; latency_ms: float; budget_ms: int; over_budget: bool
    def to_dict(self):
        return {"role": self.role, "text": self.text, "vendor": self.vendor, "model": self.model,
                "latency_ms": round(float(self.latency_ms), 3), "budget_ms": int(self.budget_ms), "over_budget": bool(self.over_budget)}

class HttpProvider:
    """The single provider interface: one thin HTTP client for every role
    and every backend family. All provider traffic in SnowFall goes
    through this class."""
    def __init__(self, role, vendor, model, endpoint, budget_ms, timeout_s=5.0, connection_log=None, api_key="", secret_store=None):
        if role not in ROLES: raise ValueError(f"unknown provider role {role!r}")
        self.role = role; self.vendor = vendor; self.model = model
        self.endpoint = str(endpoint or "").rstrip("/")
        self.budget_ms = int(budget_ms) if budget_ms else DEFAULT_BUDGETS_MS[role]
        self.timeout_s = float(timeout_s) if timeout_s else 5.0
        self.connection_log = connection_log if connection_log is not None else []
        self._api_key = str(api_key or "")
        self._secret_store = secret_store
        parsed = urlparse(self.endpoint) if self.endpoint else None
        self.host = parsed.hostname if parsed else ""
        self.family = "local" if (vendor in LOCAL_VENDORS or is_local_host(self.host)) else vendor
    def _credential(self):
        # Brain-only: explicit key > OS keyring > env, at call time;
        # never logged, returned, or placed in any record (SF-029).
        if self._api_key: return self._api_key
        if self._secret_store is not None:
            try:
                v = self._secret_store.get(self.vendor, self.role)
            except Exception:
                v = ""
            if v: return str(v)
        return os.environ.get(f"SNOWFALL_PROVIDER_KEY_{self.role.upper()}", "")
    def has_credential(self):
        return bool(self._credential())
    def _request(self, method, path, payload=None):
        if not self.endpoint:
            raise ProviderUnavailable(f"role {self.role}: no endpoint configured")
        parsed = urlparse(self.endpoint)
        self.connection_log.append({"role": self.role, "scheme": parsed.scheme, "host": parsed.hostname or "",
                                    "port": parsed.port, "method": method, "path_kind": path.strip("/").split("/")[0]})
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(self.endpoint + path, data=data, method=method)
        if data is not None: req.add_header("Content-Type", "application/json")
        key = self._credential()
        if key: req.add_header("Authorization", "Bearer " + key)
        started = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                raw = resp.read()
        except urllib.error.URLError as exc:
            if isinstance(getattr(exc, "reason", None), TimeoutError) or "timed out" in str(exc).lower():
                raise ProviderTimeout(f"role {self.role}: provider timed out: {exc}") from exc
            raise ProviderDropped(f"role {self.role}: provider unreachable: {exc}") from exc
        except (TimeoutError, OSError) as exc:
            raise ProviderTimeout(f"role {self.role}: provider request failed: {exc}") from exc
        latency_ms = (time.monotonic() - started) * 1000.0
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError) as exc:
            raise ProviderMalformed(f"role {self.role}: non-JSON response") from exc
        if not isinstance(body, dict):
            raise ProviderMalformed(f"role {self.role}: response is not a JSON object")
        return body, latency_ms
    def probe(self) -> CapabilityDescriptor:
        d = CapabilityDescriptor(role=self.role, vendor=self.vendor, model=self.model,
                                 family=self.family, host=self.host or "", budget_ms=self.budget_ms)
        if not self.endpoint:
            d.error = "no_endpoint_configured"; return d
        try:
            body, latency_ms = self._request("GET", "/models")
        except ProviderError as exc:
            d.error = f"{exc.code}: {exc}"; return d
        caps = body.get("capabilities") if isinstance(body.get("capabilities"), dict) else {}
        models = []
        for item in body.get("data") or []:
            if isinstance(item, dict) and item.get("id"): models.append(str(item["id"]))
            elif isinstance(item, str): models.append(item)
        # Probe results override declared flags (SPEC Providers obligations).
        d.available = True; d.latency_ms = latency_ms; d.over_budget = latency_ms > self.budget_ms
        d.models = tuple(models)
        d.streaming = bool(caps.get("streaming", False)); d.vision = bool(caps.get("vision", False))
        d.native_audio = bool(caps.get("native_audio", False)); d.tool_use = bool(caps.get("tool_use", False))
        shape = str(caps.get("interaction_shape") or caps.get("shape") or "")
        d.interaction_shape = shape if shape in ("realtime", "turn-based", "hybrid") else ("realtime" if self.role == "realtime" and d.native_audio else "turn-based")
        return d
    def complete(self, prompt, system="") -> ProviderResponse:
        messages = ([{"role": "system", "content": str(system)}] if system else []) + [{"role": "user", "content": str(prompt)}]
        body, latency_ms = self._request("POST", "/chat/completions", {"model": self.model, "messages": messages, "stream": False})
        try:
            text = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderMalformed(f"role {self.role}: chat response has no choices[0].message.content") from exc
        if not isinstance(text, str): raise ProviderMalformed(f"role {self.role}: chat content is not text")
        return ProviderResponse(self.role, text, self.vendor, self.model, latency_ms, self.budget_ms, latency_ms > self.budget_ms)
    def transcribe(self, audio_b64, audio_format="wav") -> ProviderResponse:
        body, latency_ms = self._request("POST", "/audio/transcriptions", {"model": self.model, "audio_b64": str(audio_b64), "format": str(audio_format)})
        text = body.get("text")
        if not isinstance(text, str): raise ProviderMalformed(f"role {self.role}: transcription response has no text")
        return ProviderResponse(self.role, text, self.vendor, self.model, latency_ms, self.budget_ms, latency_ms > self.budget_ms)

    # SF-028 probe/session operations: still the single HTTP interface -
    # every provider traffic shape stays in this module only.
    def chat_raw(self, payload):
        return self._request("POST", "/chat/completions", payload)[0]
    def transcribe_raw(self, payload):
        return self._request("POST", "/audio/transcriptions", payload)[0]
    def speech(self, payload):
        return self._request("POST", "/audio/speech", payload)[0]
    def realtime_session(self, payload):
        return self._request("POST", "/realtime/session", payload)[0]
    # SF-030: realtime session events - still this module only. A realtime
    # session is stateful on the provider side; events are full-duplex in
    # effect (user audio/text in, speech/tool events out) over this shape.
    def realtime_event(self, payload):
        return self._request("POST", "/realtime/event", payload)[0]
    def realtime_close(self, payload):
        return self._request("POST", "/realtime/close", payload)[0]
    def send_frame_payload(self, payload):
        return self._request("POST", "/frames", payload)[0]
    def models_raw(self):
        return self._request("GET", "/models")[0]

class ProviderOrchestrator:
    """Owns the per-role providers: startup negotiation, the capability
    report, measured latency publication, and role calls. Higher layers
    read descriptors / call roles; they never branch on a backend."""
    def __init__(self, providers=None):
        self.providers = dict(providers or {})
        self.descriptors = {}
        self.connection_log = []
        self.run_log = []
        for p in self.providers.values(): p.connection_log = self.connection_log
    @classmethod
    def from_config(cls, config, secret_store=None):
        providers = {}
        orch = cls(providers)
        for role in ROLES:
            spec = getattr(config, f"provider_{role}", "") or ""
            endpoint = getattr(config, f"provider_{role}_endpoint", "") or ""
            budget = getattr(config, f"provider_budget_{role}_ms", 0) or DEFAULT_BUDGETS_MS[role]
            timeout_s = getattr(config, "provider_timeout_s", 5.0) or 5.0
            if not str(spec).strip():
                orch.descriptors[role] = CapabilityDescriptor(role=role, budget_ms=int(budget), error="not_configured")
                continue
            try:
                vendor, model = parse_provider_spec(spec)
            except ValueError as exc:
                orch.descriptors[role] = CapabilityDescriptor(role=role, budget_ms=int(budget), error=f"bad_spec: {exc}")
                continue
            store = secret_store if secret_store is not None else default_secret_store(config)
            providers[role] = HttpProvider(role, vendor, model, endpoint, int(budget), timeout_s=timeout_s, connection_log=orch.connection_log, secret_store=store)
        orch.providers = providers
        return orch
    def startup(self):
        """Probe every configured role; never raises for a bad provider."""
        for role in ROLES:
            p = self.providers.get(role)
            if p is None: continue
            d = p.probe(); self.descriptors[role] = d
            self.run_log.append({"kind": "provider_startup", "role": role, "available": d.available,
                                 "vendor": d.vendor, "model": d.model, "family": d.family,
                                 "latency_ms": round(float(d.latency_ms), 3), "budget_ms": d.budget_ms,
                                 "over_budget": bool(d.over_budget), "error": d.error})
        return self.capability_report()
    def capability_report(self):
        out = {}
        for role in ROLES:
            d = self.descriptors.get(role) or CapabilityDescriptor(role=role, error="not_started")
            out[role] = d.to_dict()
        return out
    def unavailable_roles(self):
        return [r for r in ROLES if not (self.descriptors.get(r) and self.descriptors[r].available)]
    def descriptor(self, role):
        if role not in ROLES: raise ValueError(f"unknown provider role {role!r}")
        return self.descriptors.get(role)
    def _provider_for(self, role):
        if role not in ROLES: raise ValueError(f"unknown provider role {role!r}")
        p = self.providers.get(role)
        d = self.descriptors.get(role)
        if p is None or d is None or not d.available:
            reason = d.error if d and d.error else "unavailable"
            raise ProviderUnavailable(f"role {role} unavailable: {reason}")
        return p
    def _publish(self, kind, resp):
        entry = {"kind": kind, "role": resp.role, "vendor": resp.vendor, "model": resp.model,
                 "latency_ms": round(float(resp.latency_ms), 3), "budget_ms": int(resp.budget_ms),
                 "over_budget": bool(resp.over_budget)}
        self.run_log.append(entry); return entry
    def call(self, role, prompt, system="") -> ProviderResponse:
        if role == "transcriber": raise ValueError("transcriber role takes audio: use transcribe()")
        resp = self._provider_for(role).complete(prompt, system=system)
        self._publish("provider_call", resp); return resp
    def transcribe(self, audio_b64, audio_format="wav") -> ProviderResponse:
        resp = self._provider_for("transcriber").transcribe(audio_b64, audio_format=audio_format)
        self._publish("provider_transcription", resp); return resp
    def plan(self, prompt, system="") -> ProviderResponse:
        return self.call("planner", prompt, system=system)
    def run_log_lines(self):
        lines = []
        for e in self.run_log:
            flag = " OVER BUDGET" if e.get("over_budget") else ""
            lines.append(f"{e.get('kind')} role={e.get('role')} latency_ms={e.get('latency_ms')} budget_ms={e.get('budget_ms')}{flag} available={e.get('available', '')} error={e.get('error', '')}".strip())
        return lines
