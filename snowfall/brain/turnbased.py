"""Turn-based provider adapters: local first, then cloud (SF-029).
Clean-room, original code. Extends SF-012/SF-028, never duplicates them:
this module contains NO HTTP traffic shapes - every request goes through
snowfall.brain.providers.HttpProvider (the SF-012 single-interface
invariant), and capability truth comes from the SF-028 conformance
probe / negotiation layer.

Adapters:
 - LocalOpenAICompatibleAdapter: ONE adapter for every local
   OpenAI-compatible server family - Ollama, LM Studio, vLLM and
   llama.cpp-style servers are first-class citizens, distinguished only
   by their vendor:model config string and endpoint (config/env only).
 - CloudTurnBasedAdapter: the same turn-based contract for cloud
   vendors (openai / anthropic / gemini / openai-compatible cloud).
Both expose the identical turn-based surface: probe(), plan(), decide(),
transcribe() (role-checked), descriptor(), negotiated_descriptor().
Planner, Decider and Transcriber are selected INDEPENDENTLY per role by
vendor:model strings in config (SF-012 Config.provider_<role>).

Keys (SF-029): resolved by the brain only, from the OS keyring through
the SF-012 credential path (providers.KeyringSecretStore / injected
store). Adapters never see, return, log, or forward a key; nothing in
any descriptor, run record, run-log line, or WebSocket-bound report
built here carries key material or frame image data. Providers only
propose (Ruling 1): adapters return text; execution happens only when
the caller feeds plan lines through the SF-013 PlannerLoop with the
SF-009 gate bound - run_fixture_task() does exactly that and refuses
to run without a gatekeeper. Transcription uses the SF-012 transcriber
role only - no new STT stack (SF-024 families still govern the local
pipeline via validate_transcriber_stack when a stack is configured).
"""
from __future__ import annotations
import statistics, time
from dataclasses import dataclass, field
from snowfall.brain.providers import (DEFAULT_BUDGETS_MS, HttpProvider,
    ProviderOrchestrator, ProviderUnavailable, ROLES, is_local_host,
    parse_provider_spec)

LOCAL_VENDOR_PROFILES = {
    "ollama": {"family": "local", "server": "Ollama"},
    "lmstudio": {"family": "local", "server": "LM Studio"},
    "lm-studio": {"family": "local", "server": "LM Studio"},
    "vllm": {"family": "local", "server": "vLLM"},
    "llamacpp": {"family": "local", "server": "llama.cpp"},
    "llama.cpp": {"family": "local", "server": "llama.cpp"},
    "llama-cpp": {"family": "local", "server": "llama.cpp"},
    "local": {"family": "local", "server": "local OpenAI-compatible"},
}
CLOUD_VENDORS = frozenset(("openai", "anthropic", "gemini", "openrouter", "openai-compatible"))
TURN_BASED_SHAPE = "turn-based"
BUDGETS_MS = {"planner": 2000, "decider": 750}

def classify_provider(vendor, host=""):
    """-> 'local' | 'cloud'. Local vendor profiles are local; a loopback/
    private/localhost endpoint is local regardless of vendor label."""
    v = str(vendor or "").strip().lower()
    if v in LOCAL_VENDOR_PROFILES: return "local"
    if v in CLOUD_VENDORS and v != "openai-compatible": return "cloud"
    if is_local_host(host): return "local"
    return "cloud"

def percentile(values, pct):
    vals = sorted(float(v) for v in values)
    if not vals: return 0.0
    if len(vals) == 1: return vals[0]
    rank = (pct / 100.0) * (len(vals) - 1)
    lo = int(rank); hi = min(lo + 1, len(vals) - 1)
    return vals[lo] + (vals[hi] - vals[lo]) * (rank - lo)

class TurnBasedAdapter:
    """One turn-based adapter over one SF-012 HttpProvider (one role)."""
    kind = "turn-based"
    def __init__(self, provider, descriptor=None):
        self.provider = provider
        self.role = provider.role; self.vendor = provider.vendor; self.model = provider.model
        self._descriptor = descriptor
        self.negotiated = None
        self.call_latencies = []  # list of (kind, latency_ms)
    @property
    def provider_class(self):
        return classify_provider(self.vendor, self.provider.host)
    @property
    def server_profile(self):
        prof = LOCAL_VENDOR_PROFILES.get(self.vendor)
        return prof["server"] if prof else self.vendor
    def probe(self):
        self._descriptor = self.provider.probe()
        return self._descriptor
    def descriptor(self):
        if self._descriptor is None: self.probe()
        return self._descriptor
    def negotiate(self, requirement=None):
        """SF-028 compatibility: negotiate through the SF-028 layer."""
        from snowfall.brain.negotiation import Requirement, negotiate
        sess = negotiate(self.provider, requirement or Requirement())
        self.negotiated = sess.descriptor
        return sess
    def _require_role(self, *roles):
        if self.role not in roles: raise ValueError(f"adapter role {self.role} cannot serve {roles}")
    def _call(self, kind, fn):
        d = self.descriptor()
        if not d.available: raise ProviderUnavailable(f"role {self.role} unavailable: {d.error}")
        resp = fn()
        self.call_latencies.append((kind, float(resp.latency_ms)))
        return resp
    def plan(self, prompt, system=""):
        self._require_role("planner", "realtime")
        return self._call("planner", lambda: self.provider.complete(prompt, system=system))
    def decide(self, prompt, system=""):
        self._require_role("decider")
        return self._call("decider", lambda: self.provider.complete(prompt, system=system))
    def complete(self, prompt, system=""):
        return self._call(self.role, lambda: self.provider.complete(prompt, system=system))
    def transcribe(self, audio_b64, audio_format="wav"):
        self._require_role("transcriber")
        return self._call("transcriber", lambda: self.provider.transcribe(audio_b64, audio_format=audio_format))
    def to_dict(self):
        d = self.descriptor()
        return {"role": self.role, "vendor": self.vendor, "model": self.model,
                "provider_class": self.provider_class, "server_profile": self.server_profile,
                "interaction_shape": TURN_BASED_SHAPE, "available": bool(d.available),
                "family": d.family, "host": d.host, "budget_ms": int(d.budget_ms),
                "has_credential": bool(self.provider.has_credential())}

class LocalOpenAICompatibleAdapter(TurnBasedAdapter):
    kind = "local-openai-compatible"
    def __init__(self, provider, descriptor=None):
        super().__init__(provider, descriptor)
        if self.provider_class != "local":
            raise ValueError(f"local adapter refuses non-local provider {self.vendor}@{self.provider.host}")

class CloudTurnBasedAdapter(TurnBasedAdapter):
    kind = "cloud-turn-based"

def adapter_for(provider, descriptor=None):
    if classify_provider(provider.vendor, provider.host) == "local":
        return LocalOpenAICompatibleAdapter(provider, descriptor)
    return CloudTurnBasedAdapter(provider, descriptor)

@dataclass
class LatencyReport:
    role: str; vendor: str; model: str; provider_class: str; n: int
    p50_ms: float; p95_ms: float; budget_ms: int; meets_budget: bool
    samples_ms: list = field(default_factory=list)
    def to_dict(self):
        return {"role": self.role, "vendor": self.vendor, "model": self.model,
                "provider_class": self.provider_class, "n": self.n,
                "p50_ms": round(float(self.p50_ms), 3), "p95_ms": round(float(self.p95_ms), 3),
                "budget_ms": int(self.budget_ms), "meets_budget": bool(self.meets_budget),
                "verdict": "within budget" if self.meets_budget else "MISSES BUDGET"}
    def line(self):
        return (f"latency role={self.role} vendor={self.vendor} model={self.model} "
                f"n={self.n} p50_ms={self.p50_ms:.1f} p95_ms={self.p95_ms:.1f} "
                f"budget_ms={self.budget_ms} {'WITHIN BUDGET' if self.meets_budget else 'MISSES BUDGET'}")

def latency_battery(adapter, prompts, repeats=1):
    """Measure real round-trips for the adapter's role; honest verdict."""
    prompts = list(prompts) or ["latency probe"]
    samples = []
    for _ in range(max(1, int(repeats))):
        for prompt in prompts:
            if adapter.role == "decider": resp = adapter.decide(prompt)
            elif adapter.role == "transcriber": resp = adapter.transcribe("UklGRg==")
            else: resp = adapter.plan(prompt)
            samples.append(float(resp.latency_ms))
    budget = int(adapter.descriptor().budget_ms or BUDGETS_MS.get(adapter.role, 2000))
    p50 = percentile(samples, 50); p95 = percentile(samples, 95)
    return LatencyReport(adapter.role, adapter.vendor, adapter.model, adapter.provider_class,
                         len(samples), p50, p95, budget, bool(p95 <= budget), samples)

@dataclass
class TurnBasedRunRecord:
    """Comparable field-for-field across providers: identical keys and
    step/verdict shapes; only vendor/model/class/latency values differ."""
    task_id: str; intent: str; status: str
    planner: dict; decider: dict
    plan_lines: list; steps: list; decider_text: str
    planner_latency_ms: float; decider_latency_ms: float
    def to_dict(self):
        return {"task_id": self.task_id, "intent": self.intent, "status": self.status,
                "planner": dict(self.planner), "decider": dict(self.decider),
                "plan_lines": list(self.plan_lines),
                "steps": [dict(s) for s in self.steps], "decider_text": self.decider_text,
                "planner_latency_ms": round(float(self.planner_latency_ms), 3),
                "decider_latency_ms": round(float(self.decider_latency_ms), 3)}
    @staticmethod
    def comparable_shape(record_dict):
        def shape(v):
            if isinstance(v, dict): return {k: shape(x) for k, x in sorted(v.items())}
            if isinstance(v, list): return [shape(x) for x in v]
            return type(v).__name__
        return shape(record_dict)

class TurnBasedRegistry:
    """Per-role turn-based adapters built from config (SF-012 path)."""
    def __init__(self, orchestrator, adapters):
        self.orchestrator = orchestrator; self.adapters = adapters
        self.run_log = orchestrator.run_log
    @classmethod
    def from_config(cls, config, secret_store=None):
        orch = ProviderOrchestrator.from_config(config, secret_store=secret_store)
        adapters = {}
        reg = cls(orch, adapters)
        for role, provider in orch.providers.items():
            adapters[role] = adapter_for(provider)
        return reg
    def startup(self):
        self.orchestrator.startup()
        for role, adapter in self.adapters.items():
            d = self.orchestrator.descriptor(role)
            if d is not None: adapter._descriptor = d
        return self.capability_report()
    def capability_report(self):
        out = {}
        for role in ROLES:
            a = self.adapters.get(role)
            out[role] = a.to_dict() if a is not None else {"role": role, "available": False, "interaction_shape": TURN_BASED_SHAPE, "error": "not_configured"}
        return out
    def adapter(self, role):
        a = self.adapters.get(role)
        if a is None: raise ProviderUnavailable(f"role {role} not configured")
        return a
    def websocket_report(self):
        """What may cross the WebSocket to the client: capability/record
        data only - never keys, never frame images (SF-029 hygiene)."""
        return {"kind": "provider_capabilities", "providers": self.capability_report()}
    def run_log_lines(self):
        return self.orchestrator.run_log_lines()

def run_fixture_task(registry, task_id, intent, dispatcher, gatekeeper, config=None):
    """One fixture task end to end: planner proposes plan lines, decider
    answers, and the lines execute ONLY through SF-013 PlannerLoop with
    the SF-009 gatekeeper bound. No gatekeeper -> refusal (no ungated
    execution path exists in this layer)."""
    if gatekeeper is None: raise ValueError("run_fixture_task requires a gatekeeper: execution only through the SF-013/SF-009 gate path")
    from snowfall.protocol.core import Journal
    from snowfall.brain.planner import PlannerLoop
    planner_a = registry.adapter("planner"); decider_a = registry.adapter("decider")
    presp = planner_a.plan(intent)
    plan_lines = [ln.strip() for ln in str(presp.text).splitlines() if ln.strip()]
    dresp = decider_a.decide(f"decide: {intent}")
    loop = PlannerLoop(dispatcher, gatekeeper=gatekeeper, config=config, journal=Journal())
    loop.feed_frame_event(7, geometry_version=1, ts_s=time.monotonic())
    plan = loop.new_plan(intent_text=intent, task_id=task_id)
    loop.feed_lines(plan.plan_id, plan_lines)
    steps = [s.to_record() for s in plan.steps]
    status = "completed" if steps and all(s["status"] == "dispatched" for s in steps) else "incomplete"
    return TurnBasedRunRecord(task_id=task_id, intent=intent, status=status,
        planner={"vendor": planner_a.vendor, "model": planner_a.model, "provider_class": planner_a.provider_class, "interaction_shape": TURN_BASED_SHAPE},
        decider={"vendor": decider_a.vendor, "model": decider_a.model, "provider_class": decider_a.provider_class, "interaction_shape": TURN_BASED_SHAPE},
        plan_lines=plan_lines, steps=steps, decider_text=str(dresp.text),
        planner_latency_ms=float(presp.latency_ms), decider_latency_ms=float(dresp.latency_ms))

def find_hygiene_violations(texts, secrets):
    """Grep helper for the key-hygiene battery: returns violations found
    in any text - secret values, key-material markers, frame images."""
    violations = []
    for i, text in enumerate(texts):
        t = str(text)
        for secret in secrets:
            if secret and secret in t: violations.append(f"text[{i}]: secret value present")
        for marker in ("Bearer ", "frame_b64", "data:image", "audio_b64"):
            if marker in t: violations.append(f"text[{i}]: marker {marker!r} present")
    return violations
