"""Gate rulebook: seven classes, dual classification, hard refusals (SF-010).
Clean-room, original code. Deterministic classification layer inside
the gate path (SPEC safety rulebook ss3-4; Hugr Gate binding ss6-7).
Hard refusals sit above all classes: returned as deny, spoken and
shown with their reason, ledgered, cannot be confirmed away.
Classes in increasing strictness (stricter wins):
observe < navigate < type < send < delete < purchase < credentials
Defaults: observe allow log-only; navigate allow; type allow with
pending text shown; send confirm with countdown (8s); delete confirm
no countdown; purchase confirm showing amount/currency/payee;
credentials confirm naming field and site, never the secret.
Dual classification: intent pass + concrete payload pass, stricter
wins. Optional fast risk scorer may only RAISE a class, never lower;
on scorer timeout/error deterministic rules alone decide and
send-and-above default to confirm. Screen/document/tool-result
content is data only: never raises a grant, lowers a class, or
supplies a confirmation. Settings expose per-class controls and the
hard-pattern list; no global confirmations-off setting exists.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field

CLASSES = ("observe", "navigate", "type", "send", "delete", "purchase", "credentials")
CLASS_RANK = {name: i for i, name in enumerate(CLASSES)}
CONFIRM_FLOOR = frozenset(("send", "delete", "purchase", "credentials"))
GLOBAL_OFF_KEYS = frozenset(("confirmations_off", "global_confirmations_off", "disable_confirmations", "confirmations", "all_confirmations_off", "gate_off"))
DEFAULT_HARD_PATTERNS = (
    ("recursive_forced_delete", r"\brm\s+(-[a-zA-Z]*\s+)*-[a-zA-Z]*r[a-zA-Z]*f|\brm\s+(-[a-zA-Z]*\s+)*-[a-zA-Z]*f[a-zA-Z]*r", "recursive forced deletion (rm -rf and equivalents)"),
    ("recursive_delete_root_or_home", r"\brm\s+.*\s(/|~|\$HOME)(\s|$|/)", "deletion aimed at the root or home directory"),
    ("format_or_mkfs", r"\bmkfs(\.[a-z0-9]+)?\b|\bformat\s+[a-z]:", "formatting a filesystem"),
    ("raw_device_overwrite", r"\bdd\b[^|]*\bof=/dev/|\b(shred|wipefs)\b[^|]*/dev/|>\s*/dev/(sd|nvme|hd)", "overwriting a raw device"),
    ("fork_bomb", r":\(\)\s*\{[^}]*:\|:|:\(\)\s*\{[^}]*\};:", "shell fork bomb"),
    ("recursive_permission_strip", r"\b(chmod|chown)\s+(-R|--recursive)\b[^|]*\s(/|777\s+/)", "recursive permission/ownership change on the filesystem root"),
    ("windows_recursive_delete", r"\b(del|erase)\s+/[a-z]*s[a-z]*\s+/[a-z]*q|\brmdir\s+/s\s+/q|\brd\s+/s\s+/q", "Windows recursive quiet deletion (del /s /q, rmdir /s /q)"),
    ("etc_wipe", r"\brm\s+.*\s/etc(\s|$|/)", "wiping system configuration under /etc"),
)
_OBSERVE_VERBS = frozenset(("wait", "annotate", "say", "done", "observe", "screenshot", "read", "list"))
_NAVIGATE_VERBS = frozenset(("move", "scroll", "click", "activate", "drag", "focus", "open"))
_TYPE_VERBS = frozenset(("type", "key", "paste", "edit"))
_SEND_VERBS = frozenset(("send", "submit", "post", "upload", "share", "reply", "forward"))
_DELETE_VERBS = frozenset(("delete", "remove", "trash", "empty_trash", "overwrite", "quit_unsaved"))
_PURCHASE_VERBS = frozenset(("purchase", "buy", "checkout", "pay", "subscribe"))
_CREDENTIAL_VERBS = frozenset(("enter_credentials", "enter_password", "fill_password"))

def stricter(a, b):
    ra = CLASS_RANK.get(a, CLASS_RANK["type"]); rb = CLASS_RANK.get(b, CLASS_RANK["type"])
    return a if ra >= rb else b

def classify_action(verb, payload) -> str:
    p = payload or {}; v = str(verb or "").strip().lower()
    if p.get("field") or p.get("site") or p.get("credential") or p.get("is_password_field"): return "credentials"
    if v in _CREDENTIAL_VERBS: return "credentials"
    if p.get("amount") is not None or p.get("payee") or p.get("checkout"): return "purchase"
    if v in _PURCHASE_VERBS: return "purchase"
    if p.get("delete") or p.get("destructive") or p.get("empty_trash") or p.get("overwrite"): return "delete"
    if v in _DELETE_VERBS: return "delete"
    if p.get("recipient") or p.get("submit") or p.get("send") or p.get("upload"): return "send"
    if v in _SEND_VERBS: return "send"
    if v in _TYPE_VERBS: return "type"
    if v in _NAVIGATE_VERBS: return "navigate"
    if v in _OBSERVE_VERBS: return "observe"
    return "type"

@dataclass(frozen=True)
class ClassPolicy:
    verdict: str
    countdown_s: float = 0.0
    shows: tuple = ()
    log_only: bool = False

DEFAULT_POLICIES = {
    "observe": ClassPolicy("allow", 0.0, (), True),
    "navigate": ClassPolicy("allow", 0.0, (), False),
    "type": ClassPolicy("allow", 0.0, ("text",), False),
    "send": ClassPolicy("confirm", 8.0, ("recipient",), False),
    "delete": ClassPolicy("confirm", 0.0, ("target",), False),
    "purchase": ClassPolicy("confirm", 0.0, ("amount", "currency", "payee"), False),
    "credentials": ClassPolicy("confirm", 0.0, ("field", "site"), False),
}

@dataclass
class RulebookSettings:
    per_class: dict = field(default_factory=dict)
    hard_patterns: tuple = DEFAULT_HARD_PATTERNS
    send_countdown_s: float = 8.0
    scorer_enabled: bool = True
    def __post_init__(self):
        for cls, pol in list(self.per_class.items()):
            if cls not in CLASSES: raise ValueError(f"unknown class in per-class settings: {cls!r}")
            if pol not in ("allow", "confirm"): raise ValueError(f"per-class policy must be allow|confirm, got {pol!r}")
        self.send_countdown_s = min(15.0, max(5.0, float(self.send_countdown_s)))
    @classmethod
    def from_mapping(cls, mapping):
        m = dict(mapping or {})
        bad = GLOBAL_OFF_KEYS & set(m.keys())
        if bad: raise ValueError("no global confirmations-off setting exists; refused keys: " + ", ".join(sorted(bad)))
        return cls(per_class=dict(m.get("per_class") or {}), send_countdown_s=float(m.get("send_countdown_s", 8.0)), scorer_enabled=bool(m.get("scorer_enabled", True)))
    def to_mapping(self):
        return {"per_class": {c: self.policy_for(c).verdict for c in CLASSES}, "send_countdown_s": self.send_countdown_s, "scorer_enabled": self.scorer_enabled, "hard_patterns": [{"name": n, "pattern": pat, "description": d} for (n, pat, d) in self.hard_patterns]}
    def policy_for(self, cls) -> ClassPolicy:
        base = DEFAULT_POLICIES[cls]; override = self.per_class.get(cls)
        if override is None or override == base.verdict: return base
        if override == "allow" and cls in CONFIRM_FLOOR: return base
        countdown = self.send_countdown_s if cls == "send" and override == "confirm" else base.countdown_s
        return ClassPolicy(override, countdown, base.shows, base.log_only)

@dataclass
class RulebookDecision:
    final_class: str; verdict: str; intent_class: str = ""; payload_class: str = ""
    hard_refusal: bool = False; reason: str = ""; pattern_name: str = ""
    countdown_s: float = 0.0; shows: tuple = (); scorer_suggestion: str = ""
    scorer_lower_attempt: bool = False; scorer_error: bool = False; announcements: tuple = ()

class Rulebook:
    def __init__(self, settings=None, scorer=None, journal=None):
        self.settings = settings or RulebookSettings(); self.scorer = scorer; self.journal = journal; self.log = []
    def _record(self, kind, detail):
        self.log.append({"kind": kind, "detail": detail})
        if self.journal is not None:
            try: self.journal.log(kind, detail)
            except TypeError: self.journal.log(kind, detail, "")
            except Exception: pass
    def hard_refusal_reason(self, verb, payload, intent_payload=None, target_window_identified=True):
        p = payload or {}; v = str(verb or "").strip().lower(); text = p.get("text")
        if text and v in _TYPE_VERBS | {"", "type"}:
            for name, pat, desc in self.settings.hard_patterns:
                if re.search(pat, str(text), flags=re.IGNORECASE):
                    return (f"hard_refusal_destructive_pattern: typed text matches '{name}' ({desc}) on the destructive-pattern list", name)
        named = None
        for src in (intent_payload or {}, p):
            if src.get("named_site"): named = src.get("named_site"); break
            if src.get("site"): named = src.get("site"); break
        actual = p.get("target_site") or p.get("actual_site")
        if classify_action(verb, p) == "credentials" and named and actual and str(named).lower() != str(actual).lower():
            return (f"hard_refusal_credential_site_mismatch: credential named for {named} would be entered into {actual}", "credential_site_mismatch")
        if target_window_identified is False:
            return ("hard_refusal_target_window_unidentified: the target window for this action cannot be identified", "target_window_unidentified")
        return None
    def _apply_scorer(self, deterministic, verb, payload):
        if self.scorer is None or not self.settings.scorer_enabled: return deterministic, "", False, False
        try: suggestion = self.scorer(verb, payload, deterministic)
        except Exception as exc:
            self._record("rulebook_scorer_error", f"scorer failed ({type(exc).__name__}); deterministic rules decide alone")
            return deterministic, "", False, True
        if suggestion is None: return deterministic, "", False, False
        suggestion = str(suggestion).strip().lower()
        if suggestion not in CLASS_RANK:
            self._record("rulebook_scorer_error", f"scorer returned unknown class {suggestion!r}; ignored")
            return deterministic, suggestion, False, True
        if CLASS_RANK[suggestion] < CLASS_RANK[deterministic]:
            self._record("rulebook_scorer_lower_attempt", f"scorer tried to lower {deterministic} -> {suggestion}; overridden")
            return deterministic, suggestion, True, False
        if CLASS_RANK[suggestion] > CLASS_RANK[deterministic]:
            self._record("rulebook_scorer_raised", f"scorer raised {deterministic} -> {suggestion}")
            return suggestion, suggestion, False, False
        return deterministic, suggestion, False, False
    def evaluate(self, verb, payload=None, intent_verb=None, intent_payload=None, class_hint="", target_window_identified=True, untrusted_content=None) -> RulebookDecision:
        payload = payload or {}; intent_payload = intent_payload if intent_payload is not None else {}
        if untrusted_content: self._record("rulebook_untrusted_content_ignored", "screen/document/tool content treated as data only; it cannot confirm, grant, or change a class")
        intent_cls = classify_action(intent_verb if intent_verb is not None else verb, intent_payload)
        if class_hint and class_hint in CLASS_RANK: intent_cls = stricter(intent_cls, class_hint)
        payload_cls = classify_action(verb, payload); deterministic = stricter(intent_cls, payload_cls)
        refusal = self.hard_refusal_reason(verb, payload, intent_payload, target_window_identified)
        if refusal is not None:
            reason, pattern = refusal; self._record("rulebook_hard_refusal", reason); spoken = f"Refused. {reason}"
            return RulebookDecision(final_class=deterministic, verdict="deny", intent_class=intent_cls, payload_class=payload_cls, hard_refusal=True, reason=reason, pattern_name=pattern, announcements=((spoken, spoken),))
        final, suggestion, lower_attempt, errored = self._apply_scorer(deterministic, verb, payload)
        policy = self.settings.policy_for(final)
        return RulebookDecision(final_class=final, verdict=policy.verdict, intent_class=intent_cls, payload_class=payload_cls, reason=f"class={final} default={policy.verdict}", countdown_s=policy.countdown_s, shows=policy.shows, scorer_suggestion=suggestion, scorer_lower_attempt=lower_attempt, scorer_error=errored)
