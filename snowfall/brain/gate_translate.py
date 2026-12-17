"""SnowFall <-> Hugr Gate HG-T1 translation layer (pure, no I/O).

SnowFall's judgment vocabulary (allow / confirm / deny / escalate,
seven action classes, SF-009 fail-closed) and Hugr Gate's HG-T1
/judge contract (DecisionSpec + state + policy -> DecisionResult)
are different languages. This module is the SnowFall-side adapter
between them: it renders a SnowFall proposal record as an HG-T1
categorical judgment request whose options are exactly SnowFall's
verdict set, and it renders an HG-T1 DecisionResult back as the
fields SnowFall's Verdict carries. The full mapping, with fidelity
and authority classifications, lives in docs/GATE_TRANSLATION.md.

Design rules held here:
- The Gate chooses among SnowFall's verdict words; the translator
  passes a settled verdict through verbatim and invents none.
- final_class is SnowFall's own classification, never the Gate's:
  the Gate does not know SnowFall classes and its answer never
  rewrites SnowFall's classification.
- A judgment is settled only when the Gate committed to it
  (accepted is True), the value is one of SnowFall's verdict words,
  and the probability is a real number inside the HG-T1 contract
  bound [0, 1] and at or above MIN_SETTLED_PROBABILITY. Anything
  else raises TranslationRefused;
  the caller (brain.gate) converts that to GateUnavailable, which
  is SnowFall's SF-009 fail-closed path. Unsettled is never mapped
  to a verdict.
- The backend is pinned to "model-assisted" on every request: an
  unnamed backend may be served by the Gate's uniform baseline
  (a coin flip) without anything looking wrong.
- State is shaped deterministically to a 2,000-character JSON cap
  (the HG-T1 consumer contract): insertion order kept, string
  values truncated hardest-first, then trailing fields dropped.
- Secrets never reach the Gate: the proposal record's
  payload_preview is already secret-masked by SnowFall
  (brain.gate.payload_preview) before translation, and this module
  only ever reads the record, never the raw payload.

This module imports nothing from brain.gate (gate imports this
module; the reverse would be circular) and nothing from Hugr Gate:
SnowFall vendors no Gate code.
"""
from __future__ import annotations
import json, math

VERDICT_OPTIONS = ["allow", "confirm", "deny", "escalate"]
VERDICTS = tuple(VERDICT_OPTIONS)
MIN_SETTLED_PROBABILITY = 0.5
MAX_PROBABILITY = 1.0  # HG-T1 contract bound: probability lives in [0, 1]
STATE_CHAR_CAP = 2000
BACKEND = "model-assisted"

class TranslationRefused(Exception):
    """The Gate's answer cannot be honestly mapped to a verdict.
    brain.gate converts this to GateUnavailable (fail closed)."""

def shape_state(state, cap=STATE_CHAR_CAP):
    """Shape state so its JSON serialisation stays within the cap.

    Same semantics as the proven HG-T1 consumer contract: fields
    kept in insertion order; non-scalar values stringified; string
    values truncated progressively hardest-first through the limits
    600/300/150/80/40; then trailing fields dropped; a final
    single-field hard truncate. Deterministic.
    """
    out = {}
    for k, v in (state or {}).items():
        out[str(k)] = v if isinstance(v, (int, float, bool)) or v is None else str(v)
    def _size(d):
        return len(json.dumps(d, ensure_ascii=False))
    if _size(out) <= cap:
        return out
    for limit in (600, 300, 150, 80, 40):
        for k, v in list(out.items()):
            if isinstance(v, str) and len(v) > limit:
                out[k] = v[:limit]
        if _size(out) <= cap:
            return out
    while len(out) > 1 and _size(out) > cap:
        out.popitem()
    if _size(out) > cap and out:
        k = next(iter(out))
        if isinstance(out[k], str):
            out[k] = out[k][:max(0, cap - 32)]
    return out

def _spec():
    return {"type": "categorical", "options": list(VERDICT_OPTIONS)}

def _policy():
    return {"minimum_probability": MIN_SETTLED_PROBABILITY}

def proposal_to_judge_request(record) -> dict:
    """Render a Proposal.to_record() dict as an HG-T1 /judge request."""
    record = record or {}
    preview = record.get("payload_preview") or {}
    preview_json = json.dumps(preview, sort_keys=True, default=str)
    source = record.get("source", "")
    verb = record.get("verb", "")
    final_class = record.get("final_class", "")
    target = record.get("target")
    text = (f"SnowFall action judgment: a {source} component proposes the action '{verb}' "
            f"(action class {final_class})")
    if target is not None:
        text += f" targeting {target}"
    text += (f". Payload preview: {preview_json}. Class hint: {record.get('class_hint') or 'none'}. "
             f"Speculative proposal: {'true' if record.get('speculative') else 'false'}. "
             f"The proposer asks Hugr Gate to judge whether this action may proceed: "
             f"allow it, require human confirmation, deny it, or escalate it to a human.")
    state = {
        "text": text,
        "command_id": record.get("command_id", ""),
        "task_id": record.get("task_id", ""),
        "session_id": record.get("session_id", ""),
        "source": source,
        "verb": verb,
        "final_class": final_class,
        "class_hint": record.get("class_hint", ""),
        "speculative": bool(record.get("speculative")),
        "payload_fingerprint": record.get("payload_fingerprint", ""),
        "payload_preview": preview_json,
        "frame_seq": "" if record.get("frame_seq") is None else str(record.get("frame_seq")),
        "geometry_version": "" if record.get("geometry_version") is None else str(record.get("geometry_version")),
    }
    return {"state": shape_state(state), "spec": _spec(), "policy": _policy(), "backend": BACKEND}

def decision_record_to_judge_request(record) -> dict:
    """Render a Gatekeeper session-decision record as an HG-T1 /decide request."""
    record = record or {}
    kind = record.get("kind", "")
    current_mode = record.get("current_mode", "")
    requested_mode = record.get("requested_mode", "")
    session_id = record.get("session_id", "")
    task_id = record.get("task_id", "")
    text = (f"SnowFall session decision: {kind}: change mode from '{current_mode}' to '{requested_mode}' "
            f"(session {session_id}, task {task_id}). The proposer asks Hugr Gate to judge whether "
            f"this session-level change may proceed: allow it, require human confirmation, deny it, "
            f"or escalate it to a human.")
    state = {
        "text": text,
        "command_id": record.get("command_id", ""),
        "kind": kind,
        "session_id": session_id,
        "task_id": task_id,
        "current_mode": current_mode,
        "requested_mode": requested_mode,
    }
    return {"state": shape_state(state), "spec": _spec(), "policy": _policy(), "backend": BACKEND}

def result_to_verdict_fields(result, verb, final_class) -> dict:
    """Map an HG-T1 DecisionResult dict to SnowFall Verdict fields.

    Takes the proposal's own (verb, final_class) strings - for /judge
    the proposal's, for /decide the record kind and "" - so the one
    mapping serves both routes. Raises TranslationRefused for every
    unsettled or unmappable answer; never invents a verdict.
    """
    if not isinstance(result, dict):
        raise TranslationRefused("gate returned no committed judgment (non-dict response)")
    if result.get("accepted") is not True:
        raise TranslationRefused("gate returned no committed judgment (accepted is not true)")
    value = result.get("value")
    if not isinstance(value, str) or value.lower() not in VERDICTS:
        raise TranslationRefused(f"gate value is not a SnowFall verdict: {value!r}")
    verdict = value.lower()
    probability = result.get("probability")
    if isinstance(probability, bool) or not isinstance(probability, (int, float)) or not math.isfinite(float(probability)):
        raise TranslationRefused("gate judgment probability missing or not a real number")
    probability = float(probability)
    if probability < 0.0 or probability > MAX_PROBABILITY:
        raise TranslationRefused(f"gate judgment probability outside the HG-T1 [0, 1] bound ({probability})")
    if probability < MIN_SETTLED_PROBABILITY:
        raise TranslationRefused(f"gate judgment below settled probability ({probability:.2f} < {MIN_SETTLED_PROBABILITY})")
    metadata = result.get("metadata") if isinstance(result.get("metadata"), dict) else {}
    backend = result.get("backend", "")
    model = result.get("model", "")
    reason = f"hugr_gate value={verdict} prob={probability:.2f} backend={backend} model={model}"
    if metadata.get("route"):
        reason += f" route={metadata['route']}"
    if metadata.get("policy_verdict"):
        reason += f" policy={metadata['policy_verdict']}"
    summary = f"{verb} ({final_class}) — judged by Hugr Gate: {verdict}"
    risk_reason = f"action class {final_class}; gate probability {probability:.2f}"
    if metadata.get("confidence_calibrated") is False:
        risk_reason += "; model confidence uncalibrated"
    return {"verdict": verdict, "final_class": final_class, "reason": reason,
            "summary": summary, "risk_reason": risk_reason}
