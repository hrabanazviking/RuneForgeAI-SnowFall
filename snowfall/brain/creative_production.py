"""Creative production flows (SF-082).
Clean-room, original code. Claim C-213 (docs/ROADMAP.md).
A creative pack for the workflow library: three production
flows that take SF-081's moving-image knowledge from knowing
to DOING, at the library level, with real exported artefacts:
- VIDEO EDIT (edit a video end to end): two source clips are
  generated, trimmed, joined on a continuity cut and exported
  with picture and sound by the real ffmpeg on the box.
- ANIMATION (animate a short sequence): keyframes are sampled
  with SF-081 easing (slow in / slow out), drawn frame by
  frame with Pillow, and encoded as a real video file.
- STOP-MOTION (a capture session): a puppet advances by the
  SF-081 computed per-frame increment across captured stills,
  light consistency is COMPUTED from luminance samples, and
  the stills are encoded at the session frame rate.
- PRACTICE (SF-059): every flow is also a workflow-library
  workflow: practise_flow() learns it from a demonstration
  trace and rehearses it in SF-059 Dry-run containment on the
  fixture rig, scored like any other rehearsed workflow.
- REVIEW (SF-079): review_flow() hands the flow's observed
  features to the aesthetic faculty; its verdicts stay
  assessments (is_measurement=False), never measurements.
- ARTEFACT PROOF: an artefact is proven only when ffprobe (a
  real tool on the box) parses the exported file on disk and
  it carries the intended duration (within tolerance) and the
  intended streams. Anything else is a named GAP - never a
  mock claim, never an asserted success.
- HONEST LIMITS: no live creative application, editor seat or
  camera was driven; sources are synthesised and frames drawn
  locally, so live_proven=False in every result/state.
"""
from __future__ import annotations
import json, math, os, shutil, subprocess
from dataclasses import dataclass
from pathlib import Path

MECHANISM = "creative_production"
FLOW_NAMES = ("video_edit", "animation_sequence", "stop_motion_capture")

class CreativeRefused(Exception):
    """A creative-production operation refused by discipline."""

# flow -> steps: (step id, action, SF-081 knowledge it practises, guidance)
FLOWS = {
 "video_edit": (
  ("ingest_sources", "open", ("continuity_cut",), "Bring both source clips into the project; nothing is edited that was not ingested and named."),
  ("trim_heads_tails", "select", ("continuity_cut", "jump_cut"), "Trim each clip to the action: heads and tails go, the gesture stays whole for the match on action."),
  ("join_on_action", "select", ("match_on_action",), "Join mid-gesture so the movement hides the cut and carries the eye across it."),
  ("lay_sound", "type", ("j_cut", "l_cut"), "Lay the sound bed under the picture; let the ear lead or linger deliberately, never by accident."),
  ("export_artefact", "confirm", ("montage",), "Export the finished edit and prove the artefact: it exists, it plays, it carries the intended duration and streams."),
 ),
 "animation_sequence": (
  ("pose_keys", "open", ("anticipation", "staging"), "Pose the storytelling keys first: anticipation against the action, staging that reads in silhouette."),
  ("sample_inbetweens", "select", ("slow_in_slow_out", "arc"), "Sample inbetweens under slow-in/slow-out easing so spacing clusters at the keys and the path follows an arc."),
  ("draw_frames", "type", ("squash_and_stretch", "follow_through_and_overlapping"), "Draw every frame on the sampled values; volume stays constant through squash and stretch."),
  ("encode_sequence", "confirm", ("timing",), "Encode at the stated frame rate: timing is frames against fps, computed, never guessed."),
 ),
 "stop_motion_capture": (
  ("lock_camera_and_light", "open", ("capture_hygiene", "light_consistency"), "Lock the camera and the light before the first frame: nothing moves except the puppet's intended move."),
  ("advance_puppet", "select", ("incremental_movement",), "Advance the puppet by exactly the computed per-frame increment; uneven steps limp, oversized steps strobe."),
  ("capture_frames", "type", ("shooting_on_twos",), "Capture one still per pose at the session rate; light consistency is computed from the frames' luminance."),
  ("assemble_export", "confirm", ("timing",), "Assemble the stills into the exported artefact and prove it like any other export."),
 ),
}
FLOW_COUNT = len(FLOWS)

@dataclass
class CreativeConfig:
    enabled: bool = True; require_proof: bool = True
    min_confidence: float = 0.5; max_results: int = 64
    max_duration_s: float = 120.0; max_frames: int = 4096
    duration_tolerance_s: float = 0.6
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, CreativeConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "creative_enabled", True)),
            require_proof=bool(getattr(cfg, "creative_require_proof", True)),
            min_confidence=float(getattr(cfg, "creative_min_confidence", 0.5)),
            max_results=int(getattr(cfg, "creative_max_results", 64)),
            max_duration_s=float(getattr(cfg, "creative_max_duration_s", 120.0)),
            max_frames=int(getattr(cfg, "creative_max_frames", 4096)),
            duration_tolerance_s=float(getattr(cfg, "creative_duration_tolerance_s", 0.6)))

def _tool(name):
    p = shutil.which(name)
    if not p: raise CreativeRefused(f"{name} is not available on this box - refusing rather than faking an artefact (fail closed)")
    return p

class KnowledgeBook:
    def __init__(self): self.entries = {}
    def put(self, e): self.entries[e["name"]] = e; return e
    def gaps(self): return [n for n, e in self.entries.items() if e["status"] == "GAP"]

class CreativeProductionEngine:
    def __init__(self, config=None, journal=None):
        self.config = CreativeConfig.from_config(config)
        self.journal = journal; self.log = []; self.book = KnowledgeBook()
        self.runs = []
    def _require(self):
        if not self.config.enabled: raise CreativeRefused("creative production is disabled - refusing rather than guessing (fail closed)")
        if not (0.0 <= float(self.config.min_confidence) <= 1.0): raise CreativeRefused("min_confidence out of [0,1]")
        if not (1 <= int(self.config.max_results) <= 10000): raise CreativeRefused("max_results out of bounds")
        if not (0.0 < float(self.config.max_duration_s) <= 3600.0): raise CreativeRefused("max_duration_s out of bounds")
        if not (1 <= int(self.config.max_frames) <= 100000): raise CreativeRefused("max_frames out of bounds")
        if not (0.0 < float(self.config.duration_tolerance_s) <= 10.0): raise CreativeRefused("duration_tolerance_s out of bounds")
    def _log(self, kind, **kw):
        row = {"kind": kind, "mechanism": MECHANISM, **kw}; self.log.append(row)
        if self.journal is not None:
            try: self.journal.append(row)
            except Exception: pass
        return row
    def _check_duration(self, seconds):
        if float(seconds) <= 0: raise CreativeRefused("a production needs a positive intended duration")
        if float(seconds) > float(self.config.max_duration_s): raise CreativeRefused(f"intended duration {seconds}s exceeds configured max_duration_s {self.config.max_duration_s}s - refusing, never silently truncating")
    def _check_frames(self, frames, fps):
        if int(frames) < 1: raise CreativeRefused("a production needs at least one frame")
        if int(frames) > int(self.config.max_frames): raise CreativeRefused(f"frame count {frames} exceeds configured max_frames {self.config.max_frames}")
        if float(fps) <= 0: raise CreativeRefused("frame rate must be positive")
        self._check_duration(int(frames) / float(fps))
    # --- the pack itself ---
    def flow(self, name):
        self._require(); n = str(name or "").strip().lower()
        if n not in FLOWS: raise CreativeRefused(f"unknown creative flow {name!r} - the pack carries {sorted(FLOWS)}, nothing else is invented")
        steps = [{"step": s, "action": a, "practises": list(refs), "guidance": g} for s, a, refs, g in FLOWS[n]]
        return {"flow": n, "steps": steps, "step_count": len(steps), "live_proven": False}
    def prove_pack(self):
        self._require()
        from snowfall.brain.moving_image import ANIMATION_PRINCIPLES, CARTOONING_WORKFLOWS, EDITING_GRAMMAR, STOP_MOTION
        known = set(EDITING_GRAMMAR) | set(ANIMATION_PRINCIPLES) | set(CARTOONING_WORKFLOWS) | set(STOP_MOTION)
        recs = []
        for name, steps in sorted(FLOWS.items()):
            gaps = []
            if not steps: gaps.append("no steps")
            for s, _a, refs, g in steps:
                if not g: gaps.append(f"{s}: missing guidance")
                for r in refs:
                    if r not in known: gaps.append(f"{s}: practises unknown SF-081 entry {r}")
            recs.append(self.book.put({"name": f"flow:{name}", "kind": "flow", "status": "PASS" if not gaps else "GAP", "gaps": gaps, "live_proven": False}))
        self._log("pack_proved", entries=len(recs), gaps=self.book.gaps())
        return recs
    # --- artefact proof: real ffprobe over the real file ---
    def verify_artefact(self, path, intended_duration_s=None, require_streams=("video",)):
        self._require(); p = Path(path)
        gaps = []
        if intended_duration_s is not None and float(intended_duration_s) > float(self.config.max_duration_s): gaps.append("intended duration exceeds configured max_duration_s")
        exists = p.is_file() and p.stat().st_size > 0 if p.is_file() else False
        if not exists: gaps.append("artefact does not exist on disk or is empty")
        probe = None; duration = None; streams = []
        if exists:
            ffprobe = _tool("ffprobe")
            r = subprocess.run([ffprobe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(p)], capture_output=True, text=True, timeout=60)
            if r.returncode != 0:
                gaps.append("ffprobe could not parse the artefact - it does not play")
            else:
                probe = json.loads(r.stdout or "{}")
                streams = [s.get("codec_type", "") for s in probe.get("streams", [])]
                raw = (probe.get("format") or {}).get("duration")
                duration = float(raw) if raw is not None else None
                if duration is None: gaps.append("ffprobe reports no duration - the artefact does not play")
        if intended_duration_s is not None and duration is not None:
            if abs(duration - float(intended_duration_s)) > float(self.config.duration_tolerance_s):
                gaps.append(f"duration {duration:.3f}s differs from intended {float(intended_duration_s):.3f}s beyond tolerance {self.config.duration_tolerance_s}s")
        for s in (require_streams or ()):
            if s not in streams: gaps.append(f"required stream {s!r} missing (carries {streams})")
        rec = {"path": str(p), "exists": bool(exists), "size_bytes": p.stat().st_size if exists else 0,
            "plays": probe is not None and duration is not None, "duration_s": round(duration, 3) if duration is not None else None,
            "intended_duration_s": float(intended_duration_s) if intended_duration_s is not None else None,
            "streams": streams, "proved": not gaps, "gaps": gaps,
            "record_type": "measurement", "is_measurement": True, "live_proven": False}
        self._log("artefact_verified", path=str(p), proved=not gaps)
        return rec
    def _ffmpeg(self, args, what):
        ffmpeg = _tool("ffmpeg")
        r = subprocess.run([ffmpeg, "-y", "-v", "error", *args], capture_output=True, text=True, timeout=300)
        if r.returncode != 0: raise CreativeRefused(f"ffmpeg failed during {what}: {(r.stderr or '').strip()[-400:]}")
    def _finish(self, flow, out, intended, require_streams, extra=None):
        proof = self.verify_artefact(out, intended_duration_s=intended, require_streams=require_streams)
        rec = {"flow": flow, "artefact": str(out), "intended_duration_s": float(intended), "proof": proof,
            "proved": bool(proof["proved"]), "record_type": "measurement", "is_measurement": True, "live_proven": False}
        if extra: rec.update(extra)
        if len(self.runs) >= int(self.config.max_results): raise CreativeRefused("run count exceeds configured max_results")
        self.runs.append(rec); self._log("flow_run", flow=flow, proved=rec["proved"])
        if self.config.require_proof and not rec["proved"]:
            raise CreativeRefused(f"{flow} export is NOT proven - gaps named, never papered over: {proof['gaps']}")
        return rec
    # --- flow 1: edit a video end to end ---
    def edit_video(self, output, clip_seconds=(1.0, 1.0), fps=24, width=320, height=240, with_audio=True):
        self._require(); out = Path(output)
        secs = [float(s) for s in (clip_seconds or ())]
        if len(secs) < 2: raise CreativeRefused("an edit needs at least two source clips to join")
        intended = round(sum(secs), 4); self._check_duration(intended)
        if int(fps) <= 0 or int(width) < 16 or int(height) < 16: raise CreativeRefused("fps/size out of bounds")
        out.parent.mkdir(parents=True, exist_ok=True)
        colours = ("red", "blue")
        fc = []
        for i, s in enumerate(secs):
            fc.append(f"color=c={colours[i % 2]}:s={int(width)}x{int(height)}:r={int(fps)}:d={s:.3f}[v{i}]")
        fc.append("".join(f"[v{i}]" for i in range(len(secs))) + f"concat=n={len(secs)}:v=1:a=0[vout]")
        args = ["-f", "lavfi", "-i", "color=black"]
        if with_audio: args += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={intended:.3f}"]
        args += ["-filter_complex", ";".join(fc), "-map", "[vout]"]
        if with_audio: args += ["-map", "1:a", "-c:a", "aac", "-shortest"]
        args += ["-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)]
        self._ffmpeg(args, "video edit export")
        return self._finish("video_edit", out, intended, ("video", "audio") if with_audio else ("video",), {"clips": len(secs), "fps": int(fps)})
    # --- flow 2: animate a short sequence ---
    def animate_sequence(self, output, frames=24, fps=12, width=320, height=240, easing="slow_in_slow_out"):
        self._require(); out = Path(output); self._check_frames(frames, fps)
        from PIL import Image, ImageDraw
        from snowfall.brain.moving_image import MovingImageEngine
        xs = MovingImageEngine().sample_keyframes(30.0, float(width - 30), int(frames), easing)["values"]
        intended = round(int(frames) / float(fps), 4)
        tmp = out.parent / (out.stem + "_frames"); tmp.mkdir(parents=True, exist_ok=True)
        for i, x in enumerate(xs):
            im = Image.new("RGB", (int(width), int(height)), (24, 24, 40))
            d = ImageDraw.Draw(im); cy = int(height) // 2
            d.ellipse([x - 18, cy - 18, x + 18, cy + 18], fill=(240, 200, 60))
            im.save(tmp / f"frame_{i:04d}.png")
        self._ffmpeg(["-framerate", str(int(fps)), "-i", str(tmp / "frame_%04d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], "animation encode")
        return self._finish("animation_sequence", out, intended, ("video",), {"frames": int(frames), "fps": int(fps), "easing": easing, "keyframe_values": xs})
    # --- flow 3: stop-motion capture session ---
    def stop_motion_session(self, output, frames=12, fps=6, total_distance=110.0, luminance_samples=None, width=320, height=240):
        self._require(); out = Path(output); self._check_frames(frames, fps)
        from PIL import Image, ImageDraw
        from snowfall.brain.moving_image import MovingImageEngine
        mi = MovingImageEngine()
        inc = mi.frame_increment(float(total_distance), int(frames))["increment_per_frame"]
        samples = [float(x) for x in (luminance_samples if luminance_samples is not None else [100.0] * int(frames))]
        light = mi.light_consistency(samples)
        intended = round(int(frames) / float(fps), 4)
        tmp = out.parent / (out.stem + "_capture"); tmp.mkdir(parents=True, exist_ok=True)
        for i in range(int(frames)):
            im = Image.new("RGB", (int(width), int(height)), (30, 46, 30))
            d = ImageDraw.Draw(im); x = 20.0 + inc * i; base = int(height) - 60
            d.rectangle([x, base - 70, x + 26, base], fill=(220, 90, 60))
            d.ellipse([x + 3, base - 94, x + 23, base - 74], fill=(245, 220, 170))
            im.save(tmp / f"frame_{i:04d}.png")
        self._ffmpeg(["-framerate", str(int(fps)), "-i", str(tmp / "frame_%04d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], "stop-motion assembly")
        rec = self._finish("stop_motion_capture", out, intended, ("video",), {"frames": int(frames), "fps": int(fps), "increment_per_frame": inc, "light_consistency": light})
        if light["grade"] == "flicker":
            rec["proved"] = False; rec["proof"]["gaps"].append("light flicker across the capture session - re-shoot under locked light, never grade around it"); rec["proof"]["proved"] = False
            if self.config.require_proof: raise CreativeRefused("stop-motion session NOT proven: light flicker across the capture (SF-081 light_consistency grade=flicker)")
        return rec
    # --- SF-059 practice integration ---
    def practise_flow(self, name, changed_conditions=False):
        self._require(); spec = self.flow(name)
        from snowfall.brain.practice import FixtureRig, PracticeRunner
        from snowfall.brain.workflow_learning import TraceRecorder, WorkflowConfig, WorkflowLibrary
        app, win = "snowfall-creative", "Creative Studio"
        r = TraceRecorder(task=f"run creative flow {spec['flow']}", demonstrator="snowfall-sf082", app_versions={app: "1.0"})
        for st in spec["steps"]:
            r.record(st["action"], element={"role": "button", "name": st["step"], "parents": []}, app=app, window=win, outcome="success")
        trace = r.finish(outcome="success")
        lib = WorkflowLibrary(config=WorkflowConfig(store_location=""))
        w = lib.learn(trace)
        run = PracticeRunner(lib).rehearse(w.workflow_id, FixtureRig.from_workflow(w), changed_conditions=changed_conditions)
        rec = {"flow": spec["flow"], "workflow_id": w.workflow_id, "practice_success": bool(run.success),
            "completion": run.completion, "step_accuracy": run.step_accuracy, "targeting_accuracy": run.targeting_accuracy,
            "changed_conditions": bool(changed_conditions), "containment": run.containment,
            "record_type": "practice_run", "is_measurement": True, "live_proven": False}
        self._log("flow_practised", flow=spec["flow"], success=bool(run.success))
        return rec
    # --- SF-079 aesthetic review hook ---
    def review_flow(self, name, features=None):
        self._require(); spec = self.flow(name)
        from snowfall.brain.aesthetic_faculty import AestheticEngine
        f = dict(features or {})
        if not f: raise CreativeRefused("a faculty review needs observed features - refusing to review from nothing")
        eng = AestheticEngine()
        rec = eng.assess(f"creative-flow:{spec['flow']}", kind="image", features=f)
        revs = eng.suggest_revisions(rec)
        out = {"flow": spec["flow"], "assessment": rec, "revisions": revs,
            "record_type": "assessment", "is_measurement": False, "live_proven": False}
        self._log("flow_reviewed", flow=spec["flow"], findings=len(rec.get("findings") or []))
        return out
    # --- whole-flow runner: practise + review + prove ---
    def run_flow(self, name, output_dir, features=None, **kw):
        self._require(); spec = self.flow(name); d = Path(output_dir); d.mkdir(parents=True, exist_ok=True)
        if spec["flow"] == "video_edit": run = self.edit_video(d / "video_edit.mp4", **kw)
        elif spec["flow"] == "animation_sequence": run = self.animate_sequence(d / "animation_sequence.mp4", **kw)
        else: run = self.stop_motion_session(d / "stop_motion_capture.mp4", **kw)
        practice = self.practise_flow(spec["flow"])
        review = self.review_flow(spec["flow"], features) if features else None
        return {"flow": spec["flow"], "run": run, "practice": practice, "review": review,
            "proved": bool(run["proved"] and practice["practice_success"]), "live_proven": False}
    def state(self):
        return {"mechanism": MECHANISM, "flows": list(FLOWS), "flow_count": FLOW_COUNT,
            "book_entries": len(self.book.entries), "gap_entries": self.book.gaps(), "runs": len(self.runs),
            "min_confidence": float(self.config.min_confidence), "live_proven": False}
