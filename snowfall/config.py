"""Single configuration loader for SnowFall (SF-001).

Precedence: built-in defaults < TOML config file < SNOWFALL_* environment.
No network address is hardcoded as a literal in code: the default host is
the name \"localhost\" and every host/port comes from file or environment.
"""
from __future__ import annotations
import json, os, tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path

DEFAULT_MODE = "dry-run"

def default_config_path() -> Path:
    env = os.environ.get("SNOWFALL_CONFIG")
    if env:
        return Path(env).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return base / "snowfall" / "config.toml"

@dataclass
class Config:
    host: str = "localhost"
    port: int = 8765
    mode: str = DEFAULT_MODE
    log_location: str = ""
    provider_planner: str = ""
    provider_decider: str = ""
    provider_realtime: str = ""
    provider_transcriber: str = ""
    hugr_gate_url: str = ""
    brain_command: str = ""
    connect_timeout: float = 3.0
    heartbeat_interval_s: float = 5.0
    heartbeat_missed_limit: int = 3
    install_token: str = ""
    probe_budget_s: float = 5.0
    frame_longest_edge: int = 1280
    frame_keyframe_interval_s: float = 2.0
    frame_fps_desktop: float = 5.0
    frame_fps_live: float = 10.0
    frame_fps_game: float = 60.0
    frame_material_diff: int = 1
    ax_element_cap: int = 150
    command_freshness_window_ms: float = 0.0
    journal_location: str = ""
    gate_timeout_s: float = 5.0
    gate_confirm_expiry_s: float = 60.0
    rulebook_send_countdown_s: float = 8.0
    confirm_prompt_timeout_s: float = 60.0
    provider_planner_endpoint: str = ""
    provider_decider_endpoint: str = ""
    provider_realtime_endpoint: str = ""
    provider_transcriber_endpoint: str = ""
    provider_budget_planner_ms: int = 2000
    provider_budget_decider_ms: int = 750
    provider_budget_realtime_ms: int = 1000
    provider_budget_transcriber_ms: int = 2000
    provider_timeout_s: float = 5.0
    provider_keyring_service: str = "snowfall"
    provider_required_capabilities: str = ""
    provider_preferred_capabilities: str = ""
    instant_commands_enabled: bool = True
    decider_enabled: bool = True
    verify_settle_timeout_s: float = 2.0
    verify_quiescence_s: float = 0.05
    verify_poll_s: float = 0.01
    budget_max_steps: int = 50
    budget_max_replans: int = 5
    budget_max_consecutive_failures: int = 3
    loop_hash_repeat_limit: int = 3
    run_log_location: str = ""
    mode_plan_ttl_s: float = 600.0
    pause_order: str = "takeover_first"
    predicate_requirements: dict | None = None
    mcp_token: str = ""
    mcp_host: str = "localhost"
    mcp_port: int = 8770
    mcp_allow_nonloopback: bool = False
    mcp_tls_cert: str = ""
    mcp_tls_key: str = ""
    client_ptt_binding: str = "Control+Space"
    client_mic_chunk_ms: int = 200
    client_portal_timeout_s: float = 10.0
    client_mic_command: str = ""
    killswitch_fallback_chord: str = "Control+Alt+Escape"
    killswitch_esc_window_s: float = 0.4
    killswitch_esc_hold_s: float = 0.6
    killswitch_preempt_threshold_px: float = 8.0
    voice_frame_ms: int = 20
    voice_interruption_budget_ms: float = 250.0
    voice_live_audio_streaming_enabled: bool = False
    voice_transcriber_stack: str = ""
    voice_endpointing: str = "normal"
    matrix_snapshot_age_guess_ms: float = 2000.0
    matrix_privileged_input_reader: bool = False
    matrix_x11_warning_acknowledged: bool = False
    realtime_session_limit_s: float = 0.0
    realtime_expiry_margin_s: float = 30.0
    realtime_hybrid_enabled: bool = True
    local_voice_wer_threshold: float = 0.2
    local_voice_spoken_replies_enabled: bool = False
    onboarding_stop_budget_ms: float = 500.0
    e2e_fixture_host: str = "localhost"
    e2e_fixture_port: int = 0
    e2e_fixture_root: str = ""
    e2e_compositor: str = ""
    drive_task_run_log: str = ""
    game_proof_stop_budget_ms: float = 50.0
    game_proof_sustained_actions: int = 300
    install_desktop_env: str = "gnome"
    vr_enabled: bool = False
    vr_profile: str = "quest3"
    vr_steamvr_home: str = ""
    vr_driver_dir: str = ""
    vr_control_socket: str = ""
    vr_control_timeout_s: float = 5.0
    vr_session_timeout_s: float = 45.0
    vr_profiles: dict | None = None
    vr_perception_enabled: bool = False
    vr_perception_telemetry_hz: float = 10.0
    vr_perception_frame_budget_ms: float = 0.0
    vr_perception_metadata_ring: int = 240
    vr_actuation_enabled: bool = False
    vr_actuation_stop_budget_ms: float = 100.0
    vr_actuation_freshness_window_ms: float = 0.0
    vr_game_flavoured: bool = False
    vr_frame_socket: str = ""
    vr_frame_max_edge: int = 512
    vr_frame_rate_hz: float = 30.0
    ocr_enabled: bool = True
    ocr_tesseract_binary: str = ""
    ocr_languages: str = "en"
    ocr_min_confidence: float = 0.0
    ocr_coverage_threshold: float = 0.8
    ocr_timeout_s: float = 30.0
    ocr_vision_provider: str = ""
    ocr_vision_endpoint: str = ""
    visual_enabled: bool = True
    visual_min_confidence: float = 0.0
    visual_coverage_threshold: float = 0.8
    visual_timeout_s: float = 30.0
    visual_provider: str = ""
    visual_endpoint: str = ""
    visual_contrast: int = 40
    spatial_enabled: bool = True
    spatial_store_location: str = ""
    spatial_max_regions: int = 512
    spatial_miss_tolerance: int = 2
    spatial_move_threshold_px: int = 1
    spatial_history_per_region: int = 8
    workflow_enabled: bool = True
    workflow_store_location: str = ""
    workflow_max_workflows: int = 256
    workflow_demote_after_failures: int = 3
    workflow_hypothesis_demos: int = 2
    workflow_history_per_workflow: int = 32
    workflow_min_similarity: float = 0.05
    practice_enabled: bool = True
    practice_required_rehearsals: int = 3
    practice_min_completion: float = 1.0
    practice_min_step_accuracy: float = 0.9
    practice_min_targeting_accuracy: float = 0.9
    practice_max_step_ms: float = 30000.0
    practice_history_per_workflow: int = 32
    motor_enabled: bool = True
    motor_game_frame_ms: float = 16.67
    motor_max_pattern_ms: float = 10000.0
    motor_practice_rehearsals: int = 3
    motor_arrival_tolerance: float = 0.02
    motor_tracking_tolerance: float = 0.05
    motor_history_per_pattern: int = 32
    motor_store_location: str = ""
    speed_enabled: bool = True
    speed_min_gain_pct: float = 5.0
    speed_battery_repeats: int = 5
    speed_snapshot_elements: int = 600
    speed_store_location: str = ""
    packs_enabled: bool = True
    packs_directory: str = ""
    clipboard_enabled: bool = True
    clipboard_max_bytes: int = 1048576
    clipboard_history_enabled: bool = True
    clipboard_restore_prior: bool = True
    keyboard_enabled: bool = True
    keyboard_chord_hold_ms: float = 30.0
    keyboard_sequence_delay_ms: float = 40.0
    keyboard_max_sequence_keys: int = 256
    keyboard_require_focus_proof: bool = True
    terminal_enabled: bool = True
    terminal_await_timeout_ms: float = 30000.0
    terminal_poll_interval_ms: float = 5.0
    terminal_max_command_chars: int = 4096
    terminal_require_prompt_proof: bool = True
    movement_enabled: bool = True
    movement_tap_max_ms: float = 200.0
    movement_default_hold_ms: float = 500.0
    movement_max_hold_ms: float = 10000.0
    movement_poll_interval_ms: float = 5.0
    movement_require_release_proof: bool = True
    gamepad_enabled: bool = True
    gamepad_deadzone: float = 0.12
    gamepad_poll_interval_ms: float = 5.0
    gamepad_require_readback_proof: bool = True
    gamepad_fast_lane: bool = True
    gamepad_default_profile: str = "xbox-style"
    mouse_enabled: bool = True
    mouse_step_ms: float = 8.0
    mouse_fitts_a_ms: float = 50.0
    mouse_fitts_b_ms: float = 120.0
    mouse_min_duration_ms: float = 40.0
    mouse_max_duration_ms: float = 2000.0
    mouse_curvature: float = 0.08
    mouse_tolerance_px: float = 2.0
    mouse_require_proof: bool = True
    mouse_drag_slowdown: float = 1.5
    mouse_hover_default_ms: float = 600.0
    mouse_default_accel: str = "flat"
    mouse_compensate_accel: bool = True
    buttons_enabled: bool = True
    buttons_double_click_ms: float = 400.0
    buttons_click_tolerance_px: float = 4.0
    buttons_press_ms: float = 60.0
    buttons_click_gap_ms: float = 90.0
    buttons_wheel_tick_px: float = 48.0
    buttons_wheel_step_ms: float = 16.0
    buttons_smooth_step_ms: float = 16.0
    buttons_require_proof: bool = True
    overlays_enabled: bool = True
    overlays_require_proof: bool = True
    overlays_focus_settle_ms: float = 30.0
    overlays_dismiss_settle_ms: float = 30.0
    overlays_pause_on_overlay: bool = True
    overlays_unknown_policy: str = "escalate"
    escapes_enabled: bool = True
    escapes_require_proof: bool = True
    escapes_esc_window_ms: float = 500.0
    escapes_settle_ms: float = 20.0
    escapes_max_layers: int = 32
    escapes_miss_policy: str = "record_and_refuse"
    atlas_enabled: bool = True
    atlas_require_proof: bool = True
    atlas_store_location: str = ""
    atlas_max_entries: int = 4096
    atlas_steam_seed_enabled: bool = True
    atlas_cross_program_policy: str = "never_assume"
    learning_enabled: bool = True
    learning_require_evidence: bool = True
    learning_practice_rehearsals: int = 1
    learning_cross_program_policy: str = "explicit_only"
    kista_enabled: bool = True
    kista_address: str = ""
    kista_timeout_s: float = 5.0
    kista_require_gate: bool = True
    challenges_enabled: bool = True
    challenges_require_gate: bool = True
    challenges_max_attempts: int = 2
    challenges_min_confidence: float = 0.5
    challenges_escalate_on_attestation: bool = True
    grain_enabled: bool = True
    grain_seed: int = 0
    grain_curvature_jitter: float = 0.35
    grain_speed_jitter: float = 0.15
    grain_micro_correction_px: float = 2.5
    grain_overshoot_px: float = 3.0
    grain_dwell_jitter: float = 0.4
    grain_typing_jitter: float = 0.45
    grain_scroll_jitter: float = 0.3
    unicode_enabled: bool = True
    unicode_require_proof: bool = True
    unicode_max_text_chars: int = 100000
    visual_knowledge_enabled: bool = True
    visual_knowledge_require_proof: bool = True
    visual_knowledge_min_confidence: float = 0.5
    visual_knowledge_max_elements: int = 512
    aesthetic_enabled: bool = True
    aesthetic_require_proof: bool = True
    aesthetic_min_confidence: float = 0.5
    aesthetic_max_findings: int = 64
    aesthetic_min_taste_examples: int = 3
    art_library_enabled: bool = True
    art_library_require_proof: bool = True
    art_library_min_confidence: float = 0.5
    art_library_max_results: int = 64
    moving_image_enabled: bool = True
    moving_image_require_proof: bool = True
    moving_image_min_confidence: float = 0.5
    moving_image_max_results: int = 64
    creative_enabled: bool = True
    creative_require_proof: bool = True
    creative_min_confidence: float = 0.5
    creative_max_results: int = 64
    creative_max_duration_s: float = 120.0
    creative_max_frames: int = 4096
    creative_duration_tolerance_s: float = 0.6
    shapes_enabled: bool = True
    shapes_require_proof: bool = True
    shapes_min_confidence: float = 0.5
    shapes_max_points: int = 10000
    shapes_tie_margin: float = 0.05
    shapes_max_results: int = 64
    motion_enabled: bool = True
    motion_require_proof: bool = True
    motion_min_confidence: float = 0.5
    motion_max_tracks: int = 256
    motion_max_history: int = 512
    motion_gate_distance: float = 50.0
    motion_lost_after_s: float = 2.0
    motion_min_samples: int = 3
    motion_max_horizon_s: float = 10.0
    paths_enabled: bool = True
    paths_require_proof: bool = True
    paths_min_confidence: float = 0.5
    paths_max_paths: int = 256
    paths_max_waypoints: int = 10000
    paths_divergence_distance: float = 10.0
    paths_rejoin_distance: float = 5.0
    paths_turn_penalty: float = 1.0
    threed_enabled: bool = True
    threed_require_proof: bool = True
    threed_min_confidence: float = 0.5
    threed_max_volumes: int = 256
    threed_max_faces: int = 4096
    threed_occlusion_threshold: float = 0.8
    threed_eye_separation: float = 0.064
    threed_focal_length: float = 1.0
    threed_near_plane: float = 0.01
    physics_enabled: bool = True
    physics_require_proof: bool = True
    physics_min_confidence: float = 0.5
    physics_max_bodies: int = 256
    physics_max_steps: int = 100000
    physics_gravity: float = 9.81
    physics_restitution: float = 0.8
    physics_friction: float = 0.1
    physics_veto_tolerance: float = 0.05
    vector_enabled: bool = True
    vector_require_proof: bool = True
    vector_min_confidence: float = 0.5
    vector_max_documents: int = 64
    vector_max_elements: int = 4096
    vector_max_points: int = 200000
    vector_curve_samples: int = 16
    vector_verify_tolerance: float = 0.001
    vector_trace_tolerance: float = 1.5
    vector_default_advance: float = 10.0
    picture_enabled: bool = True
    picture_require_proof: bool = True
    picture_min_confidence: float = 0.5
    picture_max_pictures: int = 64
    picture_max_pixels: int = 4194304
    picture_max_frames: int = 64
    picture_max_bytes: int = 67108864
    picture_lossy_tolerance: float = 24.0
    picture_jpeg_quality: int = 90
    picture_webp_quality: int = 90
    mind_enabled: bool = True
    mind_require_proof: bool = True
    mind_min_confidence: float = 0.5
    mind_max_persons: int = 64
    mind_max_attributions: int = 4096
    mind_max_journal: int = 10000
    mind_max_evidence: int = 32
    mind_hearsay_cap: float = 0.6
    mind_revision_step: float = 0.1
    metaphysics_enabled: bool = True
    metaphysics_require_proof: bool = True
    metaphysics_min_confidence: float = 0.5
    metaphysics_max_stances: int = 256
    metaphysics_max_journal: int = 10000
    metaphysics_max_evidence: int = 32
    actionjournal_enabled: bool = True
    actionjournal_require_proof: bool = True
    actionjournal_max_entries: int = 100000
    actionjournal_max_audit: int = 10000
    actionjournal_recent_window: int = 20
    def __post_init__(self):
        if not self.log_location:
            state = os.environ.get("XDG_STATE_HOME")
            base = Path(state).expanduser() if state else Path.home() / ".local" / "state"
            self.log_location = str(base / "snowfall" / "snowfall.log")

_ENV_MAP = {
    "SNOWFALL_HOST": ("host", str),
    "SNOWFALL_PORT": ("port", int),
    "SNOWFALL_MODE": ("mode", str),
    "SNOWFALL_LOG_LOCATION": ("log_location", str),
    "SNOWFALL_PROVIDER_PLANNER": ("provider_planner", str),
    "SNOWFALL_PROVIDER_DECIDER": ("provider_decider", str),
    "SNOWFALL_PROVIDER_REALTIME": ("provider_realtime", str),
    "SNOWFALL_PROVIDER_TRANSCRIBER": ("provider_transcriber", str),
    "SNOWFALL_HUGR_GATE_URL": ("hugr_gate_url", str),
    "SNOWFALL_BRAIN_COMMAND": ("brain_command", str),
    "SNOWFALL_HEARTBEAT_INTERVAL_S": ("heartbeat_interval_s", float),
    "SNOWFALL_HEARTBEAT_MISSED_LIMIT": ("heartbeat_missed_limit", int),
    "SNOWFALL_INSTALL_TOKEN": ("install_token", str),
    "SNOWFALL_PROBE_BUDGET_S": ("probe_budget_s", float),
    "SNOWFALL_FRAME_LONGEST_EDGE": ("frame_longest_edge", int),
    "SNOWFALL_FRAME_KEYFRAME_INTERVAL_S": ("frame_keyframe_interval_s", float),
    "SNOWFALL_FRAME_FPS_DESKTOP": ("frame_fps_desktop", float),
    "SNOWFALL_FRAME_FPS_LIVE": ("frame_fps_live", float),
    "SNOWFALL_FRAME_FPS_GAME": ("frame_fps_game", float),
    "SNOWFALL_FRAME_MATERIAL_DIFF": ("frame_material_diff", int),
    "SNOWFALL_AX_ELEMENT_CAP": ("ax_element_cap", int),
    "SNOWFALL_COMMAND_FRESHNESS_WINDOW_MS": ("command_freshness_window_ms", float),
    "SNOWFALL_JOURNAL_LOCATION": ("journal_location", str),
    "SNOWFALL_GATE_TIMEOUT_S": ("gate_timeout_s", float),
    "SNOWFALL_GATE_CONFIRM_EXPIRY_S": ("gate_confirm_expiry_s", float),
    "SNOWFALL_RULEBOOK_SEND_COUNTDOWN_S": ("rulebook_send_countdown_s", float),
    "SNOWFALL_CONFIRM_PROMPT_TIMEOUT_S": ("confirm_prompt_timeout_s", float),
    "SNOWFALL_PROVIDER_PLANNER_ENDPOINT": ("provider_planner_endpoint", str),
    "SNOWFALL_PROVIDER_DECIDER_ENDPOINT": ("provider_decider_endpoint", str),
    "SNOWFALL_PROVIDER_REALTIME_ENDPOINT": ("provider_realtime_endpoint", str),
    "SNOWFALL_PROVIDER_TRANSCRIBER_ENDPOINT": ("provider_transcriber_endpoint", str),
    "SNOWFALL_PROVIDER_BUDGET_PLANNER_MS": ("provider_budget_planner_ms", int),
    "SNOWFALL_PROVIDER_BUDGET_DECIDER_MS": ("provider_budget_decider_ms", int),
    "SNOWFALL_PROVIDER_BUDGET_REALTIME_MS": ("provider_budget_realtime_ms", int),
    "SNOWFALL_PROVIDER_BUDGET_TRANSCRIBER_MS": ("provider_budget_transcriber_ms", int),
    "SNOWFALL_PROVIDER_TIMEOUT_S": ("provider_timeout_s", float),
    "SNOWFALL_PROVIDER_KEYRING_SERVICE": ("provider_keyring_service", str),
    "SNOWFALL_PROVIDER_REQUIRED_CAPABILITIES": ("provider_required_capabilities", str),
    "SNOWFALL_PROVIDER_PREFERRED_CAPABILITIES": ("provider_preferred_capabilities", str),
    "SNOWFALL_INSTANT_COMMANDS_ENABLED": ("instant_commands_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_DECIDER_ENABLED": ("decider_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_VERIFY_SETTLE_TIMEOUT_S": ("verify_settle_timeout_s", float),
    "SNOWFALL_VERIFY_QUIESCENCE_S": ("verify_quiescence_s", float),
    "SNOWFALL_VERIFY_POLL_S": ("verify_poll_s", float),
    "SNOWFALL_BUDGET_MAX_STEPS": ("budget_max_steps", int),
    "SNOWFALL_BUDGET_MAX_REPLANS": ("budget_max_replans", int),
    "SNOWFALL_BUDGET_MAX_CONSECUTIVE_FAILURES": ("budget_max_consecutive_failures", int),
    "SNOWFALL_LOOP_HASH_REPEAT_LIMIT": ("loop_hash_repeat_limit", int),
    "SNOWFALL_RUN_LOG_LOCATION": ("run_log_location", str),
    "SNOWFALL_MODE_PLAN_TTL_S": ("mode_plan_ttl_s", float),
    "SNOWFALL_PAUSE_ORDER": ("pause_order", str),
    "SNOWFALL_PREDICATE_REQUIREMENTS": ("predicate_requirements", lambda v: json.loads(v)),
    "SNOWFALL_MCP_TOKEN": ("mcp_token", str),
    "SNOWFALL_MCP_HOST": ("mcp_host", str),
    "SNOWFALL_MCP_PORT": ("mcp_port", int),
    "SNOWFALL_MCP_ALLOW_NONLOOPBACK": ("mcp_allow_nonloopback", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_MCP_TLS_CERT": ("mcp_tls_cert", str),
    "SNOWFALL_MCP_TLS_KEY": ("mcp_tls_key", str),
    "SNOWFALL_E2E_FIXTURE_HOST": ("e2e_fixture_host", str),
    "SNOWFALL_E2E_FIXTURE_PORT": ("e2e_fixture_port", int),
    "SNOWFALL_E2E_FIXTURE_ROOT": ("e2e_fixture_root", str),
    "SNOWFALL_E2E_COMPOSITOR": ("e2e_compositor", str),
    "SNOWFALL_DRIVE_TASK_RUN_LOG": ("drive_task_run_log", str),
    "SNOWFALL_CLIENT_PTT_BINDING": ("client_ptt_binding", str),
    "SNOWFALL_CLIENT_MIC_CHUNK_MS": ("client_mic_chunk_ms", int),
    "SNOWFALL_CLIENT_PORTAL_TIMEOUT_S": ("client_portal_timeout_s", float),
    "SNOWFALL_CLIENT_MIC_COMMAND": ("client_mic_command", str),
    "SNOWFALL_KILLSWITCH_FALLBACK_CHORD": ("killswitch_fallback_chord", str),
    "SNOWFALL_KILLSWITCH_ESC_WINDOW_S": ("killswitch_esc_window_s", float),
    "SNOWFALL_KILLSWITCH_ESC_HOLD_S": ("killswitch_esc_hold_s", float),
    "SNOWFALL_KILLSWITCH_PREEMPT_THRESHOLD_PX": ("killswitch_preempt_threshold_px", float),
    "SNOWFALL_VOICE_FRAME_MS": ("voice_frame_ms", int),
    "SNOWFALL_VOICE_INTERRUPTION_BUDGET_MS": ("voice_interruption_budget_ms", float),
    "SNOWFALL_VOICE_LIVE_AUDIO_STREAMING_ENABLED": ("voice_live_audio_streaming_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_VOICE_TRANSCRIBER_STACK": ("voice_transcriber_stack", str),
    "SNOWFALL_VOICE_ENDPOINTING": ("voice_endpointing", str),
    "SNOWFALL_REALTIME_SESSION_LIMIT_S": ("realtime_session_limit_s", float),
    "SNOWFALL_REALTIME_EXPIRY_MARGIN_S": ("realtime_expiry_margin_s", float),
    "SNOWFALL_REALTIME_HYBRID_ENABLED": ("realtime_hybrid_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_LOCAL_VOICE_WER_THRESHOLD": ("local_voice_wer_threshold", float),
    "SNOWFALL_LOCAL_VOICE_SPOKEN_REPLIES_ENABLED": ("local_voice_spoken_replies_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_ONBOARDING_STOP_BUDGET_MS": ("onboarding_stop_budget_ms", float),
    "SNOWFALL_GAME_PROOF_STOP_BUDGET_MS": ("game_proof_stop_budget_ms", float),
    "SNOWFALL_GAME_PROOF_SUSTAINED_ACTIONS": ("game_proof_sustained_actions", int),
    "SNOWFALL_INSTALL_DESKTOP_ENV": ("install_desktop_env", str),
    "SNOWFALL_VR_ENABLED": ("vr_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_VR_PROFILE": ("vr_profile", str),
    "SNOWFALL_VR_STEAMVR_HOME": ("vr_steamvr_home", str),
    "SNOWFALL_VR_DRIVER_DIR": ("vr_driver_dir", str),
    "SNOWFALL_VR_CONTROL_SOCKET": ("vr_control_socket", str),
    "SNOWFALL_VR_CONTROL_TIMEOUT_S": ("vr_control_timeout_s", float),
    "SNOWFALL_VR_SESSION_TIMEOUT_S": ("vr_session_timeout_s", float),
    "SNOWFALL_VR_PROFILES": ("vr_profiles", lambda v: json.loads(v)),
    "SNOWFALL_VR_PERCEPTION_ENABLED": ("vr_perception_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_VR_PERCEPTION_TELEMETRY_HZ": ("vr_perception_telemetry_hz", float),
    "SNOWFALL_VR_PERCEPTION_FRAME_BUDGET_MS": ("vr_perception_frame_budget_ms", float),
    "SNOWFALL_VR_PERCEPTION_METADATA_RING": ("vr_perception_metadata_ring", int),
    "SNOWFALL_VR_ACTUATION_ENABLED": ("vr_actuation_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_VR_ACTUATION_STOP_BUDGET_MS": ("vr_actuation_stop_budget_ms", float),
    "SNOWFALL_VR_ACTUATION_FRESHNESS_WINDOW_MS": ("vr_actuation_freshness_window_ms", float),
    "SNOWFALL_VR_GAME_FLAVOURED": ("vr_game_flavoured", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_VR_FRAME_SOCKET": ("vr_frame_socket", str),
    "SNOWFALL_VR_FRAME_MAX_EDGE": ("vr_frame_max_edge", int),
    "SNOWFALL_VR_FRAME_RATE_HZ": ("vr_frame_rate_hz", float),
    "SNOWFALL_MATRIX_SNAPSHOT_AGE_GUESS_MS": ("matrix_snapshot_age_guess_ms", float),
    "SNOWFALL_MATRIX_PRIVILEGED_INPUT_READER": ("matrix_privileged_input_reader", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_MATRIX_X11_WARNING_ACKNOWLEDGED": ("matrix_x11_warning_acknowledged", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_OCR_ENABLED": ("ocr_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_OCR_TESSERACT_BINARY": ("ocr_tesseract_binary", str),
    "SNOWFALL_OCR_LANGUAGES": ("ocr_languages", str),
    "SNOWFALL_OCR_MIN_CONFIDENCE": ("ocr_min_confidence", float),
    "SNOWFALL_OCR_COVERAGE_THRESHOLD": ("ocr_coverage_threshold", float),
    "SNOWFALL_OCR_TIMEOUT_S": ("ocr_timeout_s", float),
    "SNOWFALL_OCR_VISION_PROVIDER": ("ocr_vision_provider", str),
    "SNOWFALL_OCR_VISION_ENDPOINT": ("ocr_vision_endpoint", str),
    "SNOWFALL_VISUAL_ENABLED": ("visual_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_VISUAL_MIN_CONFIDENCE": ("visual_min_confidence", float),
    "SNOWFALL_VISUAL_COVERAGE_THRESHOLD": ("visual_coverage_threshold", float),
    "SNOWFALL_VISUAL_TIMEOUT_S": ("visual_timeout_s", float),
    "SNOWFALL_VISUAL_PROVIDER": ("visual_provider", str),
    "SNOWFALL_VISUAL_ENDPOINT": ("visual_endpoint", str),
    "SNOWFALL_VISUAL_CONTRAST": ("visual_contrast", int),
    "SNOWFALL_SPATIAL_ENABLED": ("spatial_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_SPATIAL_STORE_LOCATION": ("spatial_store_location", str),
    "SNOWFALL_SPATIAL_MAX_REGIONS": ("spatial_max_regions", int),
    "SNOWFALL_SPATIAL_MISS_TOLERANCE": ("spatial_miss_tolerance", int),
    "SNOWFALL_SPATIAL_MOVE_THRESHOLD_PX": ("spatial_move_threshold_px", int),
    "SNOWFALL_SPATIAL_HISTORY_PER_REGION": ("spatial_history_per_region", int),
    "SNOWFALL_WORKFLOW_ENABLED": ("workflow_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_WORKFLOW_STORE_LOCATION": ("workflow_store_location", str),
    "SNOWFALL_WORKFLOW_MAX_WORKFLOWS": ("workflow_max_workflows", int),
    "SNOWFALL_WORKFLOW_DEMOTE_AFTER_FAILURES": ("workflow_demote_after_failures", int),
    "SNOWFALL_WORKFLOW_HYPOTHESIS_DEMOS": ("workflow_hypothesis_demos", int),
    "SNOWFALL_WORKFLOW_HISTORY_PER_WORKFLOW": ("workflow_history_per_workflow", int),
    "SNOWFALL_WORKFLOW_MIN_SIMILARITY": ("workflow_min_similarity", float),
    "SNOWFALL_PRACTICE_ENABLED": ("practice_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_PRACTICE_REQUIRED_REHEARSALS": ("practice_required_rehearsals", int),
    "SNOWFALL_PRACTICE_MIN_COMPLETION": ("practice_min_completion", float),
    "SNOWFALL_PRACTICE_MIN_STEP_ACCURACY": ("practice_min_step_accuracy", float),
    "SNOWFALL_PRACTICE_MIN_TARGETING_ACCURACY": ("practice_min_targeting_accuracy", float),
    "SNOWFALL_PRACTICE_MAX_STEP_MS": ("practice_max_step_ms", float),
    "SNOWFALL_PRACTICE_HISTORY_PER_WORKFLOW": ("practice_history_per_workflow", int),
    "SNOWFALL_MOTOR_ENABLED": ("motor_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_MOTOR_GAME_FRAME_MS": ("motor_game_frame_ms", float),
    "SNOWFALL_MOTOR_MAX_PATTERN_MS": ("motor_max_pattern_ms", float),
    "SNOWFALL_MOTOR_PRACTICE_REHEARSALS": ("motor_practice_rehearsals", int),
    "SNOWFALL_MOTOR_ARRIVAL_TOLERANCE": ("motor_arrival_tolerance", float),
    "SNOWFALL_MOTOR_TRACKING_TOLERANCE": ("motor_tracking_tolerance", float),
    "SNOWFALL_MOTOR_HISTORY_PER_PATTERN": ("motor_history_per_pattern", int),
    "SNOWFALL_MOTOR_STORE_LOCATION": ("motor_store_location", str),
    "SNOWFALL_SPEED_ENABLED": ("speed_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_SPEED_MIN_GAIN_PCT": ("speed_min_gain_pct", float),
    "SNOWFALL_SPEED_BATTERY_REPEATS": ("speed_battery_repeats", int),
    "SNOWFALL_SPEED_SNAPSHOT_ELEMENTS": ("speed_snapshot_elements", int),
    "SNOWFALL_SPEED_STORE_LOCATION": ("speed_store_location", str),
    "SNOWFALL_PACKS_ENABLED": ("packs_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_PACKS_DIRECTORY": ("packs_directory", str),
    "SNOWFALL_CLIPBOARD_ENABLED": ("clipboard_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_CLIPBOARD_MAX_BYTES": ("clipboard_max_bytes", int),
    "SNOWFALL_CLIPBOARD_HISTORY_ENABLED": ("clipboard_history_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_CLIPBOARD_RESTORE_PRIOR": ("clipboard_restore_prior", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_KEYBOARD_ENABLED": ("keyboard_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_KEYBOARD_CHORD_HOLD_MS": ("keyboard_chord_hold_ms", float),
    "SNOWFALL_KEYBOARD_SEQUENCE_DELAY_MS": ("keyboard_sequence_delay_ms", float),
    "SNOWFALL_KEYBOARD_MAX_SEQUENCE_KEYS": ("keyboard_max_sequence_keys", int),
    "SNOWFALL_KEYBOARD_REQUIRE_FOCUS_PROOF": ("keyboard_require_focus_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_TERMINAL_ENABLED": ("terminal_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_TERMINAL_AWAIT_TIMEOUT_MS": ("terminal_await_timeout_ms", float),
    "SNOWFALL_TERMINAL_POLL_INTERVAL_MS": ("terminal_poll_interval_ms", float),
    "SNOWFALL_TERMINAL_MAX_COMMAND_CHARS": ("terminal_max_command_chars", int),
    "SNOWFALL_TERMINAL_REQUIRE_PROMPT_PROOF": ("terminal_require_prompt_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_MOVEMENT_ENABLED": ("movement_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_MOVEMENT_TAP_MAX_MS": ("movement_tap_max_ms", float),
    "SNOWFALL_MOVEMENT_DEFAULT_HOLD_MS": ("movement_default_hold_ms", float),
    "SNOWFALL_MOVEMENT_MAX_HOLD_MS": ("movement_max_hold_ms", float),
    "SNOWFALL_MOVEMENT_POLL_INTERVAL_MS": ("movement_poll_interval_ms", float),
    "SNOWFALL_MOVEMENT_REQUIRE_RELEASE_PROOF": ("movement_require_release_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_GAMEPAD_ENABLED": ("gamepad_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_GAMEPAD_DEADZONE": ("gamepad_deadzone", float),
    "SNOWFALL_GAMEPAD_POLL_INTERVAL_MS": ("gamepad_poll_interval_ms", float),
    "SNOWFALL_GAMEPAD_REQUIRE_READBACK_PROOF": ("gamepad_require_readback_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_GAMEPAD_FAST_LANE": ("gamepad_fast_lane", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_GAMEPAD_DEFAULT_PROFILE": ("gamepad_default_profile", str),
    "SNOWFALL_MOUSE_ENABLED": ("mouse_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_MOUSE_STEP_MS": ("mouse_step_ms", float),
    "SNOWFALL_MOUSE_FITTS_A_MS": ("mouse_fitts_a_ms", float),
    "SNOWFALL_MOUSE_FITTS_B_MS": ("mouse_fitts_b_ms", float),
    "SNOWFALL_MOUSE_MIN_DURATION_MS": ("mouse_min_duration_ms", float),
    "SNOWFALL_MOUSE_MAX_DURATION_MS": ("mouse_max_duration_ms", float),
    "SNOWFALL_MOUSE_CURVATURE": ("mouse_curvature", float),
    "SNOWFALL_MOUSE_TOLERANCE_PX": ("mouse_tolerance_px", float),
    "SNOWFALL_MOUSE_REQUIRE_PROOF": ("mouse_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_MOUSE_DRAG_SLOWDOWN": ("mouse_drag_slowdown", float),
    "SNOWFALL_MOUSE_HOVER_DEFAULT_MS": ("mouse_hover_default_ms", float),
    "SNOWFALL_MOUSE_DEFAULT_ACCEL": ("mouse_default_accel", str),
    "SNOWFALL_MOUSE_COMPENSATE_ACCEL": ("mouse_compensate_accel", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_BUTTONS_ENABLED": ("buttons_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_BUTTONS_DOUBLE_CLICK_MS": ("buttons_double_click_ms", float),
    "SNOWFALL_BUTTONS_CLICK_TOLERANCE_PX": ("buttons_click_tolerance_px", float),
    "SNOWFALL_BUTTONS_PRESS_MS": ("buttons_press_ms", float),
    "SNOWFALL_BUTTONS_CLICK_GAP_MS": ("buttons_click_gap_ms", float),
    "SNOWFALL_BUTTONS_WHEEL_TICK_PX": ("buttons_wheel_tick_px", float),
    "SNOWFALL_BUTTONS_WHEEL_STEP_MS": ("buttons_wheel_step_ms", float),
    "SNOWFALL_BUTTONS_SMOOTH_STEP_MS": ("buttons_smooth_step_ms", float),
    "SNOWFALL_BUTTONS_REQUIRE_PROOF": ("buttons_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_OVERLAYS_ENABLED": ("overlays_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_OVERLAYS_REQUIRE_PROOF": ("overlays_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_OVERLAYS_FOCUS_SETTLE_MS": ("overlays_focus_settle_ms", float),
    "SNOWFALL_OVERLAYS_DISMISS_SETTLE_MS": ("overlays_dismiss_settle_ms", float),
    "SNOWFALL_OVERLAYS_PAUSE_ON_OVERLAY": ("overlays_pause_on_overlay", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_OVERLAYS_UNKNOWN_POLICY": ("overlays_unknown_policy", str),
    "SNOWFALL_ESCAPES_ENABLED": ("escapes_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_ESCAPES_REQUIRE_PROOF": ("escapes_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_ESCAPES_ESC_WINDOW_MS": ("escapes_esc_window_ms", float),
    "SNOWFALL_ESCAPES_SETTLE_MS": ("escapes_settle_ms", float),
    "SNOWFALL_ESCAPES_MAX_LAYERS": ("escapes_max_layers", int),
    "SNOWFALL_ESCAPES_MISS_POLICY": ("escapes_miss_policy", str),
    "SNOWFALL_ATLAS_ENABLED": ("atlas_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_ATLAS_REQUIRE_PROOF": ("atlas_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_ATLAS_STORE_LOCATION": ("atlas_store_location", str),
    "SNOWFALL_ATLAS_MAX_ENTRIES": ("atlas_max_entries", int),
    "SNOWFALL_ATLAS_STEAM_SEED_ENABLED": ("atlas_steam_seed_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_ATLAS_CROSS_PROGRAM_POLICY": ("atlas_cross_program_policy", str),
    "SNOWFALL_LEARNING_ENABLED": ("learning_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_LEARNING_REQUIRE_EVIDENCE": ("learning_require_evidence", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_LEARNING_PRACTICE_REHEARSALS": ("learning_practice_rehearsals", int),
    "SNOWFALL_LEARNING_CROSS_PROGRAM_POLICY": ("learning_cross_program_policy", str),
    "SNOWFALL_KISTA_ENABLED": ("kista_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_KISTA_ADDRESS": ("kista_address", str),
    "SNOWFALL_KISTA_TIMEOUT_S": ("kista_timeout_s", float),
    "SNOWFALL_KISTA_REQUIRE_GATE": ("kista_require_gate", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_CHALLENGES_ENABLED": ("challenges_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_CHALLENGES_REQUIRE_GATE": ("challenges_require_gate", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_CHALLENGES_MAX_ATTEMPTS": ("challenges_max_attempts", int),
    "SNOWFALL_CHALLENGES_MIN_CONFIDENCE": ("challenges_min_confidence", float),
    "SNOWFALL_CHALLENGES_ESCALATE_ON_ATTESTATION": ("challenges_escalate_on_attestation", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_GRAIN_ENABLED": ("grain_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_GRAIN_SEED": ("grain_seed", int),
    "SNOWFALL_GRAIN_CURVATURE_JITTER": ("grain_curvature_jitter", float),
    "SNOWFALL_GRAIN_SPEED_JITTER": ("grain_speed_jitter", float),
    "SNOWFALL_GRAIN_MICRO_CORRECTION_PX": ("grain_micro_correction_px", float),
    "SNOWFALL_GRAIN_OVERSHOOT_PX": ("grain_overshoot_px", float),
    "SNOWFALL_GRAIN_DWELL_JITTER": ("grain_dwell_jitter", float),
    "SNOWFALL_GRAIN_TYPING_JITTER": ("grain_typing_jitter", float),
    "SNOWFALL_GRAIN_SCROLL_JITTER": ("grain_scroll_jitter", float),
    "SNOWFALL_UNICODE_ENABLED": ("unicode_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_UNICODE_REQUIRE_PROOF": ("unicode_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_UNICODE_MAX_TEXT_CHARS": ("unicode_max_text_chars", int),
    "SNOWFALL_VISUAL_KNOWLEDGE_ENABLED": ("visual_knowledge_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_VISUAL_KNOWLEDGE_REQUIRE_PROOF": ("visual_knowledge_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_VISUAL_KNOWLEDGE_MIN_CONFIDENCE": ("visual_knowledge_min_confidence", float),
    "SNOWFALL_VISUAL_KNOWLEDGE_MAX_ELEMENTS": ("visual_knowledge_max_elements", int),
    "SNOWFALL_AESTHETIC_ENABLED": ("aesthetic_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_AESTHETIC_REQUIRE_PROOF": ("aesthetic_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_AESTHETIC_MIN_CONFIDENCE": ("aesthetic_min_confidence", float),
    "SNOWFALL_AESTHETIC_MAX_FINDINGS": ("aesthetic_max_findings", int),
    "SNOWFALL_AESTHETIC_MIN_TASTE_EXAMPLES": ("aesthetic_min_taste_examples", int),
    "SNOWFALL_ART_LIBRARY_ENABLED": ("art_library_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_ART_LIBRARY_REQUIRE_PROOF": ("art_library_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_ART_LIBRARY_MIN_CONFIDENCE": ("art_library_min_confidence", float),
    "SNOWFALL_ART_LIBRARY_MAX_RESULTS": ("art_library_max_results", int),
    "SNOWFALL_MOVING_IMAGE_ENABLED": ("moving_image_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_MOVING_IMAGE_REQUIRE_PROOF": ("moving_image_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_MOVING_IMAGE_MIN_CONFIDENCE": ("moving_image_min_confidence", float),
    "SNOWFALL_MOVING_IMAGE_MAX_RESULTS": ("moving_image_max_results", int),
    "SNOWFALL_CREATIVE_ENABLED": ("creative_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_CREATIVE_REQUIRE_PROOF": ("creative_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_CREATIVE_MIN_CONFIDENCE": ("creative_min_confidence", float),
    "SNOWFALL_CREATIVE_MAX_RESULTS": ("creative_max_results", int),
    "SNOWFALL_CREATIVE_MAX_DURATION_S": ("creative_max_duration_s", float),
    "SNOWFALL_CREATIVE_MAX_FRAMES": ("creative_max_frames", int),
    "SNOWFALL_CREATIVE_DURATION_TOLERANCE_S": ("creative_duration_tolerance_s", float),
    "SNOWFALL_SHAPES_ENABLED": ("shapes_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_SHAPES_REQUIRE_PROOF": ("shapes_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_SHAPES_MIN_CONFIDENCE": ("shapes_min_confidence", float),
    "SNOWFALL_SHAPES_MAX_POINTS": ("shapes_max_points", int),
    "SNOWFALL_SHAPES_TIE_MARGIN": ("shapes_tie_margin", float),
    "SNOWFALL_SHAPES_MAX_RESULTS": ("shapes_max_results", int),
    "SNOWFALL_MOTION_ENABLED": ("motion_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_MOTION_REQUIRE_PROOF": ("motion_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_MOTION_MIN_CONFIDENCE": ("motion_min_confidence", float),
    "SNOWFALL_MOTION_MAX_TRACKS": ("motion_max_tracks", int),
    "SNOWFALL_MOTION_MAX_HISTORY": ("motion_max_history", int),
    "SNOWFALL_MOTION_GATE_DISTANCE": ("motion_gate_distance", float),
    "SNOWFALL_MOTION_LOST_AFTER_S": ("motion_lost_after_s", float),
    "SNOWFALL_MOTION_MIN_SAMPLES": ("motion_min_samples", int),
    "SNOWFALL_MOTION_MAX_HORIZON_S": ("motion_max_horizon_s", float),
    "SNOWFALL_PATHS_ENABLED": ("paths_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_PATHS_REQUIRE_PROOF": ("paths_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_PATHS_MIN_CONFIDENCE": ("paths_min_confidence", float),
    "SNOWFALL_PATHS_MAX_PATHS": ("paths_max_paths", int),
    "SNOWFALL_PATHS_MAX_WAYPOINTS": ("paths_max_waypoints", int),
    "SNOWFALL_PATHS_DIVERGENCE_DISTANCE": ("paths_divergence_distance", float),
    "SNOWFALL_PATHS_REJOIN_DISTANCE": ("paths_rejoin_distance", float),
    "SNOWFALL_PATHS_TURN_PENALTY": ("paths_turn_penalty", float),
    "SNOWFALL_THREED_ENABLED": ("threed_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_THREED_REQUIRE_PROOF": ("threed_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_THREED_MIN_CONFIDENCE": ("threed_min_confidence", float),
    "SNOWFALL_THREED_MAX_VOLUMES": ("threed_max_volumes", int),
    "SNOWFALL_THREED_MAX_FACES": ("threed_max_faces", int),
    "SNOWFALL_THREED_OCCLUSION_THRESHOLD": ("threed_occlusion_threshold", float),
    "SNOWFALL_THREED_EYE_SEPARATION": ("threed_eye_separation", float),
    "SNOWFALL_THREED_FOCAL_LENGTH": ("threed_focal_length", float),
    "SNOWFALL_THREED_NEAR_PLANE": ("threed_near_plane", float),
    "SNOWFALL_PHYSICS_ENABLED": ("physics_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_PHYSICS_REQUIRE_PROOF": ("physics_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_PHYSICS_MIN_CONFIDENCE": ("physics_min_confidence", float),
    "SNOWFALL_PHYSICS_MAX_BODIES": ("physics_max_bodies", int),
    "SNOWFALL_PHYSICS_MAX_STEPS": ("physics_max_steps", int),
    "SNOWFALL_PHYSICS_GRAVITY": ("physics_gravity", float),
    "SNOWFALL_PHYSICS_RESTITUTION": ("physics_restitution", float),
    "SNOWFALL_PHYSICS_FRICTION": ("physics_friction", float),
    "SNOWFALL_PHYSICS_VETO_TOLERANCE": ("physics_veto_tolerance", float),
    "SNOWFALL_VECTOR_ENABLED": ("vector_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_VECTOR_REQUIRE_PROOF": ("vector_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_VECTOR_MIN_CONFIDENCE": ("vector_min_confidence", float),
    "SNOWFALL_VECTOR_MAX_DOCUMENTS": ("vector_max_documents", int),
    "SNOWFALL_VECTOR_MAX_ELEMENTS": ("vector_max_elements", int),
    "SNOWFALL_VECTOR_MAX_POINTS": ("vector_max_points", int),
    "SNOWFALL_VECTOR_CURVE_SAMPLES": ("vector_curve_samples", int),
    "SNOWFALL_VECTOR_VERIFY_TOLERANCE": ("vector_verify_tolerance", float),
    "SNOWFALL_VECTOR_TRACE_TOLERANCE": ("vector_trace_tolerance", float),
    "SNOWFALL_VECTOR_DEFAULT_ADVANCE": ("vector_default_advance", float),
    "SNOWFALL_PICTURE_ENABLED": ("picture_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_PICTURE_REQUIRE_PROOF": ("picture_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_PICTURE_MIN_CONFIDENCE": ("picture_min_confidence", float),
    "SNOWFALL_PICTURE_MAX_PICTURES": ("picture_max_pictures", int),
    "SNOWFALL_PICTURE_MAX_PIXELS": ("picture_max_pixels", int),
    "SNOWFALL_PICTURE_MAX_FRAMES": ("picture_max_frames", int),
    "SNOWFALL_PICTURE_MAX_BYTES": ("picture_max_bytes", int),
    "SNOWFALL_PICTURE_LOSSY_TOLERANCE": ("picture_lossy_tolerance", float),
    "SNOWFALL_PICTURE_JPEG_QUALITY": ("picture_jpeg_quality", int),
    "SNOWFALL_PICTURE_WEBP_QUALITY": ("picture_webp_quality", int),
    "SNOWFALL_MIND_ENABLED": ("mind_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_MIND_REQUIRE_PROOF": ("mind_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_MIND_MIN_CONFIDENCE": ("mind_min_confidence", float),
    "SNOWFALL_MIND_MAX_PERSONS": ("mind_max_persons", int),
    "SNOWFALL_MIND_MAX_ATTRIBUTIONS": ("mind_max_attributions", int),
    "SNOWFALL_MIND_MAX_JOURNAL": ("mind_max_journal", int),
    "SNOWFALL_MIND_MAX_EVIDENCE": ("mind_max_evidence", int),
    "SNOWFALL_MIND_HEARSAY_CAP": ("mind_hearsay_cap", float),
    "SNOWFALL_MIND_REVISION_STEP": ("mind_revision_step", float),
    "SNOWFALL_METAPHYSICS_ENABLED": ("metaphysics_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_METAPHYSICS_REQUIRE_PROOF": ("metaphysics_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_METAPHYSICS_MIN_CONFIDENCE": ("metaphysics_min_confidence", float),
    "SNOWFALL_METAPHYSICS_MAX_STANCES": ("metaphysics_max_stances", int),
    "SNOWFALL_METAPHYSICS_MAX_JOURNAL": ("metaphysics_max_journal", int),
    "SNOWFALL_METAPHYSICS_MAX_EVIDENCE": ("metaphysics_max_evidence", int),
    "SNOWFALL_ACTIONJOURNAL_ENABLED": ("actionjournal_enabled", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_ACTIONJOURNAL_REQUIRE_PROOF": ("actionjournal_require_proof", lambda v: str(v).strip().lower() not in ("0", "false", "no", "off")),
    "SNOWFALL_ACTIONJOURNAL_MAX_ENTRIES": ("actionjournal_max_entries", int),
    "SNOWFALL_ACTIONJOURNAL_MAX_AUDIT": ("actionjournal_max_audit", int),
    "SNOWFALL_ACTIONJOURNAL_RECENT_WINDOW": ("actionjournal_recent_window", int),
}

def _from_file(path: Path) -> dict:
    if not path.is_file():
        return {}
    with path.open("rb") as fh:
        raw = tomllib.load(fh)
    out = {}
    flat = {}
    for section in ("endpoint", "session", "providers", "gate", "brain", "negotiation", "frames", "ax", "commands", "decider", "instant", "verification", "modes", "client", "killswitch", "voice", "matrix", "local_voice", "realtime", "game_proof", "install") :
        if isinstance(raw.get(section), dict):
            flat.update(raw[section])
    flat.update({k: v for k, v in raw.items() if not isinstance(v, dict)})
    keymap = {"host":"host","port":"port","mode":"mode","log_location":"log_location","planner":"provider_planner","decider":"provider_decider","realtime":"provider_realtime","transcriber":"provider_transcriber","url":"hugr_gate_url","command":"brain_command","connect_timeout":"connect_timeout","heartbeat_interval_s":"heartbeat_interval_s","heartbeat_missed_limit":"heartbeat_missed_limit","install_token":"install_token","probe_budget_s":"probe_budget_s","token":"install_token","frame_longest_edge":"frame_longest_edge","keyframe_interval_s":"frame_keyframe_interval_s","longest_edge":"frame_longest_edge","fps_desktop":"frame_fps_desktop","fps_live":"frame_fps_live","fps_game":"frame_fps_game","material_diff":"frame_material_diff","element_cap":"ax_element_cap","freshness_window_ms":"command_freshness_window_ms","journal_location":"journal_location","timeout_s":"gate_timeout_s","confirm_expiry_s":"gate_confirm_expiry_s","send_countdown_s":"rulebook_send_countdown_s","prompt_timeout_s":"confirm_prompt_timeout_s","planner_endpoint":"provider_planner_endpoint","decider_endpoint":"provider_decider_endpoint","realtime_endpoint":"provider_realtime_endpoint","transcriber_endpoint":"provider_transcriber_endpoint","budget_planner_ms":"provider_budget_planner_ms","budget_decider_ms":"provider_budget_decider_ms","budget_realtime_ms":"provider_budget_realtime_ms","budget_transcriber_ms":"provider_budget_transcriber_ms","provider_timeout_s":"provider_timeout_s","keyring_service":"provider_keyring_service","required_capabilities":"provider_required_capabilities","preferred_capabilities":"provider_preferred_capabilities","instant_commands_enabled":"instant_commands_enabled","decider_enabled":"decider_enabled","enabled":"instant_commands_enabled","plan_ttl_s":"mode_plan_ttl_s","pause_order":"pause_order","ptt_binding":"client_ptt_binding","mic_chunk_ms":"client_mic_chunk_ms","portal_timeout_s":"client_portal_timeout_s","mic_command":"client_mic_command","fallback_chord":"killswitch_fallback_chord","esc_window_s":"killswitch_esc_window_s","esc_hold_s":"killswitch_esc_hold_s","preempt_threshold_px":"killswitch_preempt_threshold_px","frame_ms":"voice_frame_ms","interruption_budget_ms":"voice_interruption_budget_ms","live_audio_streaming_enabled":"voice_live_audio_streaming_enabled","transcriber_stack":"voice_transcriber_stack","endpointing":"voice_endpointing","snapshot_age_guess_ms":"matrix_snapshot_age_guess_ms","privileged_input_reader":"matrix_privileged_input_reader","x11_warning_acknowledged":"matrix_x11_warning_acknowledged","wer_threshold":"local_voice_wer_threshold","spoken_replies_enabled":"local_voice_spoken_replies_enabled","onboarding_stop_budget_ms":"onboarding_stop_budget_ms","stop_budget_ms":"game_proof_stop_budget_ms","sustained_actions":"game_proof_sustained_actions","desktop_env":"install_desktop_env","session_limit_s":"realtime_session_limit_s","expiry_margin_s":"realtime_expiry_margin_s","hybrid_enabled":"realtime_hybrid_enabled"}
    for k, v in flat.items():
        if k in keymap:
            out[keymap[k]] = v
    # SF-019: [mcp] section has its own key space (its token/host/port are
    # the MCP surface's, not the endpoint/install ones).
    if isinstance(raw.get("predicate_requirements"), dict):
        out["predicate_requirements"] = {k: (list(v) if isinstance(v, (list, tuple)) else v) for k, v in raw["predicate_requirements"].items()}
    # SF-050: [vr] section has its own key space (its "enabled" is the
    # VR pack's, not the instant lane's), plus the headset profile
    # library as [vr.profiles.<name>] tables.
    if isinstance(raw.get("vr"), dict):
        vrmap = {"enabled": "vr_enabled", "profile": "vr_profile", "steamvr_home": "vr_steamvr_home", "driver_dir": "vr_driver_dir", "control_socket": "vr_control_socket", "control_timeout_s": "vr_control_timeout_s", "session_timeout_s": "vr_session_timeout_s", "perception_enabled": "vr_perception_enabled", "perception_telemetry_hz": "vr_perception_telemetry_hz", "perception_frame_budget_ms": "vr_perception_frame_budget_ms", "perception_metadata_ring": "vr_perception_metadata_ring", "actuation_enabled": "vr_actuation_enabled", "actuation_stop_budget_ms": "vr_actuation_stop_budget_ms", "actuation_freshness_window_ms": "vr_actuation_freshness_window_ms", "game_flavoured": "vr_game_flavoured", "frame_socket": "vr_frame_socket", "frame_max_edge": "vr_frame_max_edge", "frame_rate_hz": "vr_frame_rate_hz"}
        for k, v in raw["vr"].items():
            if k in vrmap:
                out[vrmap[k]] = v
        if isinstance(raw["vr"].get("profiles"), dict):
            out["vr_profiles"] = {str(k): dict(v) for k, v in raw["vr"]["profiles"].items() if isinstance(v, dict)}
    # SF-055: [ocr] section has its own key space (its "enabled" is the
    # text-awareness pack's, not the instant lane's).
    # SF-056: [visual] section has its own key space (its "enabled" is the
    # visual-awareness pack's, not the instant lane's).
    if isinstance(raw.get("visual"), dict):
        vismap = {"enabled": "visual_enabled", "min_confidence": "visual_min_confidence", "coverage_threshold": "visual_coverage_threshold", "timeout_s": "visual_timeout_s", "provider": "visual_provider", "vision_provider": "visual_provider", "endpoint": "visual_endpoint", "vision_endpoint": "visual_endpoint", "contrast": "visual_contrast"}
        for k, v in raw["visual"].items():
            if k in vismap:
                out[vismap[k]] = v
    # SF-057: [spatial] section has its own key space.
    if isinstance(raw.get("spatial"), dict):
        spmap = {"enabled": "spatial_enabled", "store_location": "spatial_store_location", "max_regions": "spatial_max_regions", "miss_tolerance": "spatial_miss_tolerance", "move_threshold_px": "spatial_move_threshold_px", "history_per_region": "spatial_history_per_region"}
        for k, v in raw["spatial"].items():
            if k in spmap:
                out[spmap[k]] = v
    # SF-058: [workflow] section has its own key space.
    if isinstance(raw.get("workflow"), dict):
        wfmap = {"enabled": "workflow_enabled", "store_location": "workflow_store_location", "max_workflows": "workflow_max_workflows", "demote_after_failures": "workflow_demote_after_failures", "hypothesis_demos": "workflow_hypothesis_demos", "history_per_workflow": "workflow_history_per_workflow", "min_similarity": "workflow_min_similarity"}
        for k, v in raw["workflow"].items():
            if k in wfmap:
                out[wfmap[k]] = v
    # SF-059: [practice] section has its own key space.
    if isinstance(raw.get("practice"), dict):
        prmap = {"enabled": "practice_enabled", "required_rehearsals": "practice_required_rehearsals", "min_completion": "practice_min_completion", "min_step_accuracy": "practice_min_step_accuracy", "min_targeting_accuracy": "practice_min_targeting_accuracy", "max_step_ms": "practice_max_step_ms", "history_per_workflow": "practice_history_per_workflow"}
        for k, v in raw["practice"].items():
            if k in prmap:
                out[prmap[k]] = v
    # SF-061: [speed] section has its own key space.
    if isinstance(raw.get("speed"), dict):
        spmap2 = {"enabled": "speed_enabled", "min_gain_pct": "speed_min_gain_pct", "battery_repeats": "speed_battery_repeats", "snapshot_elements": "speed_snapshot_elements", "store_location": "speed_store_location"}
        for k, v in raw["speed"].items():
            if k in spmap2:
                out[spmap2[k]] = v
    # SF-063: [clipboard] section has its own key space.
    if isinstance(raw.get("clipboard"), dict):
        cbmap = {"enabled": "clipboard_enabled", "max_bytes": "clipboard_max_bytes", "history_enabled": "clipboard_history_enabled", "restore_prior": "clipboard_restore_prior"}
        for k, v in raw["clipboard"].items():
            if k in cbmap:
                out[cbmap[k]] = v
    # SF-064: [keyboard] section has its own key space.
    if isinstance(raw.get("keyboard"), dict):
        kbmap = {"enabled": "keyboard_enabled", "chord_hold_ms": "keyboard_chord_hold_ms", "sequence_delay_ms": "keyboard_sequence_delay_ms", "max_sequence_keys": "keyboard_max_sequence_keys", "require_focus_proof": "keyboard_require_focus_proof"}
        for k, v in raw["keyboard"].items():
            if k in kbmap:
                out[kbmap[k]] = v
    # SF-065: [terminal] section has its own key space.
    if isinstance(raw.get("terminal"), dict):
        tmmap = {"enabled": "terminal_enabled", "await_timeout_ms": "terminal_await_timeout_ms", "poll_interval_ms": "terminal_poll_interval_ms", "max_command_chars": "terminal_max_command_chars", "require_prompt_proof": "terminal_require_prompt_proof"}
        for k, v in raw["terminal"].items():
            if k in tmmap:
                out[tmmap[k]] = v
    # SF-066: [movement] section has its own key space.
    if isinstance(raw.get("movement"), dict):
        mvmap = {"enabled": "movement_enabled", "tap_max_ms": "movement_tap_max_ms", "default_hold_ms": "movement_default_hold_ms", "max_hold_ms": "movement_max_hold_ms", "poll_interval_ms": "movement_poll_interval_ms", "require_release_proof": "movement_require_release_proof"}
        for k, v in raw["movement"].items():
            if k in mvmap:
                out[mvmap[k]] = v
    # SF-067: [gamepad] section has its own key space.
    if isinstance(raw.get("gamepad"), dict):
        gpmap = {"enabled": "gamepad_enabled", "deadzone": "gamepad_deadzone", "poll_interval_ms": "gamepad_poll_interval_ms", "require_readback_proof": "gamepad_require_readback_proof", "fast_lane": "gamepad_fast_lane", "default_profile": "gamepad_default_profile"}
        for k, v in raw["gamepad"].items():
            if k in gpmap:
                out[gpmap[k]] = v
    # SF-068: [mouse] section has its own key space.
    if isinstance(raw.get("mouse"), dict):
        momap = {"enabled": "mouse_enabled", "step_ms": "mouse_step_ms", "fitts_a_ms": "mouse_fitts_a_ms", "fitts_b_ms": "mouse_fitts_b_ms", "min_duration_ms": "mouse_min_duration_ms", "max_duration_ms": "mouse_max_duration_ms", "curvature": "mouse_curvature", "tolerance_px": "mouse_tolerance_px", "require_proof": "mouse_require_proof", "drag_slowdown": "mouse_drag_slowdown", "hover_default_ms": "mouse_hover_default_ms", "default_accel": "mouse_default_accel", "compensate_accel": "mouse_compensate_accel"}
        for k, v in raw["mouse"].items():
            if k in momap:
                out[momap[k]] = v
    # SF-069: [buttons] section has its own key space.
    if isinstance(raw.get("buttons"), dict):
        btmap = {"enabled": "buttons_enabled", "double_click_ms": "buttons_double_click_ms", "click_tolerance_px": "buttons_click_tolerance_px", "press_ms": "buttons_press_ms", "click_gap_ms": "buttons_click_gap_ms", "wheel_tick_px": "buttons_wheel_tick_px", "wheel_step_ms": "buttons_wheel_step_ms", "smooth_step_ms": "buttons_smooth_step_ms", "require_proof": "buttons_require_proof"}
        for k, v in raw["buttons"].items():
            if k in btmap:
                out[btmap[k]] = v
    # SF-070: [overlays] section has its own key space.
    if isinstance(raw.get("overlays"), dict):
        ovmap = {"enabled": "overlays_enabled", "require_proof": "overlays_require_proof", "focus_settle_ms": "overlays_focus_settle_ms", "dismiss_settle_ms": "overlays_dismiss_settle_ms", "pause_on_overlay": "overlays_pause_on_overlay", "unknown_policy": "overlays_unknown_policy"}
        for k, v in raw["overlays"].items():
            if k in ovmap:
                out[ovmap[k]] = v
    # SF-071: [escapes] section has its own key space.
    if isinstance(raw.get("escapes"), dict):
        esmap = {"enabled": "escapes_enabled", "require_proof": "escapes_require_proof", "esc_window_ms": "escapes_esc_window_ms", "settle_ms": "escapes_settle_ms", "max_layers": "escapes_max_layers", "miss_policy": "escapes_miss_policy"}
        for k, v in raw["escapes"].items():
            if k in esmap:
                out[esmap[k]] = v
    # SF-072: [atlas] section has its own key space.
    if isinstance(raw.get("learning"), dict):
        lmap = {"enabled": "learning_enabled", "require_evidence": "learning_require_evidence", "practice_rehearsals": "learning_practice_rehearsals", "cross_program_policy": "learning_cross_program_policy"}
        for k, v in raw["learning"].items():
            if k in lmap: out[lmap[k]] = v
    if isinstance(raw.get("kista"), dict):
        kmap = {"enabled": "kista_enabled", "address": "kista_address", "timeout_s": "kista_timeout_s", "require_gate": "kista_require_gate"}
        for k, v in raw["kista"].items():
            if k in kmap: out[kmap[k]] = v
    if isinstance(raw.get("challenges"), dict):
        cmap = {"enabled": "challenges_enabled", "require_gate": "challenges_require_gate", "max_attempts": "challenges_max_attempts", "min_confidence": "challenges_min_confidence", "escalate_on_attestation": "challenges_escalate_on_attestation"}
        for k, v in raw["challenges"].items():
            if k in cmap: out[cmap[k]] = v
    if isinstance(raw.get("aesthetic"), dict):
        amap = {"enabled": "aesthetic_enabled", "require_proof": "aesthetic_require_proof", "min_confidence": "aesthetic_min_confidence", "max_findings": "aesthetic_max_findings", "min_taste_examples": "aesthetic_min_taste_examples"}
        for k, v in raw["aesthetic"].items():
            if k in amap: out[amap[k]] = v
    if isinstance(raw.get("art_library"), dict):
        lmap = {"enabled": "art_library_enabled", "require_proof": "art_library_require_proof", "min_confidence": "art_library_min_confidence", "max_results": "art_library_max_results"}
        for k, v in raw["art_library"].items():
            if k in lmap: out[lmap[k]] = v
    if isinstance(raw.get("shapes"), dict):
        smap = {"enabled": "shapes_enabled", "require_proof": "shapes_require_proof", "min_confidence": "shapes_min_confidence", "max_points": "shapes_max_points", "tie_margin": "shapes_tie_margin", "max_results": "shapes_max_results"}
        for k, v in raw["shapes"].items():
            if k in smap: out[smap[k]] = v
    if isinstance(raw.get("motion"), dict):
        momap = {"enabled": "motion_enabled", "require_proof": "motion_require_proof", "min_confidence": "motion_min_confidence", "max_tracks": "motion_max_tracks", "max_history": "motion_max_history", "gate_distance": "motion_gate_distance", "lost_after_s": "motion_lost_after_s", "min_samples": "motion_min_samples", "max_horizon_s": "motion_max_horizon_s"}
        for k, v in raw["motion"].items():
            if k in momap: out[momap[k]] = v
    if isinstance(raw.get("threed"), dict):
        tmap = {"enabled": "threed_enabled", "require_proof": "threed_require_proof", "min_confidence": "threed_min_confidence", "max_volumes": "threed_max_volumes", "max_faces": "threed_max_faces", "occlusion_threshold": "threed_occlusion_threshold", "eye_separation": "threed_eye_separation", "focal_length": "threed_focal_length", "near_plane": "threed_near_plane"}
        for k, v in raw["threed"].items():
            if k in tmap: out[tmap[k]] = v
    if isinstance(raw.get("physics"), dict):
        phmap = {"enabled": "physics_enabled", "require_proof": "physics_require_proof", "min_confidence": "physics_min_confidence", "max_bodies": "physics_max_bodies", "max_steps": "physics_max_steps", "gravity": "physics_gravity", "restitution": "physics_restitution", "friction": "physics_friction", "veto_tolerance": "physics_veto_tolerance"}
        for k, v in raw["physics"].items():
            if k in phmap: out[phmap[k]] = v
    if isinstance(raw.get("vector"), dict):
        vmap = {"enabled": "vector_enabled", "require_proof": "vector_require_proof", "min_confidence": "vector_min_confidence", "max_documents": "vector_max_documents", "max_elements": "vector_max_elements", "max_points": "vector_max_points", "curve_samples": "vector_curve_samples", "verify_tolerance": "vector_verify_tolerance", "trace_tolerance": "vector_trace_tolerance", "default_advance": "vector_default_advance"}
        for k, v in raw["vector"].items():
            if k in vmap: out[vmap[k]] = v
    if isinstance(raw.get("picture"), dict):
        picmap = {"enabled": "picture_enabled", "require_proof": "picture_require_proof", "min_confidence": "picture_min_confidence", "max_pictures": "picture_max_pictures", "max_pixels": "picture_max_pixels", "max_frames": "picture_max_frames", "max_bytes": "picture_max_bytes", "lossy_tolerance": "picture_lossy_tolerance", "jpeg_quality": "picture_jpeg_quality", "webp_quality": "picture_webp_quality"}
        for k, v in raw["picture"].items():
            if k in picmap: out[picmap[k]] = v
    if isinstance(raw.get("mind"), dict):
        mmap2 = {"enabled": "mind_enabled", "require_proof": "mind_require_proof", "min_confidence": "mind_min_confidence", "max_persons": "mind_max_persons", "max_attributions": "mind_max_attributions", "max_journal": "mind_max_journal", "max_evidence": "mind_max_evidence", "hearsay_cap": "mind_hearsay_cap", "revision_step": "mind_revision_step"}
        for k, v in raw["mind"].items():
            if k in mmap2: out[mmap2[k]] = v
    if isinstance(raw.get("metaphysics"), dict):
        metamap = {"enabled": "metaphysics_enabled", "require_proof": "metaphysics_require_proof", "min_confidence": "metaphysics_min_confidence", "max_stances": "metaphysics_max_stances", "max_journal": "metaphysics_max_journal", "max_evidence": "metaphysics_max_evidence"}
        for k, v in raw["metaphysics"].items():
            if k in metamap: out[metamap[k]] = v
    if isinstance(raw.get("actionjournal"), dict):
        ajmap = {"enabled": "actionjournal_enabled", "require_proof": "actionjournal_require_proof", "max_entries": "actionjournal_max_entries", "max_audit": "actionjournal_max_audit", "recent_window": "actionjournal_recent_window"}
        for k, v in raw["actionjournal"].items():
            if k in ajmap: out[ajmap[k]] = v
    if isinstance(raw.get("paths"), dict):
        pmap = {"enabled": "paths_enabled", "require_proof": "paths_require_proof", "min_confidence": "paths_min_confidence", "max_paths": "paths_max_paths", "max_waypoints": "paths_max_waypoints", "divergence_distance": "paths_divergence_distance", "rejoin_distance": "paths_rejoin_distance", "turn_penalty": "paths_turn_penalty"}
        for k, v in raw["paths"].items():
            if k in pmap: out[pmap[k]] = v
    if isinstance(raw.get("creative"), dict):
        crmap = {"enabled": "creative_enabled", "require_proof": "creative_require_proof", "min_confidence": "creative_min_confidence", "max_results": "creative_max_results", "max_duration_s": "creative_max_duration_s", "max_frames": "creative_max_frames", "duration_tolerance_s": "creative_duration_tolerance_s"}
        for k, v in raw["creative"].items():
            if k in crmap: out[crmap[k]] = v
    if isinstance(raw.get("moving_image"), dict):
        mmap = {"enabled": "moving_image_enabled", "require_proof": "moving_image_require_proof", "min_confidence": "moving_image_min_confidence", "max_results": "moving_image_max_results"}
        for k, v in raw["moving_image"].items():
            if k in mmap: out[mmap[k]] = v
    if isinstance(raw.get("visual_knowledge"), dict):
        vmap = {"enabled": "visual_knowledge_enabled", "require_proof": "visual_knowledge_require_proof", "min_confidence": "visual_knowledge_min_confidence", "max_elements": "visual_knowledge_max_elements"}
        for k, v in raw["visual_knowledge"].items():
            if k in vmap: out[vmap[k]] = v
    if isinstance(raw.get("unicode"), dict):
        umap = {"enabled": "unicode_enabled", "require_proof": "unicode_require_proof", "max_text_chars": "unicode_max_text_chars"}
        for k, v in raw["unicode"].items():
            if k in umap: out[umap[k]] = v
    if isinstance(raw.get("grain"), dict):
        gmap = {"enabled": "grain_enabled", "seed": "grain_seed", "curvature_jitter": "grain_curvature_jitter", "speed_jitter": "grain_speed_jitter", "micro_correction_px": "grain_micro_correction_px", "overshoot_px": "grain_overshoot_px", "dwell_jitter": "grain_dwell_jitter", "typing_jitter": "grain_typing_jitter", "scroll_jitter": "grain_scroll_jitter"}
        for k, v in raw["grain"].items():
            if k in gmap: out[gmap[k]] = v
    if isinstance(raw.get("atlas"), dict):
        atmap = {"enabled": "atlas_enabled", "require_proof": "atlas_require_proof", "store_location": "atlas_store_location", "max_entries": "atlas_max_entries", "steam_seed_enabled": "atlas_steam_seed_enabled", "cross_program_policy": "atlas_cross_program_policy"}
        for k, v in raw["atlas"].items():
            if k in atmap:
                out[atmap[k]] = v
    # SF-062: [packs] section has its own key space.
    if isinstance(raw.get("packs"), dict):
        pkmap = {"enabled": "packs_enabled", "directory": "packs_directory"}
        for k, v in raw["packs"].items():
            if k in pkmap:
                out[pkmap[k]] = v
    # SF-060: [motor] section has its own key space.
    if isinstance(raw.get("motor"), dict):
        momap = {"enabled": "motor_enabled", "game_frame_ms": "motor_game_frame_ms", "max_pattern_ms": "motor_max_pattern_ms", "practice_rehearsals": "motor_practice_rehearsals", "arrival_tolerance": "motor_arrival_tolerance", "tracking_tolerance": "motor_tracking_tolerance", "history_per_pattern": "motor_history_per_pattern", "store_location": "motor_store_location"}
        for k, v in raw["motor"].items():
            if k in momap:
                out[momap[k]] = v
    if isinstance(raw.get("ocr"), dict):
        ocrmap = {"enabled": "ocr_enabled", "tesseract_binary": "ocr_tesseract_binary", "languages": "ocr_languages", "min_confidence": "ocr_min_confidence", "coverage_threshold": "ocr_coverage_threshold", "timeout_s": "ocr_timeout_s", "vision_provider": "ocr_vision_provider", "vision_endpoint": "ocr_vision_endpoint"}
        for k, v in raw["ocr"].items():
            if k in ocrmap:
                out[ocrmap[k]] = v
    if isinstance(raw.get("mcp"), dict):
        mcpmap = {"token": "mcp_token", "bearer_token": "mcp_token", "host": "mcp_host", "port": "mcp_port", "allow_nonloopback": "mcp_allow_nonloopback", "tls_cert": "mcp_tls_cert", "tls_key": "mcp_tls_key"}
        for k, v in raw["mcp"].items():
            if k in mcpmap:
                out[mcpmap[k]] = v
    return out

def load_config(path: Path | None = None) -> Config:
    cfg_path = path if path is not None else default_config_path()
    values = _from_file(cfg_path)
    cfg = Config(**{k: v for k, v in values.items() if k in Config.__dataclass_fields__})
    overrides = {}
    for env_name, (field_name, conv) in _ENV_MAP.items():
        if env_name in os.environ and os.environ[env_name] != "":
            overrides[field_name] = conv(os.environ[env_name])
    if overrides:
        cfg = replace(cfg, **overrides)
    from snowfall.protocol.requirements import validate_predicate_requirements as _vpr
    cfg = replace(cfg, predicate_requirements=_vpr(cfg.predicate_requirements))
    if cfg.pause_order not in ("takeover_first", "fault_first"):
        raise ValueError(f"unknown SnowFall pause_order: {cfg.pause_order!r}")
    if not (0.05 <= float(cfg.killswitch_esc_window_s) <= 2.0): raise ValueError("killswitch_esc_window_s out of bounds")
    if not (0.1 <= float(cfg.killswitch_esc_hold_s) <= 5.0): raise ValueError("killswitch_esc_hold_s out of bounds")
    if not (5 <= int(cfg.voice_frame_ms) <= 100): raise ValueError("voice_frame_ms out of bounds")
    if not (10.0 <= float(cfg.voice_interruption_budget_ms) <= 2000.0): raise ValueError("voice_interruption_budget_ms out of bounds")
    if cfg.voice_endpointing not in ("fast", "normal", "slow"): raise ValueError(f"unknown voice_endpointing: {cfg.voice_endpointing!r}")
    _stack=str(cfg.voice_transcriber_stack or "").strip().lower()
    if _stack and _stack not in ("whisper", "whisper.cpp", "faster-whisper", "sherpa", "sherpa-onnx"): raise ValueError(f"voice_transcriber_stack {_stack!r} is not an in-house stack: no fourth stack (SF-024)")
    if not (100.0 <= float(cfg.matrix_snapshot_age_guess_ms) <= 60000.0): raise ValueError("matrix_snapshot_age_guess_ms out of bounds")
    if not (0.0 <= float(cfg.local_voice_wer_threshold) <= 1.0): raise ValueError("local_voice_wer_threshold out of bounds")
    if not (10.0 <= float(cfg.onboarding_stop_budget_ms) <= 5000.0): raise ValueError("onboarding_stop_budget_ms out of bounds")
    if not (0.0 <= float(cfg.realtime_session_limit_s) <= 86400.0): raise ValueError("realtime_session_limit_s out of bounds")
    if not (0.0 <= float(cfg.realtime_expiry_margin_s) <= 3600.0): raise ValueError("realtime_expiry_margin_s out of bounds")
    # SF-050: the VR profile named in config must exist in the merged
    # profile library, and every library entry must be well-formed -
    # validated even when the pack is disabled, so a broken library
    # fails at load, not at first VR use.
    from snowfall.vr.profiles import load_profiles as _load_vr_profiles, get_profile as _get_vr_profile
    _vr_library = _load_vr_profiles(cfg.vr_profiles)
    _get_vr_profile(_vr_library, cfg.vr_profile)
    if not (0.1 <= float(cfg.vr_control_timeout_s) <= 60.0): raise ValueError("vr_control_timeout_s out of bounds")
    if not (1.0 <= float(cfg.vr_session_timeout_s) <= 600.0): raise ValueError("vr_session_timeout_s out of bounds")
    # SF-051: perception knobs fail closed too, even with the pack off.
    if not (0.1 <= float(cfg.vr_perception_telemetry_hz) <= 120.0): raise ValueError("vr_perception_telemetry_hz out of bounds")
    if not (0.0 <= float(cfg.vr_perception_frame_budget_ms) <= 1000.0): raise ValueError("vr_perception_frame_budget_ms out of bounds")
    if not (8 <= int(cfg.vr_perception_metadata_ring) <= 100000): raise ValueError("vr_perception_metadata_ring out of bounds")
    # SF-052: actuation knobs fail closed too. The stop budget is the
    # chord-to-frozen/released ceiling, set in config BEFORE any
    # measurement; freshness window 0 = no age window (SF-006 pattern).
    if not (1.0 <= float(cfg.vr_actuation_stop_budget_ms) <= 5000.0): raise ValueError("vr_actuation_stop_budget_ms out of bounds")
    if not (0.0 <= float(cfg.vr_actuation_freshness_window_ms) <= 60000.0): raise ValueError("vr_actuation_freshness_window_ms out of bounds")
    if not (0 <= int(cfg.vr_frame_max_edge) <= 8192): raise ValueError("vr_frame_max_edge out of bounds")
    if not (0.0 <= float(cfg.vr_frame_rate_hz) <= 240.0): raise ValueError("vr_frame_rate_hz out of bounds")
    # SF-055: OCR knobs fail closed at load, even before any frame is read.
    if not (0.0 <= float(cfg.ocr_min_confidence) <= 1.0): raise ValueError("ocr_min_confidence out of bounds")
    if not (0.0 <= float(cfg.ocr_coverage_threshold) <= 1.0): raise ValueError("ocr_coverage_threshold out of bounds")
    if not (0.1 <= float(cfg.ocr_timeout_s) <= 300.0): raise ValueError("ocr_timeout_s out of bounds")
    # SF-056: visual knobs fail closed at load, even before any frame is read.
    if not (0.0 <= float(cfg.visual_min_confidence) <= 1.0): raise ValueError("visual_min_confidence out of bounds")
    if not (0.0 <= float(cfg.visual_coverage_threshold) <= 1.0): raise ValueError("visual_coverage_threshold out of bounds")
    if not (0.1 <= float(cfg.visual_timeout_s) <= 300.0): raise ValueError("visual_timeout_s out of bounds")
    if not (8 <= int(cfg.visual_contrast) <= 200): raise ValueError("visual_contrast out of bounds")
    # SF-057: spatial knobs fail closed at load.
    if not (1 <= int(cfg.spatial_max_regions) <= 100000): raise ValueError("spatial_max_regions out of bounds")
    if not (0 <= int(cfg.spatial_miss_tolerance) <= 1000): raise ValueError("spatial_miss_tolerance out of bounds")
    if not (0 <= int(cfg.spatial_move_threshold_px) <= 10000): raise ValueError("spatial_move_threshold_px out of bounds")
    if not (1 <= int(cfg.spatial_history_per_region) <= 128): raise ValueError("spatial_history_per_region out of bounds")
    # SF-058: workflow-learning knobs fail closed at load.
    if not (1 <= int(cfg.workflow_max_workflows) <= 100000): raise ValueError("workflow_max_workflows out of bounds")
    if not (1 <= int(cfg.workflow_demote_after_failures) <= 1000): raise ValueError("workflow_demote_after_failures out of bounds")
    if not (1 <= int(cfg.workflow_hypothesis_demos) <= 100): raise ValueError("workflow_hypothesis_demos out of bounds")
    if not (1 <= int(cfg.workflow_history_per_workflow) <= 1024): raise ValueError("workflow_history_per_workflow out of bounds")
    if not (0.0 <= float(cfg.workflow_min_similarity) <= 1.0): raise ValueError("workflow_min_similarity out of bounds")
    # SF-059: practice-gate knobs fail closed at load.
    if not (1 <= int(cfg.practice_required_rehearsals) <= 1000): raise ValueError("practice_required_rehearsals out of bounds")
    if not (0.0 < float(cfg.practice_min_completion) <= 1.0): raise ValueError("practice_min_completion out of bounds")
    if not (0.0 <= float(cfg.practice_min_step_accuracy) <= 1.0): raise ValueError("practice_min_step_accuracy out of bounds")
    if not (0.0 <= float(cfg.practice_min_targeting_accuracy) <= 1.0): raise ValueError("practice_min_targeting_accuracy out of bounds")
    if not (0.0 < float(cfg.practice_max_step_ms) <= 3600000.0): raise ValueError("practice_max_step_ms out of bounds")
    if not (1 <= int(cfg.practice_history_per_workflow) <= 1024): raise ValueError("practice_history_per_workflow out of bounds")
    if not (1.0 <= float(cfg.motor_game_frame_ms) <= 100.0): raise ValueError("motor_game_frame_ms out of bounds")
    if not (100.0 <= float(cfg.motor_max_pattern_ms) <= 3600000.0): raise ValueError("motor_max_pattern_ms out of bounds")
    if not (1 <= int(cfg.motor_practice_rehearsals) <= 1000): raise ValueError("motor_practice_rehearsals out of bounds")
    if not (0.0 < float(cfg.motor_arrival_tolerance) <= 1.0): raise ValueError("motor_arrival_tolerance out of bounds")
    if not (0.0 < float(cfg.motor_tracking_tolerance) <= 1.0): raise ValueError("motor_tracking_tolerance out of bounds")
    if not (1 <= int(cfg.motor_history_per_pattern) <= 1024): raise ValueError("motor_history_per_pattern out of bounds")
    if not (0.0 <= float(cfg.speed_min_gain_pct) <= 100.0): raise ValueError("speed_min_gain_pct out of bounds")
    if not (1 <= int(cfg.speed_battery_repeats) <= 101): raise ValueError("speed_battery_repeats out of bounds")
    if not (10 <= int(cfg.speed_snapshot_elements) <= 100000): raise ValueError("speed_snapshot_elements out of bounds")
    # SF-071: escape/combination knobs fail closed at load.
    if not (50.0 <= float(cfg.escapes_esc_window_ms) <= 5000.0): raise ValueError("escapes_esc_window_ms out of bounds")
    if not (0.0 <= float(cfg.escapes_settle_ms) <= 5000.0): raise ValueError("escapes_settle_ms out of bounds")
    if not (1 <= int(cfg.escapes_max_layers) <= 256): raise ValueError("escapes_max_layers out of bounds")
    if cfg.escapes_miss_policy not in ("record_and_refuse",): raise ValueError(f"unknown escapes_miss_policy: {cfg.escapes_miss_policy!r}")
    # SF-072: Atlas knobs fail closed at load.
    if not (1 <= int(cfg.atlas_max_entries) <= 100000): raise ValueError("atlas_max_entries out of bounds")
    if cfg.atlas_cross_program_policy not in ("never_assume",): raise ValueError(f"unknown atlas_cross_program_policy: {cfg.atlas_cross_program_policy!r}")
    if not (1 <= int(cfg.learning_practice_rehearsals) <= 10): raise ValueError("learning_practice_rehearsals out of bounds")
    if cfg.learning_cross_program_policy not in ("explicit_only",): raise ValueError(f"unknown learning_cross_program_policy: {cfg.learning_cross_program_policy!r}")
    # SF-074: Kista knobs fail closed at load - the gate is mandatory.
    if not (0.0 < float(cfg.kista_timeout_s) <= 30.0): raise ValueError("kista_timeout_s out of bounds")
    if not bool(cfg.kista_require_gate): raise ValueError("kista_require_gate must be true - credential fills are gate-judged or not at all")
    # SF-075: challenge knobs fail closed at load - the gate is mandatory and attestation escalation cannot be turned off (attestation is never faked).
    if not bool(cfg.challenges_require_gate): raise ValueError("challenges_require_gate must be true - challenge solving is gate-judged or not at all")
    if not (1 <= int(cfg.challenges_max_attempts) <= 5): raise ValueError("challenges_max_attempts out of bounds")
    if not (0.0 <= float(cfg.challenges_min_confidence) <= 1.0): raise ValueError("challenges_min_confidence out of bounds")
    if not bool(cfg.challenges_escalate_on_attestation): raise ValueError("challenges_escalate_on_attestation must be true - attestation-demanding challenges escalate to the human, never faked")
    # SF-076: grain knobs fail closed at load - every bound is a hard bound (the grain varies the road, never the destination).
    for _f in ("grain_curvature_jitter", "grain_speed_jitter", "grain_dwell_jitter", "grain_typing_jitter", "grain_scroll_jitter"):
        if not (0.0 <= float(getattr(cfg, _f)) <= 0.9): raise ValueError(f"{_f} out of bounds")
    if not (0.0 <= float(cfg.grain_micro_correction_px) <= 10.0): raise ValueError("grain_micro_correction_px out of bounds")
    if not (0.0 <= float(cfg.grain_overshoot_px) <= 20.0): raise ValueError("grain_overshoot_px out of bounds")
    # SF-078: visual-knowledge knobs fail closed at load.
    if not (0.0 <= float(cfg.visual_knowledge_min_confidence) <= 1.0): raise ValueError("visual_knowledge_min_confidence out of bounds")
    if not (1 <= int(cfg.visual_knowledge_max_elements) <= 100000): raise ValueError("visual_knowledge_max_elements out of bounds")
    # SF-079: aesthetic knobs fail closed at load.
    if not (0.0 <= float(cfg.aesthetic_min_confidence) <= 1.0): raise ValueError("aesthetic_min_confidence out of bounds")
    if not (1 <= int(cfg.aesthetic_max_findings) <= 10000): raise ValueError("aesthetic_max_findings out of bounds")
    if not (1 <= int(cfg.aesthetic_min_taste_examples) <= 1000): raise ValueError("aesthetic_min_taste_examples out of bounds")
    # SF-080: art-library knobs fail closed at load.
    if not (0.0 <= float(cfg.art_library_min_confidence) <= 1.0): raise ValueError("art_library_min_confidence out of bounds")
    if not (1 <= int(cfg.art_library_max_results) <= 10000): raise ValueError("art_library_max_results out of bounds")
    # SF-082: creative-production knobs fail closed at load.
    if not (0.0 <= float(cfg.creative_min_confidence) <= 1.0): raise ValueError("creative_min_confidence out of bounds")
    if not (1 <= int(cfg.creative_max_results) <= 10000): raise ValueError("creative_max_results out of bounds")
    if not (0.0 < float(cfg.creative_max_duration_s) <= 3600.0): raise ValueError("creative_max_duration_s out of bounds")
    if not (1 <= int(cfg.creative_max_frames) <= 100000): raise ValueError("creative_max_frames out of bounds")
    if not (0.0 < float(cfg.creative_duration_tolerance_s) <= 10.0): raise ValueError("creative_duration_tolerance_s out of bounds")
    # SF-083: shapes knobs fail closed at load.
    if not (0.0 <= float(cfg.shapes_min_confidence) <= 1.0): raise ValueError("shapes_min_confidence out of bounds")
    if not (1 <= int(cfg.shapes_max_points) <= 1000000): raise ValueError("shapes_max_points out of bounds")
    if not (0.0 <= float(cfg.shapes_tie_margin) <= 0.5): raise ValueError("shapes_tie_margin out of bounds")
    if not (1 <= int(cfg.shapes_max_results) <= 10000): raise ValueError("shapes_max_results out of bounds")
    # SF-084: motion knobs fail closed at load.
    if not (0.0 <= float(cfg.motion_min_confidence) <= 1.0): raise ValueError("motion_min_confidence out of bounds")
    if not (1 <= int(cfg.motion_max_tracks) <= 100000): raise ValueError("motion_max_tracks out of bounds")
    if not (2 <= int(cfg.motion_max_history) <= 1000000): raise ValueError("motion_max_history out of bounds")
    if not (0.0 < float(cfg.motion_gate_distance) <= 1000000.0): raise ValueError("motion_gate_distance out of bounds")
    if not (0.0 < float(cfg.motion_lost_after_s) <= 86400.0): raise ValueError("motion_lost_after_s out of bounds")
    if not (2 <= int(cfg.motion_min_samples) <= 1000): raise ValueError("motion_min_samples out of bounds")
    if not (0.0 < float(cfg.motion_max_horizon_s) <= 3600.0): raise ValueError("motion_max_horizon_s out of bounds")
    # SF-085: paths knobs fail closed at load.
    if not (0.0 <= float(cfg.paths_min_confidence) <= 1.0): raise ValueError("paths_min_confidence out of bounds")
    if not (1 <= int(cfg.paths_max_paths) <= 100000): raise ValueError("paths_max_paths out of bounds")
    if not (2 <= int(cfg.paths_max_waypoints) <= 1000000): raise ValueError("paths_max_waypoints out of bounds")
    if not (0.0 < float(cfg.paths_divergence_distance) <= 1000000.0): raise ValueError("paths_divergence_distance out of bounds")
    if not (0.0 < float(cfg.paths_rejoin_distance) <= float(cfg.paths_divergence_distance)): raise ValueError("paths_rejoin_distance out of bounds")
    if not (0.0 <= float(cfg.paths_turn_penalty) <= 10000.0): raise ValueError("paths_turn_penalty out of bounds")
    # SF-086: threed knobs fail closed at load.
    if not (0.0 <= float(cfg.threed_min_confidence) <= 1.0): raise ValueError("threed_min_confidence out of bounds")
    if not (1 <= int(cfg.threed_max_volumes) <= 100000): raise ValueError("threed_max_volumes out of bounds")
    if not (4 <= int(cfg.threed_max_faces) <= 1000000): raise ValueError("threed_max_faces out of bounds")
    if not (0.0 < float(cfg.threed_occlusion_threshold) <= 1.0): raise ValueError("threed_occlusion_threshold out of bounds")
    if not (0.0 < float(cfg.threed_eye_separation) <= 1.0): raise ValueError("threed_eye_separation out of bounds")
    if not (0.0 < float(cfg.threed_focal_length) <= 10000.0): raise ValueError("threed_focal_length out of bounds")
    if not (0.0 < float(cfg.threed_near_plane) <= 1000.0): raise ValueError("threed_near_plane out of bounds")
    # SF-087: physics knobs fail closed at load.
    if not (0.0 <= float(cfg.physics_min_confidence) <= 1.0): raise ValueError("physics_min_confidence out of bounds")
    if not (1 <= int(cfg.physics_max_bodies) <= 100000): raise ValueError("physics_max_bodies out of bounds")
    if not (1 <= int(cfg.physics_max_steps) <= 10000000): raise ValueError("physics_max_steps out of bounds")
    if not (0.0 < float(cfg.physics_gravity) <= 100.0): raise ValueError("physics_gravity out of bounds")
    if not (0.0 <= float(cfg.physics_restitution) <= 1.0): raise ValueError("physics_restitution out of bounds")
    if not (0.0 <= float(cfg.physics_friction) <= 10.0): raise ValueError("physics_friction out of bounds")
    if not (0.0 < float(cfg.physics_veto_tolerance) <= 10.0): raise ValueError("physics_veto_tolerance out of bounds")
    # SF-088: vector knobs fail closed at load.
    if not (0.0 <= float(cfg.vector_min_confidence) <= 1.0): raise ValueError("vector_min_confidence out of bounds")
    if not (1 <= int(cfg.vector_max_documents) <= 10000): raise ValueError("vector_max_documents out of bounds")
    if not (1 <= int(cfg.vector_max_elements) <= 1000000): raise ValueError("vector_max_elements out of bounds")
    if not (100 <= int(cfg.vector_max_points) <= 100000000): raise ValueError("vector_max_points out of bounds")
    if not (2 <= int(cfg.vector_curve_samples) <= 512): raise ValueError("vector_curve_samples out of bounds")
    if not (0.0 < float(cfg.vector_verify_tolerance) <= 100.0): raise ValueError("vector_verify_tolerance out of bounds")
    if not (0.0 <= float(cfg.vector_trace_tolerance) <= 1000.0): raise ValueError("vector_trace_tolerance out of bounds")
    if not (0.0 < float(cfg.vector_default_advance) <= 10000.0): raise ValueError("vector_default_advance out of bounds")
    # SF-089: picture-format knobs fail closed at load.
    if not (0.0 <= float(cfg.picture_min_confidence) <= 1.0): raise ValueError("picture_min_confidence out of bounds")
    if not (1 <= int(cfg.picture_max_pictures) <= 10000): raise ValueError("picture_max_pictures out of bounds")
    if not (100 <= int(cfg.picture_max_pixels) <= 100000000): raise ValueError("picture_max_pixels out of bounds")
    if not (1 <= int(cfg.picture_max_frames) <= 10000): raise ValueError("picture_max_frames out of bounds")
    if not (1024 <= int(cfg.picture_max_bytes) <= 1073741824): raise ValueError("picture_max_bytes out of bounds")
    if not (0.0 <= float(cfg.picture_lossy_tolerance) <= 255.0): raise ValueError("picture_lossy_tolerance out of bounds")
    if not (1 <= int(cfg.picture_jpeg_quality) <= 100): raise ValueError("picture_jpeg_quality out of bounds")
    if not (1 <= int(cfg.picture_webp_quality) <= 100): raise ValueError("picture_webp_quality out of bounds")
    # SF-090: theory-of-mind knobs fail closed at load.
    if not (0.0 <= float(cfg.mind_min_confidence) <= 1.0): raise ValueError("mind_min_confidence out of bounds")
    if not (1 <= int(cfg.mind_max_persons) <= 10000): raise ValueError("mind_max_persons out of bounds")
    if not (1 <= int(cfg.mind_max_attributions) <= 1000000): raise ValueError("mind_max_attributions out of bounds")
    if not (1 <= int(cfg.mind_max_journal) <= 10000000): raise ValueError("mind_max_journal out of bounds")
    if not (1 <= int(cfg.mind_max_evidence) <= 1000): raise ValueError("mind_max_evidence out of bounds")
    if not (0.0 < float(cfg.mind_hearsay_cap) <= 1.0): raise ValueError("mind_hearsay_cap out of bounds")
    if not (0.0 < float(cfg.mind_revision_step) <= 0.5): raise ValueError("mind_revision_step out of bounds")
    # SF-091: metaphysical-mind knobs fail closed at load.
    if not (0.0 <= float(cfg.metaphysics_min_confidence) <= 1.0): raise ValueError("metaphysics_min_confidence out of bounds")
    if not (1 <= int(cfg.metaphysics_max_stances) <= 100000): raise ValueError("metaphysics_max_stances out of bounds")
    if not (1 <= int(cfg.metaphysics_max_journal) <= 10000000): raise ValueError("metaphysics_max_journal out of bounds")
    if not (1 <= int(cfg.metaphysics_max_evidence) <= 1000): raise ValueError("metaphysics_max_evidence out of bounds")
    # SF-092: action-journal knobs fail closed at load.
    if not (1 <= int(cfg.actionjournal_max_entries) <= 10000000): raise ValueError("actionjournal_max_entries out of bounds")
    if not (1 <= int(cfg.actionjournal_max_audit) <= 10000000): raise ValueError("actionjournal_max_audit out of bounds")
    if not (1 <= int(cfg.actionjournal_recent_window) <= 10000): raise ValueError("actionjournal_recent_window out of bounds")
    # SF-081: moving-image knobs fail closed at load.
    if not (0.0 <= float(cfg.moving_image_min_confidence) <= 1.0): raise ValueError("moving_image_min_confidence out of bounds")
    if not (1 <= int(cfg.moving_image_max_results) <= 10000): raise ValueError("moving_image_max_results out of bounds")
    # SF-077: unicode knobs fail closed at load.
    if not (1 <= int(cfg.unicode_max_text_chars) <= 10000000): raise ValueError("unicode_max_text_chars out of bounds")
    if cfg.mode not in ("dry-run", "guide", "background", "drive", "game"):
        raise ValueError(f"unknown SnowFall mode: {cfg.mode!r}")
    # SF-007: fakes are test-only and are NEVER reachable from production
    # configuration. Any provider value naming a fake is refused here, at
    # load time, so default (or any) startup can never select one.
    for fname in ("provider_planner", "provider_decider", "provider_realtime", "provider_transcriber"):
        v = str(getattr(cfg, fname) or "").strip().lower()
        if v == "fake" or v.startswith(("fake-", "fake_", "fake:", "fake/")):
            raise ValueError(f"fake provider {getattr(cfg, fname)!r} in {fname} is test-only and refused in production config")
    return cfg

def ensure_first_run_config(path: Path | None = None) -> tuple[Path, bool]:
    cfg_path = path if path is not None else default_config_path()
    if cfg_path.is_file():
        return cfg_path, False
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    content = (
        '# SnowFall configuration - created on first run.\n'
        '# Edit this file, or override any value with SNOWFALL_* environment variables.\n\n'
        '[endpoint]\n'
        'host = "localhost"\n'
        'port = 8765\n\n'
        '[session]\n'
        'mode = "dry-run"\n'
        'log_location = ""\n\n'
        '[providers]\n'
        'planner = ""\n'
        'decider = ""\n'
        'realtime = ""\n'
        'transcriber = ""\n\n'
        '[gate]\n'
        'url = ""\n'
    )
    cfg_path.write_text(content, encoding="utf-8")
    return cfg_path, True
