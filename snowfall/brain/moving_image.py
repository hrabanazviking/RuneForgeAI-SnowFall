"""The moving image (SF-081).
Clean-room, original code. Claim C-212 (docs/ROADMAP.md).
Video editing grammar, video making, animation principles as
keyframe knowledge, cartooning workflows and stop-motion
discipline - aimed at the creative applications SnowFall drives:
- EDITING GRAMMAR: cuts and joins carried as techniques with
  vocabulary, guidance and failure signs (continuity, match on
  action, eyeline, the 180-degree rule, J/L cuts, montage...).
- VIDEO MAKING: shot sizes as framing knowledge (what fraction
  of the frame the subject fills decides the shot, COMPUTED by
  classify_shot), camera/coverage patterns, and check_coverage()
  grading a shot list against the coverage a scene needs -
  missing coverage is named, never assumed.
- ANIMATION PRINCIPLES: the classic twelve as practical
  keyframe knowledge; easing is COMPUTED (slow in / slow out
  sampled as real keyframe values), timing is computed
  (frames <-> seconds at a stated frame rate).
- CARTOONING WORKFLOWS: frame-by-frame, onion skinning (ghost
  opacities computed as a decaying stack), cycles, inbetweening,
  exposure sheets, smear frames.
- STOP-MOTION DISCIPLINE: incremental movement (per-frame
  displacement computed from distance and frame count),
  capture hygiene, and light consistency COMPUTED from
  luminance samples (drift and flicker graded, never asserted).
- PROOF: prove_knowledge() checks every carried entry; a failed
  check is a named GAP.
- HONEST LIMITS: no live seat, editor or camera was driven;
  knowledge runs over supplied descriptions and numbers -
  live_proven=False in every result/state.
"""
from __future__ import annotations
import math
from dataclasses import dataclass

MECHANISM = "moving_image"
AREAS = ("editing", "shots", "coverage", "animation", "cartooning", "stop_motion")

class MovingImageRefused(Exception):
    """A moving-image operation refused by discipline."""

# technique -> (vocabulary, guidance, failure signs)
EDITING_GRAMMAR = {
 "continuity_cut": (("continuity editing", "invisible cut"), "Cut so space, screen direction and action read as one unbroken event; the viewer should feel the story, not the join.", ("screen_direction_flip", "prop_or_costume_mismatch")),
 "match_on_action": (("match on action", "cut on movement"), "Cut mid-gesture: start the movement in one shot, complete it in the next; the motion hides the cut and carries the eye.", ("action_restarts_in_next_shot", "movement_direction_reverses")),
 "eyeline_match": (("eyeline match", "look space"), "A look off-screen is answered by what is looked at, framed from the looker's side; mismatched eyelines break who sees what.", ("eyelines_cross", "looked_at_subject_missing")),
 "shot_reverse_shot": (("shot/reverse shot", "over-shoulder pair", "180-degree rule"), "Dialogue coverage from opposed over-shoulder angles on ONE side of the action axis; crossing the line flips screen direction and confuses who faces whom.", ("axis_crossed_without_reestablishing", "both_speakers_same_screen_side")),
 "cross_cutting": (("cross-cutting", "parallel editing"), "Alternate two simultaneous actions so each raises the stakes of the other; shorten the alternation as the climax nears.", ("alternation_without_escalation", "simultaneity_unclear")),
 "montage": (("montage", "collision of shots"), "Meaning made by juxtaposition: shots chosen so their collision says what no single shot can (time passing, an idea, a feeling).", ("random_shot_salad", "montage_without_through_line")),
 "jump_cut": (("jump cut", "temporal ellipsis"), "A deliberate skip within one framing: time stutters forward. Used knowingly it energises; used carelessly it reads as a mistake.", ("accidental_jump_read_as_error", "jump_without_rhythmic_intent")),
 "j_cut": (("J-cut", "audio lead"), "The next scene's sound arrives before its picture: the ear leads the eye into the new scene.", ("audio_lead_too_long_confuses",)),
 "l_cut": (("L-cut", "audio tail"), "The previous scene's sound lingers over the new picture: a reaction is heard while another face is seen.", ("lingering_audio_masks_new_dialogue",)),
 "cutaway": (("cutaway", "reaction shot", "insert of the world"), "Cut from the main action to a related detail or listener, then back: it buys time, hides joins and shows consequence.", ("cutaway_unrelated_to_action", "no_return_to_main_action")),
 "insert": (("insert", "detail shot"), "A tight shot of the thing that matters - the hand, the letter, the switch - cut into the wider action so the audience cannot miss it.", ("insert_too_brief_to_read",)),
 "dissolve_and_fade": (("dissolve", "fade in", "fade out"), "A dissolve blends two times or places (passage, memory); a fade closes or opens a movement of the story. Reserve them: overuse turns grammar into decoration.", ("dissolve_used_as_default_join",)),
}
# shot size -> (subject fraction range of frame height, framing, guidance, failure signs)
SHOT_TYPES = {
 "extreme_wide": ((0.0, 0.15), "The subject is a speck in its world; the place is the subject.", "Establish geography and scale here; story detail cannot be read at this size.", ("detail_demanded_of_a_speck",)),
 "wide": ((0.15, 0.35), "Full figures small in a readable environment.", "Set the scene and the blocking; let the audience learn where everything is.", ("faces_expected_to_carry_emotion",)),
 "full": ((0.35, 0.55), "The whole body head to toe with a little air around it.", "Body language and movement read whole; keep headroom and footroom honest.", ("cropped_feet_or_crown",)),
 "medium_wide": ((0.55, 0.70), "Knees up (the cowboy shot): body and gesture with some world.", "Action and two-person blocking; hands and hips stay in frame.", ("gesture_leaves_frame",)),
 "medium": ((0.70, 0.85), "Waist up: the conversational workhorse.", "Dialogue and interaction; gesture reads, faces begin to matter.", ("too_wide_for_intimate_dialogue",)),
 "medium_close": ((0.85, 1.05), "Chest up: face and shoulders carry the shot.", "Emphasis without full intimacy; the standard for important lines.", ("headroom_crushed",)),
 "close_up": ((1.05, 1.6), "The face fills the frame; thought itself is the action.", "Spend close-ups sparingly so they keep their power; eyes must have look space.", ("close_up_spent_on_trivia", "no_look_space")),
 "extreme_close": ((1.6, 99.0), "A part only - eyes, lips, a hand on a trigger.", "Maximum emphasis and tension; the audience will read nothing else, so be sure it is the point.", ("part_without_context_reads_abstract",)),
}
SPECIAL_SHOTS = {
 "over_shoulder": ("From behind one subject's shoulder onto the other: conversation geography in one frame.", ("shoulder_blocks_the_face",)),
 "pov": ("The camera IS a character's eyes: the audience sees exactly what they see, hands and all.", ("pov_without_owner_established",)),
 "two_shot": ("Two subjects in one frame: relationship, distance and dominance read from their spacing.", ("dead_space_between_subjects",)),
 "aerial": ("From directly or steeply above: pattern, geography and vulnerability; movement reads as map.", ("aerial_without_orientation_cue",)),
 "dutch_angle": ("The horizon deliberately tilted: unease, intoxication, a world off balance.", ("tilt_without_motivation",)),
}
# pattern -> (shots it requires, guidance)
COVERAGE = {
 "dialogue_scene": (("master_wide", "over_shoulder_a", "over_shoulder_b", "close_a", "close_b"), "Master first so geography is known, then opposed over-shoulders on one side of the axis, then singles for the lines that must land."),
 "action_scene": (("master_wide", "medium_action", "insert_detail", "reaction"), "The master keeps the action legible; mediums carry the effort, the insert names the crucial object, the reaction prices the outcome."),
 "establishing_sequence": (("extreme_wide", "wide", "medium"), "Move from world to place to person: each step closer answers where, then what, then who."),
 "chase": (("master_wide", "tracking_medium", "pov", "insert_detail"), "Geography, pursuit effort, the pursued's own view, and the detail (feet, wheel, hand) that sets the pace."),
 "single_subject_demo": (("wide", "medium", "close_up", "insert_detail"), "Show the whole task, the working posture, the face at the effort, and the hands on the thing itself."),
}
# principle -> (vocabulary, keyframe guidance, failure signs)
ANIMATION_PRINCIPLES = {
 "squash_and_stretch": (("squash and stretch", "volume constancy"), "Deform along the motion, keeping volume: the bounce reads as weight and life. Key the extreme squash at contact and the stretch at fastest travel.", ("volume_changes_read_as_growth", "rigid_ball_no_life")),
 "anticipation": (("anticipation", "wind-up"), "A small move AGAINST the action before it: crouch before the leap, draw back before the throw. Key it clearly or the action reads as teleporting.", ("action_without_wind_up", "anticipation_so_big_it_becomes_the_action")),
 "staging": (("staging", "silhouette"), "Present the idea so it reads at a glance, in silhouette: one clear action, posed against a ground that does not fight it.", ("two_actions_competing", "pose_unreadable_in_silhouette")),
 "straight_ahead_and_pose_to_pose": (("straight ahead", "pose to pose", "keys and inbetweens"), "Pose-to-pose plans the storytelling keys first and inbetweens after; straight-ahead grows the action frame by frame for fluid, unpredictable motion. Choose per shot, knowingly.", ("pose_to_pose_drifting_off_model", "straight_ahead_shrinking_character")),
 "follow_through_and_overlapping": (("follow-through", "overlapping action", "drag"), "Parts keep moving after the main mass stops, and parts start at different times: hair, tails, cloth trail the body and settle after it.", ("everything_stops_on_one_frame", "appendages_glued_to_body")),
 "slow_in_slow_out": (("slow in and slow out", "easing", "spacing"), "Movement accelerates out of a key and decelerates into the next: drawings cluster near the keys, spread mid-action. Spacing IS the timing.", ("even_spacing_reads_mechanical",)),
 "arc": (("arc", "path of action"), "Limbs and bodies travel in arcs, not straight lines: key the arc and inbetweens follow it, or motion reads robotic.", ("straight_line_limb_motion",)),
 "secondary_action": (("secondary action",), "A smaller action that supports the main one - the eyebrow over the shout, the fingers over the grip - never competing with it.", ("secondary_action_steals_the_scene",)),
 "timing": (("timing", "frame count", "ones and twos"), "The frame count between keys is the acting: few frames snap, many frames float. Timing is computed against the frame rate, never guessed.", ("timing_independent_of_frame_rate",)),
 "exaggeration": (("exaggeration",), "Push the pose and the timing past life until the IDEA is unmistakable, while the drawing stays believable.", ("exaggeration_breaking_believability", "timid_pose_understating_idea")),
 "solid_drawing": (("solid drawing", "form and weight"), "Draw the character as a real volume with weight and balance, from any angle the action demands.", ("flat_twinned_poses", "volume_lost_between_keys")),
 "appeal": (("appeal", "charisma of design"), "Shapes and poses the eye enjoys following: clarity, proportion contrast, a design that promises the character.", ("generic_symmetric_design",)),
}
ANIMATION_COUNT = len(ANIMATION_PRINCIPLES)
# workflow -> (vocabulary, guidance, failure signs)
CARTOONING_WORKFLOWS = {
 "frame_by_frame": (("frame-by-frame", "full animation"), "Every frame drawn: maximum life and control at maximum labour. Plan keys first even here, or the sequence wanders off model.", ("sequence_wanders_off_model", "labour_spent_on_unimportant_frames")),
 "onion_skinning": (("onion skin", "ghost frames", "light table"), "See the previous and next drawings ghosted under the current one so spacing and arcs are judged while drawing, not after.", ("ghosts_so_strong_they_confuse", "spacing_judged_without_neighbours")),
 "cycles": (("cycle", "walk cycle", "run cycle", "loop"), "A loop whose last frame leads back into its first: the contact-passing-recoil positions of a walk repeat cleanly, and the loop point must be invisible.", ("visible_loop_point", "cycle_without_weight_shift")),
 "inbetweening": (("inbetweening", "breakdown", "tween"), "Between two keys, the breakdown drawing decides the character of the motion (how it passes the middle); inbetweens then space it by the chart.", ("breakdown_on_the_geometric_middle_by_default",)),
 "exposure_sheet": (("exposure sheet", "dope sheet", "X-sheet"), "The written score of the shot: frame by frame, which drawing, which sound, which camera instruction. If it is not on the sheet, it is not in the shot.", ("timing_kept_in_the_animators_head",)),
 "smear_frames": (("smear frame", "multiple limbs"), "One distorted drawing sells speed too fast for honest inbetweens: the form stretches across its own path for a frame or two.", ("smear_held_too_long_reads_as_deformity",)),
 "limited_animation": (("limited animation", "held cel", "partial redraw"), "Hold what does not move, redraw only what does: economy that works when staging and timing carry the shot.", ("economy_reading_as_stiffness", "moving_parts_mismatched_to_held_parts")),
}
# discipline -> (vocabulary, guidance, failure signs)
STOP_MOTION = {
 "incremental_movement": (("increment", "frame-by-frame advance"), "Move the puppet a computed small step per frame: total distance divided by frames at the shooting rate. Big steps strobe; uneven steps limp.", ("uneven_increments_limp", "steps_so_large_motion_strobes")),
 "capture_hygiene": (("capture hygiene", "locked camera", "remote release"), "The camera never moves and is never touched: locked tripod, remote or timed release, nothing in frame shifts except the puppet's intended move.", ("camera_bump_mid_sequence", "animators_shadow_in_frame")),
 "light_consistency": (("light consistency", "flicker", "locked exposure"), "Light is locked like the camera: manual exposure, no daylight drift, no auto anything. Flicker is measured from the frames' luminance, never eyeballed.", ("auto_exposure_hunting", "daylight_drift_across_the_take")),
 "rigging_and_tie_downs": (("tie-downs", "rigging", "armature"), "Feet are tied to the set and hidden rigs hold impossible poses: a puppet that cannot stand cannot act.", ("puppet_topples_between_frames", "visible_rig_not_planned_for_removal")),
 "set_and_prop_discipline": (("set discipline", "prop marks"), "Everything not animated is marked or fixed; a wandering prop announces the animator, not the story.", ("prop_drifts_between_frames",)),
 "shooting_on_twos": (("on twos", "on ones", "frame rate choice"), "Shoot each pose for two frames (12 poses a second) for economy with life; ones for fast or subtle moves. The choice is per shot and stated, never accidental.", ("mixed_rates_without_intent",)),
}

@dataclass
class MovingImageConfig:
    enabled: bool = True; require_proof: bool = True
    min_confidence: float = 0.5; max_results: int = 64
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, MovingImageConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "moving_image_enabled", True)),
            require_proof=bool(getattr(cfg, "moving_image_require_proof", True)),
            min_confidence=float(getattr(cfg, "moving_image_min_confidence", 0.5)),
            max_results=int(getattr(cfg, "moving_image_max_results", 64)))

def frames_for_duration(seconds, fps):
    """Frames in a duration at a frame rate - timing computed."""
    if float(fps) <= 0: raise MovingImageRefused("frame rate must be positive")
    if float(seconds) < 0: raise MovingImageRefused("duration cannot be negative")
    return int(round(float(seconds) * float(fps)))

def duration_for_frames(frames, fps):
    if float(fps) <= 0: raise MovingImageRefused("frame rate must be positive")
    if int(frames) < 0: raise MovingImageRefused("frame count cannot be negative")
    return round(int(frames) / float(fps), 4)

def ease_value(kind, t):
    """Slow in / slow out as computed easing curves, t in [0,1]."""
    t = float(t)
    if not (0.0 <= t <= 1.0): raise MovingImageRefused("easing parameter t out of [0,1]")
    if kind == "linear": return round(t, 4)
    if kind == "slow_out": return round(1.0 - (1.0 - t) ** 3, 4)  # ease-out cubic: fast start, settles in
    if kind == "slow_in": return round(t ** 3, 4)  # ease-in cubic: slow start, accelerates out
    if kind == "slow_in_slow_out": return round(t * t * (3.0 - 2.0 * t), 4)  # smoothstep: clusters at both keys
    raise MovingImageRefused(f"unknown easing {kind!r}")

class KnowledgeBook:
    def __init__(self): self.entries = {}
    def put(self, e): self.entries[e["name"]] = e; return e
    def gaps(self): return [n for n, e in self.entries.items() if e["status"] == "GAP"]

class MovingImageEngine:
    def __init__(self, config=None, journal=None):
        self.config = MovingImageConfig.from_config(config)
        self.journal = journal; self.log = []; self.book = KnowledgeBook()
        self.assessments = []
    def _require(self):
        if not self.config.enabled: raise MovingImageRefused("moving image is disabled - refusing rather than guessing (fail closed)")
        if not (0.0 <= float(self.config.min_confidence) <= 1.0): raise MovingImageRefused("min_confidence out of [0,1]")
        if not (1 <= int(self.config.max_results) <= 10000): raise MovingImageRefused("max_results out of bounds")
    def _log(self, kind, **kw):
        row = {"kind": kind, "mechanism": MECHANISM, **kw}; self.log.append(row)
        if self.journal is not None:
            try: self.journal.append(row)
            except Exception: pass
        return row
    # --- editing grammar ---
    def editing_technique(self, name):
        self._require(); n = str(name or "").strip().lower()
        if n not in EDITING_GRAMMAR: raise MovingImageRefused(f"unknown editing technique {name!r}")
        vocab, guidance, failures = EDITING_GRAMMAR[n]
        return {"technique": n, "vocabulary": list(vocab), "guidance": guidance, "failure_signs": list(failures), "live_proven": False}
    def axis_check(self, camera_a_deg, camera_b_deg):
        """The 180-degree rule, computed: two cameras shooting the
        same axis stay on one side when the smaller angle between
        their positions (around the subject) keeps screen direction.
        A separation near 180 reads as the classic reverse; a
        crossing is judged from the SIGNED side change the caller
        reports via positions on a circle - here the plain test:
        the angular gap must be < 180 for same-side coverage."""
        self._require()
        gap = abs(float(camera_a_deg) - float(camera_b_deg)) % 360.0
        if gap > 180.0: gap = 360.0 - gap
        same_side = gap < 180.0
        return {"camera_a_deg": float(camera_a_deg), "camera_b_deg": float(camera_b_deg), "separation_deg": round(gap, 3),
            "same_side": same_side, "verdict": "coverage holds one side of the axis" if same_side else "on the axis itself - re-establish before reversing",
            "record_type": "measurement", "is_measurement": True, "live_proven": False}
    # --- shots, framing, coverage ---
    def shot_type(self, name):
        self._require(); n = str(name or "").strip().lower()
        if n in SHOT_TYPES:
            rng, framing, guidance, failures = SHOT_TYPES[n]
            return {"shot": n, "kind": "size", "subject_fraction": list(rng), "framing": framing, "guidance": guidance, "failure_signs": list(failures), "live_proven": False}
        if n in SPECIAL_SHOTS:
            guidance, failures = SPECIAL_SHOTS[n]
            return {"shot": n, "kind": "special", "guidance": guidance, "failure_signs": list(failures), "live_proven": False}
        raise MovingImageRefused(f"unknown shot type {name!r}")
    def classify_shot(self, subject_fraction):
        """Framing computed: the fraction of frame height the
        subject fills decides the shot size."""
        self._require(); f = float(subject_fraction)
        if f <= 0: raise MovingImageRefused("subject fraction must be positive")
        for name, (rng, framing, _g, _fl) in SHOT_TYPES.items():
            if rng[0] <= f < rng[1] or (name == "extreme_close" and f >= rng[0]):
                return {"shot": name, "subject_fraction": f, "framing": framing, "record_type": "measurement", "is_measurement": True, "live_proven": False}
        return {"shot": "UNKNOWN", "subject_fraction": f, "note": "fraction fits no carried shot size", "live_proven": False}
    def coverage_plan(self, scene):
        self._require(); s = str(scene or "").strip().lower()
        if s not in COVERAGE: raise MovingImageRefused(f"unknown coverage scene {scene!r}")
        shots, guidance = COVERAGE[s]
        return {"scene": s, "required_shots": list(shots), "guidance": guidance, "live_proven": False}
    def check_coverage(self, scene, shots_taken):
        """Grade a shot list against the coverage a scene needs:
        missing coverage is named, never assumed present."""
        self._require(); plan = self.coverage_plan(scene)
        taken = [str(s).strip().lower() for s in (shots_taken or []) if str(s).strip()]
        if not taken: raise MovingImageRefused("checking coverage needs the shots taken - refusing to grade from nothing")
        missing = [s for s in plan["required_shots"] if s not in taken]
        extra = sorted(set(taken) - set(plan["required_shots"]))
        rec = {"scene": plan["scene"], "required": plan["required_shots"], "taken": taken,
            "missing": missing, "extra": extra, "complete": not missing,
            "verdict": "coverage complete" if not missing else "coverage incomplete - missing named, never assumed",
            "record_type": "assessment", "is_measurement": False, "live_proven": False}
        if len(self.assessments) >= int(self.config.max_results): raise MovingImageRefused("assessment count exceeds configured max_results")
        self.assessments.append(rec); self._log("coverage_checked", scene=plan["scene"], complete=not missing)
        return rec
    # --- animation principles as keyframe knowledge ---
    def animation_principle(self, name):
        self._require(); n = str(name or "").strip().lower()
        if n not in ANIMATION_PRINCIPLES: raise MovingImageRefused(f"unknown animation principle {name!r}")
        vocab, guidance, failures = ANIMATION_PRINCIPLES[n]
        return {"principle": n, "vocabulary": list(vocab), "keyframe_guidance": guidance, "failure_signs": list(failures), "live_proven": False}
    def sample_keyframes(self, start, end, frames, easing="slow_in_slow_out"):
        """Computed keyframe spacing: values between two keys under
        an easing - the slow-in/slow-out clustering made numeric."""
        self._require(); n = int(frames)
        if n < 2: raise MovingImageRefused("sampling keyframes needs at least 2 frames")
        vals = [round(float(start) + (float(end) - float(start)) * ease_value(easing, i / (n - 1)), 4) for i in range(n)]
        return {"start": float(start), "end": float(end), "frames": n, "easing": easing, "values": vals,
            "record_type": "measurement", "is_measurement": True, "live_proven": False}
    def timing(self, seconds=None, frames=None, fps=24.0, on="ones"):
        self._require()
        if on not in ("ones", "twos"): raise MovingImageRefused("animation is shot on ones or twos")
        step = 1 if on == "ones" else 2
        if seconds is not None:
            total = frames_for_duration(seconds, fps)
            return {"seconds": float(seconds), "fps": float(fps), "on": on, "frames": total, "drawings": math.ceil(total / step), "live_proven": False}
        if frames is not None:
            return {"frames": int(frames), "fps": float(fps), "on": on, "seconds": duration_for_frames(frames, fps), "drawings": math.ceil(int(frames) / step), "live_proven": False}
        raise MovingImageRefused("timing needs seconds or frames")
    # --- cartooning workflows ---
    def cartooning_workflow(self, name):
        self._require(); n = str(name or "").strip().lower()
        if n not in CARTOONING_WORKFLOWS: raise MovingImageRefused(f"unknown cartooning workflow {name!r}")
        vocab, guidance, failures = CARTOONING_WORKFLOWS[n]
        return {"workflow": n, "vocabulary": list(vocab), "guidance": guidance, "failure_signs": list(failures), "live_proven": False}
    def onion_skin(self, neighbours=2, base_opacity=0.5):
        """Ghost stack computed: each neighbour back fades by half."""
        self._require(); k = int(neighbours)
        if not (1 <= k <= 8): raise MovingImageRefused("onion-skin neighbours out of bounds 1..8")
        if not (0.0 < float(base_opacity) <= 1.0): raise MovingImageRefused("base_opacity out of (0,1]")
        ghosts = [round(float(base_opacity) * (0.5 ** i), 4) for i in range(k)]
        return {"neighbours": k, "ghost_opacities": ghosts, "record_type": "measurement", "is_measurement": True, "live_proven": False}
    # --- stop-motion discipline ---
    def stop_motion_rule(self, name):
        self._require(); n = str(name or "").strip().lower()
        if n not in STOP_MOTION: raise MovingImageRefused(f"unknown stop-motion discipline {name!r}")
        vocab, guidance, failures = STOP_MOTION[n]
        return {"discipline": n, "vocabulary": list(vocab), "guidance": guidance, "failure_signs": list(failures), "live_proven": False}
    def frame_increment(self, total_distance, frames):
        """Per-frame displacement computed: distance / frames, with
        the evenness the discipline demands stated as the contract."""
        self._require(); n = int(frames)
        if n < 1: raise MovingImageRefused("a move needs at least one frame")
        step = round(float(total_distance) / n, 4)
        return {"total_distance": float(total_distance), "frames": n, "increment_per_frame": step,
            "note": "every frame advances by exactly this increment; uneven steps limp, oversized steps strobe",
            "record_type": "measurement", "is_measurement": True, "live_proven": False}
    def light_consistency(self, luminance_samples):
        """Flicker/drift computed from frame luminance samples:
        spread and step-to-step jumps graded, never eyeballed."""
        self._require(); xs = [float(x) for x in (luminance_samples or [])]
        if len(xs) < 2: raise MovingImageRefused("light consistency needs at least two luminance samples")
        mean = sum(xs) / len(xs); spread = round(max(xs) - min(xs), 4)
        max_step = round(max(abs(b - a) for a, b in zip(xs, xs[1:])), 4)
        rel = round(spread / mean, 4) if mean > 0 else None
        grade = "consistent" if rel is not None and rel <= 0.02 else "drift" if rel is not None and rel <= 0.08 else "flicker"
        return {"samples": len(xs), "mean_luminance": round(mean, 4), "spread": spread, "max_step": max_step,
            "relative_spread": rel, "grade": grade,
            "guidance": "Lock exposure and light; re-shoot rather than grade around flicker." if grade != "consistent" else "Light held across the take.",
            "record_type": "measurement", "is_measurement": True, "live_proven": False}
    def vocabulary(self, area=None):
        books = {"editing": EDITING_GRAMMAR, "animation": ANIMATION_PRINCIPLES, "cartooning": CARTOONING_WORKFLOWS, "stop_motion": STOP_MOTION}
        out = {}
        for a, book in books.items():
            if area and a != area: continue
            out[a] = sorted({t for v, _g, _f in book.values() for t in v})
        if not area or area == "shots":
            out["shots"] = sorted({n for n in list(SHOT_TYPES) + list(SPECIAL_SHOTS)})
        return out
    # --- proof ---
    def prove_knowledge(self):
        self._require(); recs = []
        def add(kind, name, checks):
            gaps = tuple(g for g, bad in checks if bad)
            recs.append(self.book.put({"name": f"{kind}:{name}", "kind": kind, "status": "PASS" if not gaps else "GAP", "gaps": [f"missing {g}" for g in gaps], "live_proven": False}))
        for name, (vocab, guidance, failures) in sorted(EDITING_GRAMMAR.items()):
            add("editing", name, (("vocabulary", not vocab), ("guidance", not guidance), ("failure_signs", not failures)))
        for name, (rng, framing, guidance, failures) in sorted(SHOT_TYPES.items()):
            add("shot", name, (("fraction_range", not (rng and rng[0] < rng[1])), ("framing", not framing), ("guidance", not guidance), ("failure_signs", not failures)))
        for name, (guidance, failures) in sorted(SPECIAL_SHOTS.items()):
            add("special_shot", name, (("guidance", not guidance), ("failure_signs", not failures)))
        for name, (shots, guidance) in sorted(COVERAGE.items()):
            add("coverage", name, (("required_shots", not shots), ("guidance", not guidance)))
        for name, (vocab, guidance, failures) in sorted(ANIMATION_PRINCIPLES.items()):
            add("animation", name, (("vocabulary", not vocab), ("guidance", not guidance), ("failure_signs", not failures)))
        for name, (vocab, guidance, failures) in sorted(CARTOONING_WORKFLOWS.items()):
            add("cartooning", name, (("vocabulary", not vocab), ("guidance", not guidance), ("failure_signs", not failures)))
        for name, (vocab, guidance, failures) in sorted(STOP_MOTION.items()):
            add("stop_motion", name, (("vocabulary", not vocab), ("guidance", not guidance), ("failure_signs", not failures)))
        self._log("knowledge_proved", entries=len(recs), gaps=self.book.gaps())
        return recs
    def state(self):
        return {"mechanism": MECHANISM, "areas": list(AREAS), "editing_techniques": len(EDITING_GRAMMAR),
            "shot_sizes": len(SHOT_TYPES), "special_shots": len(SPECIAL_SHOTS), "coverage_patterns": len(COVERAGE),
            "animation_principles": ANIMATION_COUNT, "cartooning_workflows": len(CARTOONING_WORKFLOWS),
            "stop_motion_disciplines": len(STOP_MOTION), "book_entries": len(self.book.entries),
            "gap_entries": self.book.gaps(), "assessments": len(self.assessments),
            "min_confidence": float(self.config.min_confidence), "live_proven": False}
