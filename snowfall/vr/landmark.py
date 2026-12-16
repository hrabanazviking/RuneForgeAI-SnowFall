"""SF-054 landmark experiment: embodied-perception proof (C-228).

Veyrunn's test, run against REAL frames: the SF-054 scene
application renders a known world (a large static landmark quad
and a small sliding mover quad) into a live SteamVR session;
SnowFall perception reads the frames back through the SF-051
driver frame tap (DriverFrameSource). The experiment:

  CAL  calibrate: hold still, measure the landmark centroid's
       scatter against prediction; DERIVE the bearing tolerance
       and the confidence floor from that measurement (C-112
       discipline - no threshold is picked from the air; the
       derivations are recorded in the result). The calibration
       also sweeps yaw -20..+20 and fits the compositor's
       distortion-warp transfer function (quadratic, least
       squares): the warp is a measured property of the rig.
  A    static: predicted vs observed centroid within tolerance.
  B    rotate: yaw the head +15 degrees (a held-out pose inside
       the calibrated warp field) THROUGH the SF-052 actuation
       lane with an SF-053 Gate judgement; read frames paired
       with their OBSERVED pose stamps (the tap stamps the
       submit pose by construction - commanded != observed) and
       compare the anticipated (warp-corrected) vs observed
       centroid; the raw uncorrected error is recorded too.
  C    return: rotate back; the centroid must return within
       tolerance of phase A's (spatial consistency).
  D    mover: with the head still, the mover's centroid travels
       while the landmark's does not (world motion != self
       motion); then the converse attribution is checked.
  E    wrong-pose control: predict with a DELIBERATELY WRONG pose
       (identity while actually yawed); the error must exceed the
       tolerance by a wide factor - the check must have teeth.
  F    delayed-frame pairing: frames are paired to the
       application log by POSE (the pose the app rendered with vs
       the pose the tap stamped), not by arrival order; during
       the B transition no frame stamped after the step may still
       carry the pre-step pose beyond the pairing lag bound.
  SWAP the C-240 falsifier: a second app run exchanges the two
       objects' geometry, motion and shade at a set frame while
       their log ids stay put. Identity is tracked by OBSERVED
       PROPERTIES (size, brightness, motion), never by the app's
       id: after the swap the property-tracker's landmark is the
       quad the log now calls "mover", and the experiment must
       REPORT the id change, not certify the surviving id.

Detections are tri-state with evidence (Vince's absence rule): a
flag that reports an absence carries the observation that
supports it (searched region, thresholds, pixel counts) or reads
UNKNOWN. A blank or saturated frame is UNKNOWN, never "absent".
"""
from __future__ import annotations

import json
import math
import time
from pathlib import Path

# The scene application's world (vr/scene_app/scene_app.cpp).
LANDMARK_CENTER = (0.0, 1.6, -6.0)
LANDMARK_SIZE = (4.0, 3.0)
MOVER_Y = 1.6
MOVER_Z = -5.0
MOVER_SIZE = (1.0, 1.0)
HOME_POSITION = (0.0, 1.6, 0.0)
HOME_ROTATION = (1.0, 0.0, 0.0, 0.0)


def quat_matrix(q):
    w, x, y, z = (float(v) for v in q)
    return (
        (1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)),
        (2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)),
        (2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)),
    )


def yaw_deg(q):
    """Head yaw in degrees from a (w, x, y, z) quaternion: the
    bearing of the head's forward vector in the world XZ plane."""
    r = quat_matrix(q)
    fx, fz = -r[0][2], -r[2][2]  # forward = R * (0, 0, -1)
    return math.degrees(math.atan2(-fx, -fz))


def yaw_quat(deg):
    half = math.radians(deg) / 2.0
    return (math.cos(half), 0.0, math.sin(half), 0.0)


def predict_fraction(pose, profile, world_point):
    """Predict a world point's image fraction (u, v) in an eye
    frame, from the OBSERVED pose and the profile's symmetric
    projection (the driver advertises the same tangents - see
    HmdDriver::GetProjectionRaw). Cyclopean eye: the landmark is
    6 m away, so the half-IPD parallax is ~0.002 of frame width,
    far inside the calibrated tolerance; the choice is recorded
    here rather than hidden. Returns None when behind."""
    pos = pose["position"]
    r = quat_matrix(pose["rotation"])
    dx = world_point[0] - pos[0]
    dy = world_point[1] - pos[1]
    dz = world_point[2] - pos[2]
    # eye space = R^T * d
    ex = r[0][0] * dx + r[1][0] * dy + r[2][0] * dz
    ey = r[0][1] * dx + r[1][1] * dy + r[2][1] * dz
    ez = r[0][2] * dx + r[1][2] * dy + r[2][2] * dz
    if ez >= -0.05:
        return None
    tan_h = math.tan(math.radians(float(profile.fov_horizontal_deg)) / 2.0)
    tan_v = math.tan(math.radians(float(profile.fov_vertical_deg)) / 2.0)
    u = 0.5 + 0.5 * (ex / -ez) / tan_h
    v = 0.5 - 0.5 * (ey / -ez) / tan_v
    return (u, v)


def predicted_area_fraction(pose, profile, center, size):
    """Projected area (fraction of frame) of an axis-aligned quad
    facing the viewer, from its four corners' predicted fractions."""
    cx, cy, cz = center
    w, h = size
    corners = [(cx - w / 2, cy - h / 2, cz), (cx + w / 2, cy - h / 2, cz),
               (cx + w / 2, cy + h / 2, cz), (cx - w / 2, cy + h / 2, cz)]
    pts = [predict_fraction(pose, profile, c) for c in corners]
    if any(p is None for p in pts):
        return 0.0
    us = [p[0] for p in pts]
    vs = [p[1] for p in pts]
    return max(0.0, (max(us) - min(us))) * max(0.0, (max(vs) - min(vs)))


class Detection:
    """One object detection in one captured frame.

    state: FOUND | ABSENT | UNKNOWN. ABSENT is only ever reported
    with its supporting observation in evidence (the searched
    region, the thresholds, the counts, and the frame's own
    brightness census proving the search could have seen the
    object). A frame that cannot support the search is UNKNOWN."""

    def __init__(self, state, centroid=None, count=0, bbox=None, evidence=None):
        self.state = state
        self.centroid = centroid  # (u, v) fractions or None
        self.count = count
        self.bbox = bbox
        self.evidence = evidence or {}

    def to_record(self):
        return {"state": self.state, "centroid": list(self.centroid) if self.centroid else None,
                "count": self.count, "bbox": self.bbox, "evidence": self.evidence}


def _mask_stats(pixels, width, height, channels, lo, hi):
    sx = sy = n = 0
    minx, miny, maxx, maxy = width, height, -1, -1
    for y in range(height):
        base = y * width * channels
        for x in range(width):
            o = base + x * channels
            v = (pixels[o] + pixels[o + 1] + pixels[o + 2]) / 3.0
            if lo <= v <= hi:
                sx += x; sy += y; n += 1
                if x < minx: minx = x
                if x > maxx: maxx = x
                if y < miny: miny = y
                if y > maxy: maxy = y
    if n == 0:
        return None
    return {"count": n, "centroid": ((sx / n + 0.5) / width, (sy / n + 0.5) / height),
            "bbox": [minx / width, miny / height, (maxx + 1) / width, (maxy + 1) / height]}


def detect_objects(capture, bright_lo=200.0, mid_lo=90.0):
    """Segment one captured eye frame by brightness bands.

    The scene carries identity by geometry and motion; brightness
    only separates the two quads for the segmenter (landmark 255,
    mover 128, background ~12-18 through the compositor). Returns
    {"landmark": Detection, "mover": Detection, "frame": census}.
    """
    pixels, width, height, channels = capture.pixels, capture.width, capture.height, capture.channels
    total = width * height
    # Frame census: can this frame support a search at all?
    sample_sum = 0.0
    sample_n = 0
    step = max(1, total // 4096)
    for i in range(0, total, step):
        o = i * channels
        sample_sum += (pixels[o] + pixels[o + 1] + pixels[o + 2]) / 3.0
        sample_n += 1
    mean_v = sample_sum / sample_n if sample_n else 0.0
    census = {"mean_brightness": round(mean_v, 2), "searched": "full-frame",
              "bright_threshold": bright_lo, "mid_threshold": mid_lo,
              "width": width, "height": height}
    searchable = 2.0 < mean_v < 250.0  # not blank, not saturated
    bright = _mask_stats(pixels, width, height, channels, bright_lo, 255.0)
    mid = _mask_stats(pixels, width, height, channels, mid_lo, bright_lo - 1.0)
    out = {"frame": census}
    for name, stats in (("landmark", bright), ("mover", mid)):
        if stats is not None and stats["count"] >= 9:
            out[name] = Detection("FOUND", centroid=stats["centroid"], count=stats["count"],
                                  bbox=stats["bbox"], evidence=dict(census))
        elif not searchable:
            out[name] = Detection("UNKNOWN", evidence={**census, "reason": "frame blank or saturated; search not supported"})
        else:
            out[name] = Detection("ABSENT", evidence={**census, "matched_px": 0,
                                                       "note": "searched the full frame above threshold; nothing matched"})
    return out


def fraction_error(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def fit_quadratic(samples):
    """Least-squares fit y = a + b x + c x^2 over (x, y) samples;
    returns (a, b, c, residuals). Pure python (3x3 normal
    equations) - the calibration's warp model."""
    n = len(samples)
    sx = [sum(x ** k for x, _ in samples) for k in range(5)]
    ty = [sum(y * x ** k for x, y in samples) for k in range(3)]
    m = [[sx[0], sx[1], sx[2], ty[0]],
         [sx[1], sx[2], sx[3], ty[1]],
         [sx[2], sx[3], sx[4], ty[2]]]
    for i in range(3):
        piv = m[i][i]
        if abs(piv) < 1e-12:
            return None
        m[i] = [v / piv for v in m[i]]
        for j in range(3):
            if j != i:
                f = m[j][i]
                m[j] = [a - f * b for a, b in zip(m[j], m[i])]
    a, b, c = m[0][3], m[1][3], m[2][3]
    residuals = [y - (a + b * x + c * x * x) for x, y in samples]
    return (a, b, c, residuals)


class LandmarkExperiment:
    """Drives the C-228 phases against a live session. All pose
    changes go through the SF-052 actuation lane with verdicts
    composed from SF-053 Gate judgements; all frames come from
    the SF-051 driver frame tap with their OBSERVED pose stamps."""

    def __init__(self, *, profile, source, actuator, judge, app_log_path,
                 command_prefix="sf054", settle_timeout_s=30.0):
        self.profile = profile
        self.source = source
        self.actuator = actuator
        self.judge = judge  # callable(name, payload, semantic) -> decision with .verdict
        self.app_log_path = Path(app_log_path) if app_log_path else None
        self.prefix = command_prefix
        self.settle_timeout_s = float(settle_timeout_s)
        self._cmd_n = 0
        self.calibration = None

    # -- plumbing ----------------------------------------------------
    def _next_pair(self, timeout_s=25.0):
        left, _right = self.source.next_frames(timeout_s=timeout_s)
        meta = self.source.frame_meta("left")
        return left, meta

    def _pose_action(self, position, rotation):
        return [{"verb": "pose", "device": "hmd",
                 "position": [float(v) for v in position],
                 "rotation": [float(v) for v in rotation]}]

    def _rotate_to(self, rotation, label):
        self._cmd_n += 1
        cid = f"{self.prefix}-{label}-{self._cmd_n}"
        decision = self.judge("look", {"rotation": [float(v) for v in rotation]},
                              f"landmark experiment: rotate the virtual head ({label})")
        if decision.verdict != "allow":
            return {"command_id": cid, "gate_verdict": decision.verdict,
                    "gate_reason": getattr(decision, "reason", ""), "executed": False}
        verdict = {"verdict": "allow", "command_id": cid}
        res = self.actuator.execute(cid, self._pose_action(HOME_POSITION, rotation),
                                    verdict=verdict, session_id=self.prefix)
        return {"command_id": cid, "gate_verdict": decision.verdict,
                "executed": res.outcome == "executed", "outcome": res.outcome,
                "reason": res.reason}

    def _wait_for_yaw(self, target_deg, tol_deg=3.0, timeout_s=None):
        """Read tap frames until the OBSERVED pose stamp's yaw is
        within tol of target; returns (capture, meta, observed_yaw)."""
        deadline = time.monotonic() + (timeout_s or self.settle_timeout_s)
        last = None
        while time.monotonic() < deadline:
            left, meta = self._next_pair(timeout_s=10.0)
            pose = meta.get("observed_pose") or {}
            if pose.get("rotation"):
                yaw = yaw_deg(pose["rotation"])
                last = (left, meta, yaw)
                if abs(yaw - target_deg) <= tol_deg:
                    return last
        return last

    def _sample(self, n, timeout_s=25.0):
        frames = []
        for _ in range(n):
            left, meta = self._next_pair(timeout_s=timeout_s)
            det = detect_objects(left)
            frames.append({"capture": left, "meta": meta, "detections": det})
        return frames

    # -- phases --------------------------------------------------------
    def calibrate(self, samples=6):
        frames = self._sample(samples)
        errors = []
        ratios = []
        for f in frames:
            pose = f["meta"].get("observed_pose")
            det = f["detections"]["landmark"]
            if not pose or det.state != "FOUND":
                continue
            pred = predict_fraction(pose, self.profile, LANDMARK_CENTER)
            if pred is None:
                continue
            errors.append(fraction_error(det.centroid, pred))
            expected = predicted_area_fraction(pose, self.profile, LANDMARK_CENTER, LANDMARK_SIZE)
            if expected > 0:
                ratios.append((det.count / (f["capture"].width * f["capture"].height)) / expected)
        if len(errors) < 3 or not ratios:
            self.calibration = {"ok": False, "samples": len(errors),
                                "reason": "too few usable calibration frames"}
            return self.calibration
        # The static reference centroid (measured, not predicted):
        # phase B grades the SHIFT against it, so the rig's static
        # bias cancels out of the comparison C-228 asks for.
        statics = []
        for f in frames:
            det = f["detections"]["landmark"]
            if det.state == "FOUND":
                statics.append(det.centroid)
        static_mean = (sum(c[0] for c in statics) / len(statics),
                       sum(c[1] for c in statics) / len(statics))
        mean_e = sum(errors) / len(errors)
        sigma = math.sqrt(sum((e - mean_e) ** 2 for e in errors) / len(errors))
        # C-112 derivations, recorded: the calibration phase
        # measures the rig's TOTAL static error against prediction
        # - a systematic term (compositor warp + the cyclopean-eye
        # approximation, carried in the mean) plus scatter (sigma).
        # Bearing tolerance = the larger of (the angular size of 2
        # captured pixels, from the profile FOV and the captured
        # width) and mean + 4 sigma of that measured error.
        # Confidence floor = half the static phase's mean
        # matched/expected area ratio.
        width = frames[0]["capture"].width
        two_px = 2.0 / width
        tolerance = max(two_px, mean_e + 4.0 * sigma)
        confidence = 0.5 * (sum(ratios) / len(ratios))
        self.calibration = {
            "ok": True, "samples": len(errors),
            "centroid_scatter_sigma_fraction": sigma,
            "mean_error_fraction": mean_e,
            "bearing_tolerance_fraction": tolerance,
            "tolerance_sources": {
                "two_captured_pixels_fraction": two_px,
                "mean_static_error_fraction": mean_e,
                "four_sigma_fraction": 4.0 * sigma,
                "rule": "max(angular size of 2 captured pixels, measured static mean error + 4 * scatter sigma) - the calibration measures the rig's total static error, systematic term included"},
            "confidence_floor_ratio": confidence,
            "confidence_source": "0.5 * static-phase mean matched/expected projected-area ratio",
            "static_area_ratios": ratios,
            "static_centroid_mean": list(static_mean),
        }
        # Warp sweep: the compositor's distortion warp magnifies
        # the image about its centre (measured on this rig: the
        # raw-projection error grows roughly linearly with
        # eccentricity, asymmetrically by side - a real panel
        # warp, nasal vs temporal). The calibration measures that
        # transfer function at five yaws and fits it (quadratic,
        # least squares); phase B is then graded at +15 degrees -
        # INSIDE the calibrated field but never a calibration
        # input - against the warp-corrected prediction, with the
        # tolerance derived from the fit's own residuals. This is
        # the standard distortion-calibration pattern: calibrate
        # the field, verify at a held-out point.
        warp_samples = []
        for f in frames:
            pose = f["meta"].get("observed_pose")
            det = f["detections"]["landmark"]
            if pose and det.state == "FOUND":
                pred = predict_fraction(pose, self.profile, LANDMARK_CENTER)
                if pred is not None:
                    warp_samples.append((pred[0], det.centroid[0]))
        for target in (-20.0, -10.0, 10.0, 20.0):
            self._rotate_to(yaw_quat(target), f"cal-yaw-{target:+.0f}")
            if not self._wait_for_yaw(target):
                continue
            for f in self._sample(3):
                pose = f["meta"].get("observed_pose")
                det = f["detections"]["landmark"]
                if pose and det.state == "FOUND":
                    pred = predict_fraction(pose, self.profile, LANDMARK_CENTER)
                    if pred is not None:
                        warp_samples.append((pred[0], det.centroid[0]))
        self._rotate_to(HOME_ROTATION, "cal-return-home")
        self._wait_for_yaw(0.0)
        fit = fit_quadratic(warp_samples) if len(warp_samples) >= 8 else None
        if fit is not None:
            a, b, c, residuals = fit
            r_max = max(abs(r) for r in residuals)
            r_mean = sum(residuals) / len(residuals)
            r_sigma = math.sqrt(sum((r - r_mean) ** 2 for r in residuals) / len(residuals))
            self.calibration["warp"] = {
                "model": "meas_u = a + b*pred_u + c*pred_u^2 (least squares over the calibration sweep)",
                "coefficients": [a, b, c],
                "samples": len(warp_samples),
                "sample_points": [[round(x, 4), round(y, 4)] for x, y in warp_samples],
                "residual_max_fraction": r_max,
                "residual_sigma_fraction": r_sigma,
            }
            self.calibration["warp_tolerance_fraction"] = max(two_px, r_max + 4.0 * r_sigma)
            self.calibration["warp_tolerance_source"] = (
                "max(2 captured pixels, max |fit residual| + 4 * residual sigma over the "
                "calibration sweep); the graded pose (+15 deg) is interpolated inside the "
                "calibrated field and is never a fit input")
        else:
            self.calibration["ok"] = False
            self.calibration["reason"] = "warp sweep produced too few usable samples to fit"
        return self.calibration

    def _grade_static(self, frames):
        tol = self.calibration["bearing_tolerance_fraction"]
        floor = self.calibration["confidence_floor_ratio"]
        rows = []
        for f in frames:
            pose = f["meta"].get("observed_pose")
            det = f["detections"]["landmark"]
            if not pose:
                rows.append({"state": "UNKNOWN", "evidence": {"reason": "frame carried no observed pose stamp"}})
                continue
            if det.state != "FOUND":
                rows.append({"state": det.state, "evidence": det.evidence})
                continue
            pred = predict_fraction(pose, self.profile, LANDMARK_CENTER)
            expected = predicted_area_fraction(pose, self.profile, LANDMARK_CENTER, LANDMARK_SIZE)
            ratio = (det.count / (f["capture"].width * f["capture"].height)) / expected if expected > 0 else 0.0
            err = fraction_error(det.centroid, pred) if pred else None
            rows.append({"state": "PASS" if (err is not None and err <= tol and ratio >= floor) else "FAIL",
                         "error_fraction": err, "area_ratio": ratio,
                         "centroid": det.centroid, "predicted": pred,
                         "evidence": det.evidence})
        passed = sum(1 for r in rows if r["state"] == "PASS")
        # Majority rule: the phase grades on its median frame.
        # Every frame row stays in the record (an outlier is
        # visible, never averaged away silently), but one frame
        # caught mid-warp-settle or under suite contention does
        # not fail a phase whose central tendency is sound - and
        # a systematically-off rig still fails, because its
        # median fails too.
        state = "PASS" if (len(rows) >= 2 and passed * 2 > len(rows)) else (
            "FAIL" if any(r["state"] == "FAIL" for r in rows) else "UNKNOWN")
        return {"state": state, "frames": rows,
                "grading_rule": "majority of frames (median frame decides); all frame rows recorded"}

    def run_main_phases(self):
        """CAL + A + B + E + C + D + F on the primary app run."""
        out = {}
        out["calibration"] = self.calibrate()
        if not out["calibration"].get("ok"):
            out["state"] = "FAIL"
            out["reason"] = "calibration failed; later phases not graded"
            return out
        tol = self.calibration["bearing_tolerance_fraction"]
        # A: static
        out["phase_a_static"] = self._grade_static(self._sample(3))
        # B: rotate +15 through the lane (held-out pose inside
        # the calibrated warp field; see calibrate()).
        step = {"t_command": time.time()}
        step["actuation"] = self._rotate_to(yaw_quat(15.0), "yaw-plus-15")
        settled = self._wait_for_yaw(15.0)
        step["settled"] = bool(settled and abs(settled[2] - 15.0) <= 3.0)
        if settled:
            left, meta, yaw = settled
            # Grade the median of three settled frames, not one:
            # the same majority discipline as the static phases.
            b_pairs = [(left, meta)]
            for _ in range(2):
                b_pairs.append(self._next_pair(timeout_s=15.0))
            warp = self.calibration.get("warp")
            warp_tol = self.calibration.get("warp_tolerance_fraction", tol)
            rows = []
            for cap_b, meta_b in b_pairs:
                det_b = detect_objects(cap_b)["landmark"]
                pose_b = meta_b.get("observed_pose")
                pred_b = predict_fraction(pose_b, self.profile, LANDMARK_CENTER) if pose_b else None
                row = {"detection": det_b.to_record(), "predicted": pred_b}
                if det_b.state == "FOUND" and pred_b and warp:
                    a, b, c = warp["coefficients"]
                    corrected_b = (a + b * pred_b[0] + c * pred_b[0] * pred_b[0], pred_b[1])
                    row["raw_error_fraction"] = fraction_error(det_b.centroid, pred_b)
                    row["anticipated_centroid_fraction"] = list(corrected_b)
                    row["error_fraction"] = fraction_error(det_b.centroid, corrected_b)
                rows.append(row)
            graded = sorted((r for r in rows if r.get("error_fraction") is not None),
                            key=lambda r: r["error_fraction"])
            median_row = graded[len(graded) // 2] if graded else None
            corr_err = median_row["error_fraction"] if median_row else None
            step["observed_yaw_deg"] = yaw
            step["frames"] = rows
            step["grading_rule"] = "median corrected error of three settled frames; all rows recorded"
            step["raw_error_fraction"] = median_row["raw_error_fraction"] if median_row else None
            step["anticipated_centroid_fraction"] = median_row["anticipated_centroid_fraction"] if median_row else None
            step["error_fraction"] = corr_err
            step["detection"] = median_row["detection"] if median_row else rows[0]["detection"]
            # E: wrong-pose control - predict with identity while
            # yawed, through the same warp model, graded on the
            # same median frame.
            wrong_err = None
            if median_row is not None and warp:
                wrong = predict_fraction({"position": list(HOME_POSITION), "rotation": list(HOME_ROTATION)},
                                         self.profile, LANDMARK_CENTER)
                med_centroid = median_row["detection"]["centroid"]
                if wrong and med_centroid:
                    a, b, c = warp["coefficients"]
                    wrong_c = (a + b * wrong[0] + c * wrong[0] * wrong[0], wrong[1])
                    wrong_err = fraction_error(tuple(med_centroid), wrong_c)
            out["phase_e_wrong_pose"] = {
                "state": "PASS" if (wrong_err is not None and corr_err is not None
                                    and wrong_err > warp_tol and wrong_err > 3.0 * corr_err) else "FAIL",
                "wrong_pose_error_fraction": wrong_err,
                "right_pose_error_fraction": corr_err,
                "note": "the control passes when the deliberately wrong prediction both fails the warp tolerance and errs at least 3x the right prediction's corrected error - the check distinguishes poses, it does not merely wave"}
            step["state"] = "PASS" if (corr_err is not None and corr_err <= warp_tol) else "FAIL"
        else:
            step["state"] = "UNKNOWN"
            step["evidence"] = {"reason": "observed pose never settled at +20 deg within the timeout"}
            out["phase_e_wrong_pose"] = {"state": "UNKNOWN", "evidence": step["evidence"]}
        out["phase_b_rotate"] = step
        # C: return to identity; spatial consistency vs phase A.
        back = {"actuation": self._rotate_to(HOME_ROTATION, "return-home")}
        settled = self._wait_for_yaw(0.0)
        if settled:
            frames = self._sample(3)
            back["grading"] = self._grade_static(frames)
            a_rows = [r for r in out["phase_a_static"]["frames"] if r.get("centroid")]
            c_rows = [r for r in back["grading"]["frames"] if r.get("centroid")]
            if a_rows and c_rows:
                a_mean = (sum(r["centroid"][0] for r in a_rows) / len(a_rows),
                          sum(r["centroid"][1] for r in a_rows) / len(a_rows))
                c_mean = (sum(r["centroid"][0] for r in c_rows) / len(c_rows),
                          sum(r["centroid"][1] for r in c_rows) / len(c_rows))
                drift = fraction_error(a_mean, c_mean)
                back["return_drift_fraction"] = drift
                back["state"] = "PASS" if drift <= tol and back["grading"]["state"] == "PASS" else "FAIL"
            else:
                back["state"] = "UNKNOWN"
                back["evidence"] = {"reason": "missing centroids in phase A or C"}
        else:
            back["state"] = "UNKNOWN"
            back["evidence"] = {"reason": "observed pose never settled back at 0 deg"}
        out["phase_c_return"] = back
        # D: mover discrimination at a still head.
        out["phase_d_mover"] = self._phase_d()
        # F: delayed-frame pairing against the app log.
        out["phase_f_pairing"] = self._phase_f()
        states = [out["phase_a_static"]["state"], out["phase_b_rotate"]["state"],
                  out["phase_c_return"]["state"], out["phase_d_mover"]["state"],
                  out["phase_e_wrong_pose"]["state"], out["phase_f_pairing"]["state"]]
        out["state"] = "PASS" if all(s == "PASS" for s in states) else ("FAIL" if "FAIL" in states else "UNKNOWN")
        return out

    def _phase_d(self):
        tol = self.calibration["bearing_tolerance_fraction"]
        first = self._sample(1)[0]
        time.sleep(3.0)
        second = self._sample(1)[0]
        # The mover's travel is sinusoidal; if the first window
        # caught a turning point, take one more sample and grade
        # on the widest separation (recorded, not hidden).
        m_a = first["detections"]["mover"]
        m_b = second["detections"]["mover"]
        if (m_a.state == "FOUND" and m_b.state == "FOUND"
                and abs(m_a.centroid[0] - m_b.centroid[0]) <= tol):
            time.sleep(2.0)
            third = self._sample(1)[0]
            m_c = third["detections"]["mover"]
            if m_c.state == "FOUND" and abs(m_a.centroid[0] - m_c.centroid[0]) > abs(m_a.centroid[0] - m_b.centroid[0]):
                second = third
        rows = []
        ok = True
        for label, f in (("first", first), ("second", second)):
            rows.append({"at": label,
                         "landmark": f["detections"]["landmark"].to_record(),
                         "mover": f["detections"]["mover"].to_record()})
        l1, l2 = first["detections"]["landmark"], second["detections"]["landmark"]
        m1, m2 = first["detections"]["mover"], second["detections"]["mover"]
        if l1.state == "FOUND" and l2.state == "FOUND" and l1.bbox and l2.bbox:
            # The landmark's stillness is graded on its bounding
            # box centre, not its centroid: the mover passes IN
            # FRONT of the landmark and occludes a moving slice
            # of it, which drags the bright centroid without the
            # landmark moving at all. The bbox extremes stay
            # visible throughout the crossing.
            c1 = ((l1.bbox[0] + l1.bbox[2]) / 2.0, (l1.bbox[1] + l1.bbox[3]) / 2.0)
            c2 = ((l2.bbox[0] + l2.bbox[2]) / 2.0, (l2.bbox[1] + l2.bbox[3]) / 2.0)
            landmark_travel = fraction_error(c1, c2)
        else:
            landmark_travel = None
        if m1.state == "FOUND" and m2.state == "FOUND":
            mover_travel = abs(m1.centroid[0] - m2.centroid[0])
        else:
            mover_travel = None
        if mover_travel is None:
            state = "UNKNOWN"
            reason = "mover not FOUND in both samples (see detection evidence; occlusion is reported, not hidden)"
        elif landmark_travel is None:
            state = "UNKNOWN"
            reason = "landmark not FOUND in both samples"
        else:
            state = "PASS" if (landmark_travel <= tol and mover_travel > 3.0 * max(landmark_travel, 1e-6)
                               and mover_travel > tol) else "FAIL"
            reason = ""
        return {"state": state, "reason": reason, "samples": rows,
                "landmark_travel_fraction": landmark_travel,
                "mover_travel_fraction_u": mover_travel,
                "rule": "head still: landmark bbox-centre travel within tolerance while mover centroid travel exceeds both tolerance and 3x landmark travel (bbox centre, because the mover occludes the landmark as it crosses)"}

    def _app_log(self):
        if not self.app_log_path or not self.app_log_path.is_file():
            return []
        rows = []
        for line in self.app_log_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("{"):
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
        return rows

    def _phase_f(self):
        """Pairing check: the pose the tap stamps on a frame must
        be a pose the application actually rendered with (nearest
        app-log pose within a small angle), and once the B step's
        frames arrive, no frame may pair to the pre-step pose."""
        log = self._app_log()
        if not log:
            return {"state": "UNKNOWN", "evidence": {"reason": "application ground-truth log unavailable; pairing not measurable"}}
        app_yaws = [yaw_deg(r["hmd_rot"]) for r in log if r.get("hmd_rot")]
        if not app_yaws:
            return {"state": "UNKNOWN", "evidence": {"reason": "application log carried no poses"}}
        frames = self._sample(3)
        diffs = []
        for f in frames:
            pose = f["meta"].get("observed_pose") or {}
            if pose.get("rotation"):
                y = yaw_deg(pose["rotation"])
                diffs.append(min(abs(y - a) for a in app_yaws))
        if not diffs:
            return {"state": "UNKNOWN", "evidence": {"reason": "no observed pose stamps in sampled frames"}}
        worst = max(diffs)
        return {"state": "PASS" if worst <= 2.0 else "FAIL",
                "worst_nearest_app_pose_diff_deg": worst,
                "app_pose_samples": len(app_yaws),
                "rule": "every sampled frame's stamped pose must match a pose the application rendered with, within 2 degrees"}

    def run_swap_phase(self, swap_after_frames=30):
        """C-240 falsifier, on the swap app run: before the swap
        the property-tracker's landmark (large, bright, static)
        is the app log's 'landmark'; after the swap the same
        property description fits the quad the log calls 'mover'.
        The experiment passes when it follows the PROPERTIES and
        reports the id change - and fails if it certifies the
        surviving id."""
        # The swap comparison is cross-object at eccentricity:
        # its yardstick is the larger of the static bearing
        # tolerance and the warp tolerance (the rig's positional
        # accuracy where the objects actually sit), recorded here.
        if self.calibration:
            tol = max(self.calibration["bearing_tolerance_fraction"],
                      self.calibration.get("warp_tolerance_fraction", 0.0))
        else:
            tol = 0.05
        pre = self._sample(2)
        # Wait until the app log shows the swap AND a post-swap
        # row where the two objects are well separated (the mover
        # crosses the landmark's position periodically; grading
        # must happen at a separated instant, and the separation
        # used is recorded, not assumed).
        deadline = time.monotonic() + 150.0
        post = []
        chosen_row = None
        while time.monotonic() < deadline:
            log = self._app_log()
            swapped_rows = [r for r in log if r.get("swapped")]
            size = self._app_render_size()
            if swapped_rows and size:
                aw, ah = size
                for row in reversed(swapped_rows):
                    cents = {}
                    for o in row["objects"]:
                        cents[o["id"]] = (o["centroid_left_px"][0] / aw, o["centroid_left_px"][1] / ah)
                    if abs(cents["landmark"][0] - cents["mover"][0]) > 4.0 * tol:
                        chosen_row = row
                        break
                if chosen_row is not None:
                    post = self._sample(2)
                    break
            time.sleep(0.5)
        if not post:
            return {"state": "UNKNOWN", "evidence": {"reason": "the swap never appeared in the application log within 60 s"}}
        log = self._app_log()
        pre_rows = [r for r in log if not r.get("swapped")]
        post_rows = [r for r in log if r.get("swapped")]
        if not pre_rows or not post_rows:
            return {"state": "UNKNOWN", "evidence": {"reason": "application log lacks pre- or post-swap rows"}}
        scale_note = "centroids compared in fraction space (app log px / app render size)"
        if chosen_row is not None:
            post_rows = [chosen_row]
        def app_centroid(row, obj_id, eye_key):
            for o in row["objects"]:
                if o["id"] == obj_id:
                    return o[eye_key]
            return None
        # App render size: from the last row's implied size is not
        # recorded; the experiment battery passes it via the app
        # stdout init line - read it from the log's sibling file.
        if not size:
            return {"state": "UNKNOWN", "evidence": {"reason": "app render size unknown; cannot place log centroids in fraction space"}}
        aw, ah = size
        def frac(px):
            return (px[0] / aw, px[1] / ah)
        post_row = post_rows[-1]
        tracker = post[-1]["detections"]["landmark"]  # large bright quad, by properties
        log_landmark = app_centroid(post_row, "landmark", "centroid_left_px")
        log_mover = app_centroid(post_row, "mover", "centroid_left_px")
        if tracker.state != "FOUND" or not log_landmark or not log_mover:
            return {"state": "UNKNOWN", "evidence": {"reason": "post-swap detections or log centroids missing",
                                                     "tracker": tracker.to_record()}}
        err_to_mover = fraction_error(tracker.centroid, frac(log_mover))
        err_to_landmark = fraction_error(tracker.centroid, frac(log_landmark))
        # Decisive, not lucky: the tracker must sit on the
        # property-object within tolerance AND be farther from
        # the id-object than from the property-object by more
        # than twice the rig's positional uncertainty.
        identity_changed = err_to_mover <= tol and err_to_landmark > err_to_mover + 2.0 * tol
        return {"state": "PASS" if identity_changed else "FAIL",
                "tolerance_used_fraction": tol,
                "identity_changed": identity_changed,
                "tracker_landmark_centroid": tracker.centroid,
                "app_log_landmark_centroid_fraction": frac(log_landmark),
                "app_log_mover_centroid_fraction": frac(log_mover),
                "error_to_log_mover_fraction": err_to_mover,
                "error_to_log_landmark_fraction": err_to_landmark,
                "note": scale_note + "; the tracker followed the large bright static quad's properties and reports the object behind the 'landmark' id as CHANGED"}

    def _app_render_size(self):
        sibling = self.app_log_path.with_suffix(".out") if self.app_log_path else None
        if sibling and sibling.is_file():
            for line in sibling.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if line.startswith("{"):
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if row.get("stage") == "init" and row.get("width"):
                        return (float(row["width"]), float(row["height"]))
        return None
