# SnowFall — Install and First-Run Guide

SnowFall is a Linux-only, open-source voice+screen agent. It installs
per-user, with no root, no container, and no background service: the
brain is a plain process the client starts on demand and stops on
quit.

## Install (one command)

From a source checkout:

    ./install.sh

or, from an installed tree, `snowfall install`. Before anything is
written, the installer declares every touch it will make — program
tree, launchers, desktop file, first-run config, install record, and
the portal permissions it will request — and asks before each one.
Refusing a touch writes nothing for that touch. The privileged input
fallback is a separate, labelled opt-in and is never part of the
reference install; consenting to it only records the choice.

If no desktop portal backend is present, `snowfall doctor` is a hard
stop with a plain-language explanation: SnowFall sees the screen and
sends input only through your desktop's portal, and it will not run
in a reduced mode without one.

## Commands the build ships

<!-- GENERATED:cli-commands -->
- `snowfall serve`
- `snowfall run`
- `snowfall stop`
- `snowfall mcp`
- `snowfall install`
- `snowfall uninstall`
- `snowfall doctor`
<!-- /GENERATED -->

- `snowfall serve` starts the brain on demand (plain process).
- `snowfall run` adopts a running brain or spawns one, and says which.
- `snowfall stop` talks directly to the running brain and stops it.
- `snowfall mcp` serves the MCP surface (every action still passes
  the Hugr Gate).
- `snowfall install`, `snowfall uninstall`, `snowfall doctor` manage
  the installation. Uninstall removes the program and launchers and
  leaves your config, journals, and ledger untouched.

## First run

The first run creates your config and starts in mode `dry-run`:
SnowFall plans and shows what it would do, and sends no input. Raise
the mode only deliberately, through the gate (see MODES.md).
Onboarding then walks the permission wizard: screen capture, input,
clipboard, and microphone are each granted separately, and anything
you do not grant degrades honestly — SnowFall names what it cannot
do instead of guessing.

## Configuration

Every setting lives in the TOML config file or its `SNOWFALL_*`
environment variable — nothing is hardcoded, and the Hugr Gate
address is configuration only. The config keys the build accepts:

<!-- GENERATED:config-keys -->
- `host`
- `port`
- `mode`
- `log_location`
- `provider_planner`
- `provider_decider`
- `provider_realtime`
- `provider_transcriber`
- `hugr_gate_url`
- `brain_command`
- `connect_timeout`
- `heartbeat_interval_s`
- `heartbeat_missed_limit`
- `install_token`
- `probe_budget_s`
- `frame_longest_edge`
- `frame_keyframe_interval_s`
- `frame_fps_desktop`
- `frame_fps_live`
- `frame_fps_game`
- `frame_material_diff`
- `ax_element_cap`
- `command_freshness_window_ms`
- `journal_location`
- `gate_timeout_s`
- `gate_confirm_expiry_s`
- `rulebook_send_countdown_s`
- `confirm_prompt_timeout_s`
- `provider_planner_endpoint`
- `provider_decider_endpoint`
- `provider_realtime_endpoint`
- `provider_transcriber_endpoint`
- `provider_budget_planner_ms`
- `provider_budget_decider_ms`
- `provider_budget_realtime_ms`
- `provider_budget_transcriber_ms`
- `provider_timeout_s`
- `provider_keyring_service`
- `provider_required_capabilities`
- `provider_preferred_capabilities`
- `instant_commands_enabled`
- `decider_enabled`
- `verify_settle_timeout_s`
- `verify_quiescence_s`
- `verify_poll_s`
- `budget_max_steps`
- `budget_max_replans`
- `budget_max_consecutive_failures`
- `loop_hash_repeat_limit`
- `run_log_location`
- `mode_plan_ttl_s`
- `pause_order`
- `predicate_requirements`
- `mcp_token`
- `mcp_host`
- `mcp_port`
- `mcp_allow_nonloopback`
- `mcp_tls_cert`
- `mcp_tls_key`
- `client_ptt_binding`
- `client_mic_chunk_ms`
- `client_portal_timeout_s`
- `client_mic_command`
- `killswitch_fallback_chord`
- `killswitch_esc_window_s`
- `killswitch_esc_hold_s`
- `killswitch_preempt_threshold_px`
- `voice_frame_ms`
- `voice_interruption_budget_ms`
- `voice_live_audio_streaming_enabled`
- `voice_transcriber_stack`
- `voice_endpointing`
- `matrix_snapshot_age_guess_ms`
- `matrix_privileged_input_reader`
- `matrix_x11_warning_acknowledged`
- `realtime_session_limit_s`
- `realtime_expiry_margin_s`
- `realtime_hybrid_enabled`
- `local_voice_wer_threshold`
- `local_voice_spoken_replies_enabled`
- `onboarding_stop_budget_ms`
- `e2e_fixture_host`
- `e2e_fixture_port`
- `e2e_fixture_root`
- `e2e_compositor`
- `drive_task_run_log`
- `game_proof_stop_budget_ms`
- `game_proof_sustained_actions`
- `install_desktop_env`
- `vr_enabled`
- `vr_profile`
- `vr_steamvr_home`
- `vr_driver_dir`
- `vr_control_socket`
- `vr_control_timeout_s`
- `vr_session_timeout_s`
- `vr_profiles`
- `vr_perception_enabled`
- `vr_perception_telemetry_hz`
- `vr_perception_frame_budget_ms`
- `vr_perception_metadata_ring`
- `vr_actuation_enabled`
- `vr_actuation_stop_budget_ms`
- `vr_actuation_freshness_window_ms`
- `vr_game_flavoured`
- `vr_frame_socket`
- `vr_frame_max_edge`
- `vr_frame_rate_hz`
- `ocr_enabled`
- `ocr_tesseract_binary`
- `ocr_languages`
- `ocr_min_confidence`
- `ocr_coverage_threshold`
- `ocr_timeout_s`
- `ocr_vision_provider`
- `ocr_vision_endpoint`
- `visual_enabled`
- `visual_min_confidence`
- `visual_coverage_threshold`
- `visual_timeout_s`
- `visual_provider`
- `visual_endpoint`
- `visual_contrast`
- `spatial_enabled`
- `spatial_store_location`
- `spatial_max_regions`
- `spatial_miss_tolerance`
- `spatial_move_threshold_px`
- `spatial_history_per_region`
- `workflow_enabled`
- `workflow_store_location`
- `workflow_max_workflows`
- `workflow_demote_after_failures`
- `workflow_hypothesis_demos`
- `workflow_history_per_workflow`
- `workflow_min_similarity`
- `practice_enabled`
- `practice_required_rehearsals`
- `practice_min_completion`
- `practice_min_step_accuracy`
- `practice_min_targeting_accuracy`
- `practice_max_step_ms`
- `practice_history_per_workflow`
- `motor_enabled`
- `motor_game_frame_ms`
- `motor_max_pattern_ms`
- `motor_practice_rehearsals`
- `motor_arrival_tolerance`
- `motor_tracking_tolerance`
- `motor_history_per_pattern`
- `motor_store_location`
- `speed_enabled`
- `speed_min_gain_pct`
- `speed_battery_repeats`
- `speed_snapshot_elements`
- `speed_store_location`
- `packs_enabled`
- `packs_directory`
- `clipboard_enabled`
- `clipboard_max_bytes`
- `clipboard_history_enabled`
- `clipboard_restore_prior`
- `keyboard_enabled`
- `keyboard_chord_hold_ms`
- `keyboard_sequence_delay_ms`
- `keyboard_max_sequence_keys`
- `keyboard_require_focus_proof`
- `terminal_enabled`
- `terminal_await_timeout_ms`
- `terminal_poll_interval_ms`
- `terminal_max_command_chars`
- `terminal_require_prompt_proof`
- `movement_enabled`
- `movement_tap_max_ms`
- `movement_default_hold_ms`
- `movement_max_hold_ms`
- `movement_poll_interval_ms`
- `movement_require_release_proof`
- `gamepad_enabled`
- `gamepad_deadzone`
- `gamepad_poll_interval_ms`
- `gamepad_require_readback_proof`
- `gamepad_fast_lane`
- `gamepad_default_profile`
- `mouse_enabled`
- `mouse_step_ms`
- `mouse_fitts_a_ms`
- `mouse_fitts_b_ms`
- `mouse_min_duration_ms`
- `mouse_max_duration_ms`
- `mouse_curvature`
- `mouse_tolerance_px`
- `mouse_require_proof`
- `mouse_drag_slowdown`
- `mouse_hover_default_ms`
- `mouse_default_accel`
- `mouse_compensate_accel`
- `buttons_enabled`
- `buttons_double_click_ms`
- `buttons_click_tolerance_px`
- `buttons_press_ms`
- `buttons_click_gap_ms`
- `buttons_wheel_tick_px`
- `buttons_wheel_step_ms`
- `buttons_smooth_step_ms`
- `buttons_require_proof`
- `overlays_enabled`
- `overlays_require_proof`
- `overlays_focus_settle_ms`
- `overlays_dismiss_settle_ms`
- `overlays_pause_on_overlay`
- `overlays_unknown_policy`
- `escapes_enabled`
- `escapes_require_proof`
- `escapes_esc_window_ms`
- `escapes_settle_ms`
- `escapes_max_layers`
- `escapes_miss_policy`
- `atlas_enabled`
- `atlas_require_proof`
- `atlas_store_location`
- `atlas_max_entries`
- `atlas_steam_seed_enabled`
- `atlas_cross_program_policy`
- `learning_enabled`
- `learning_require_evidence`
- `learning_practice_rehearsals`
- `learning_cross_program_policy`
- `kista_enabled`
- `kista_address`
- `kista_timeout_s`
- `kista_require_gate`
- `challenges_enabled`
- `challenges_require_gate`
- `challenges_max_attempts`
- `challenges_min_confidence`
- `challenges_escalate_on_attestation`
- `grain_enabled`
- `grain_seed`
- `grain_curvature_jitter`
- `grain_speed_jitter`
- `grain_micro_correction_px`
- `grain_overshoot_px`
- `grain_dwell_jitter`
- `grain_typing_jitter`
- `grain_scroll_jitter`
- `unicode_enabled`
- `unicode_require_proof`
- `unicode_max_text_chars`
- `visual_knowledge_enabled`
- `visual_knowledge_require_proof`
- `visual_knowledge_min_confidence`
- `visual_knowledge_max_elements`
- `aesthetic_enabled`
- `aesthetic_require_proof`
- `aesthetic_min_confidence`
- `aesthetic_max_findings`
- `aesthetic_min_taste_examples`
- `art_library_enabled`
- `art_library_require_proof`
- `art_library_min_confidence`
- `art_library_max_results`
- `moving_image_enabled`
- `moving_image_require_proof`
- `moving_image_min_confidence`
- `moving_image_max_results`
- `creative_enabled`
- `creative_require_proof`
- `creative_min_confidence`
- `creative_max_results`
- `creative_max_duration_s`
- `creative_max_frames`
- `creative_duration_tolerance_s`
- `shapes_enabled`
- `shapes_require_proof`
- `shapes_min_confidence`
- `shapes_max_points`
- `shapes_tie_margin`
- `shapes_max_results`
- `motion_enabled`
- `motion_require_proof`
- `motion_min_confidence`
- `motion_max_tracks`
- `motion_max_history`
- `motion_gate_distance`
- `motion_lost_after_s`
- `motion_min_samples`
- `motion_max_horizon_s`
- `paths_enabled`
- `paths_require_proof`
- `paths_min_confidence`
- `paths_max_paths`
- `paths_max_waypoints`
- `paths_divergence_distance`
- `paths_rejoin_distance`
- `paths_turn_penalty`
- `threed_enabled`
- `threed_require_proof`
- `threed_min_confidence`
- `threed_max_volumes`
- `threed_max_faces`
- `threed_occlusion_threshold`
- `threed_eye_separation`
- `threed_focal_length`
- `threed_near_plane`
<!-- /GENERATED -->

One note on the list above: `pause_order` is a ruled setting whose pause lattice is generated from the setting itself by `build_transitions` in the shipped protocol core — the SF-002 fix wave that rebuilt it to the ruled design banked with SF-049 (see CLAIMS C-040 and C-012), and the conformance corpus under `tests/conformance/` grades the table under both orders.

The environment names the build accepts:

<!-- GENERATED:env-names -->
- `SNOWFALL_AESTHETIC_ENABLED`
- `SNOWFALL_AESTHETIC_MAX_FINDINGS`
- `SNOWFALL_AESTHETIC_MIN_CONFIDENCE`
- `SNOWFALL_AESTHETIC_MIN_TASTE_EXAMPLES`
- `SNOWFALL_AESTHETIC_REQUIRE_PROOF`
- `SNOWFALL_ART_LIBRARY_ENABLED`
- `SNOWFALL_ART_LIBRARY_MAX_RESULTS`
- `SNOWFALL_ART_LIBRARY_MIN_CONFIDENCE`
- `SNOWFALL_ART_LIBRARY_REQUIRE_PROOF`
- `SNOWFALL_ATLAS_CROSS_PROGRAM_POLICY`
- `SNOWFALL_ATLAS_ENABLED`
- `SNOWFALL_ATLAS_MAX_ENTRIES`
- `SNOWFALL_ATLAS_REQUIRE_PROOF`
- `SNOWFALL_ATLAS_STEAM_SEED_ENABLED`
- `SNOWFALL_ATLAS_STORE_LOCATION`
- `SNOWFALL_AX_ELEMENT_CAP`
- `SNOWFALL_BRAIN_COMMAND`
- `SNOWFALL_BUDGET_MAX_CONSECUTIVE_FAILURES`
- `SNOWFALL_BUDGET_MAX_REPLANS`
- `SNOWFALL_BUDGET_MAX_STEPS`
- `SNOWFALL_BUTTONS_CLICK_GAP_MS`
- `SNOWFALL_BUTTONS_CLICK_TOLERANCE_PX`
- `SNOWFALL_BUTTONS_DOUBLE_CLICK_MS`
- `SNOWFALL_BUTTONS_ENABLED`
- `SNOWFALL_BUTTONS_PRESS_MS`
- `SNOWFALL_BUTTONS_REQUIRE_PROOF`
- `SNOWFALL_BUTTONS_SMOOTH_STEP_MS`
- `SNOWFALL_BUTTONS_WHEEL_STEP_MS`
- `SNOWFALL_BUTTONS_WHEEL_TICK_PX`
- `SNOWFALL_CHALLENGES_ENABLED`
- `SNOWFALL_CHALLENGES_ESCALATE_ON_ATTESTATION`
- `SNOWFALL_CHALLENGES_MAX_ATTEMPTS`
- `SNOWFALL_CHALLENGES_MIN_CONFIDENCE`
- `SNOWFALL_CHALLENGES_REQUIRE_GATE`
- `SNOWFALL_CLIENT_MIC_CHUNK_MS`
- `SNOWFALL_CLIENT_MIC_COMMAND`
- `SNOWFALL_CLIENT_PORTAL_TIMEOUT_S`
- `SNOWFALL_CLIENT_PTT_BINDING`
- `SNOWFALL_CLIPBOARD_ENABLED`
- `SNOWFALL_CLIPBOARD_HISTORY_ENABLED`
- `SNOWFALL_CLIPBOARD_MAX_BYTES`
- `SNOWFALL_CLIPBOARD_RESTORE_PRIOR`
- `SNOWFALL_COMMAND_FRESHNESS_WINDOW_MS`
- `SNOWFALL_CONFIRM_PROMPT_TIMEOUT_S`
- `SNOWFALL_CREATIVE_DURATION_TOLERANCE_S`
- `SNOWFALL_CREATIVE_ENABLED`
- `SNOWFALL_CREATIVE_MAX_DURATION_S`
- `SNOWFALL_CREATIVE_MAX_FRAMES`
- `SNOWFALL_CREATIVE_MAX_RESULTS`
- `SNOWFALL_CREATIVE_MIN_CONFIDENCE`
- `SNOWFALL_CREATIVE_REQUIRE_PROOF`
- `SNOWFALL_DECIDER_ENABLED`
- `SNOWFALL_DRIVE_TASK_RUN_LOG`
- `SNOWFALL_E2E_COMPOSITOR`
- `SNOWFALL_E2E_FIXTURE_HOST`
- `SNOWFALL_E2E_FIXTURE_PORT`
- `SNOWFALL_E2E_FIXTURE_ROOT`
- `SNOWFALL_ESCAPES_ENABLED`
- `SNOWFALL_ESCAPES_ESC_WINDOW_MS`
- `SNOWFALL_ESCAPES_MAX_LAYERS`
- `SNOWFALL_ESCAPES_MISS_POLICY`
- `SNOWFALL_ESCAPES_REQUIRE_PROOF`
- `SNOWFALL_ESCAPES_SETTLE_MS`
- `SNOWFALL_FRAME_FPS_DESKTOP`
- `SNOWFALL_FRAME_FPS_GAME`
- `SNOWFALL_FRAME_FPS_LIVE`
- `SNOWFALL_FRAME_KEYFRAME_INTERVAL_S`
- `SNOWFALL_FRAME_LONGEST_EDGE`
- `SNOWFALL_FRAME_MATERIAL_DIFF`
- `SNOWFALL_GAMEPAD_DEADZONE`
- `SNOWFALL_GAMEPAD_DEFAULT_PROFILE`
- `SNOWFALL_GAMEPAD_ENABLED`
- `SNOWFALL_GAMEPAD_FAST_LANE`
- `SNOWFALL_GAMEPAD_POLL_INTERVAL_MS`
- `SNOWFALL_GAMEPAD_REQUIRE_READBACK_PROOF`
- `SNOWFALL_GAME_PROOF_STOP_BUDGET_MS`
- `SNOWFALL_GAME_PROOF_SUSTAINED_ACTIONS`
- `SNOWFALL_GATE_CONFIRM_EXPIRY_S`
- `SNOWFALL_GATE_TIMEOUT_S`
- `SNOWFALL_GRAIN_CURVATURE_JITTER`
- `SNOWFALL_GRAIN_DWELL_JITTER`
- `SNOWFALL_GRAIN_ENABLED`
- `SNOWFALL_GRAIN_MICRO_CORRECTION_PX`
- `SNOWFALL_GRAIN_OVERSHOOT_PX`
- `SNOWFALL_GRAIN_SCROLL_JITTER`
- `SNOWFALL_GRAIN_SEED`
- `SNOWFALL_GRAIN_SPEED_JITTER`
- `SNOWFALL_GRAIN_TYPING_JITTER`
- `SNOWFALL_HEARTBEAT_INTERVAL_S`
- `SNOWFALL_HEARTBEAT_MISSED_LIMIT`
- `SNOWFALL_HOST`
- `SNOWFALL_HUGR_GATE_URL`
- `SNOWFALL_INSTALL_DESKTOP_ENV`
- `SNOWFALL_INSTALL_TOKEN`
- `SNOWFALL_INSTANT_COMMANDS_ENABLED`
- `SNOWFALL_JOURNAL_LOCATION`
- `SNOWFALL_KEYBOARD_CHORD_HOLD_MS`
- `SNOWFALL_KEYBOARD_ENABLED`
- `SNOWFALL_KEYBOARD_MAX_SEQUENCE_KEYS`
- `SNOWFALL_KEYBOARD_REQUIRE_FOCUS_PROOF`
- `SNOWFALL_KEYBOARD_SEQUENCE_DELAY_MS`
- `SNOWFALL_KILLSWITCH_ESC_HOLD_S`
- `SNOWFALL_KILLSWITCH_ESC_WINDOW_S`
- `SNOWFALL_KILLSWITCH_FALLBACK_CHORD`
- `SNOWFALL_KILLSWITCH_PREEMPT_THRESHOLD_PX`
- `SNOWFALL_KISTA_ADDRESS`
- `SNOWFALL_KISTA_ENABLED`
- `SNOWFALL_KISTA_REQUIRE_GATE`
- `SNOWFALL_KISTA_TIMEOUT_S`
- `SNOWFALL_LEARNING_CROSS_PROGRAM_POLICY`
- `SNOWFALL_LEARNING_ENABLED`
- `SNOWFALL_LEARNING_PRACTICE_REHEARSALS`
- `SNOWFALL_LEARNING_REQUIRE_EVIDENCE`
- `SNOWFALL_LOCAL_VOICE_SPOKEN_REPLIES_ENABLED`
- `SNOWFALL_LOCAL_VOICE_WER_THRESHOLD`
- `SNOWFALL_LOG_LOCATION`
- `SNOWFALL_LOOP_HASH_REPEAT_LIMIT`
- `SNOWFALL_MATRIX_PRIVILEGED_INPUT_READER`
- `SNOWFALL_MATRIX_SNAPSHOT_AGE_GUESS_MS`
- `SNOWFALL_MATRIX_X11_WARNING_ACKNOWLEDGED`
- `SNOWFALL_MCP_ALLOW_NONLOOPBACK`
- `SNOWFALL_MCP_HOST`
- `SNOWFALL_MCP_PORT`
- `SNOWFALL_MCP_TLS_CERT`
- `SNOWFALL_MCP_TLS_KEY`
- `SNOWFALL_MCP_TOKEN`
- `SNOWFALL_MODE`
- `SNOWFALL_MODE_PLAN_TTL_S`
- `SNOWFALL_MOTION_ENABLED`
- `SNOWFALL_MOTION_GATE_DISTANCE`
- `SNOWFALL_MOTION_LOST_AFTER_S`
- `SNOWFALL_MOTION_MAX_HISTORY`
- `SNOWFALL_MOTION_MAX_HORIZON_S`
- `SNOWFALL_MOTION_MAX_TRACKS`
- `SNOWFALL_MOTION_MIN_CONFIDENCE`
- `SNOWFALL_MOTION_MIN_SAMPLES`
- `SNOWFALL_MOTION_REQUIRE_PROOF`
- `SNOWFALL_MOTOR_ARRIVAL_TOLERANCE`
- `SNOWFALL_MOTOR_ENABLED`
- `SNOWFALL_MOTOR_GAME_FRAME_MS`
- `SNOWFALL_MOTOR_HISTORY_PER_PATTERN`
- `SNOWFALL_MOTOR_MAX_PATTERN_MS`
- `SNOWFALL_MOTOR_PRACTICE_REHEARSALS`
- `SNOWFALL_MOTOR_STORE_LOCATION`
- `SNOWFALL_MOTOR_TRACKING_TOLERANCE`
- `SNOWFALL_MOUSE_COMPENSATE_ACCEL`
- `SNOWFALL_MOUSE_CURVATURE`
- `SNOWFALL_MOUSE_DEFAULT_ACCEL`
- `SNOWFALL_MOUSE_DRAG_SLOWDOWN`
- `SNOWFALL_MOUSE_ENABLED`
- `SNOWFALL_MOUSE_FITTS_A_MS`
- `SNOWFALL_MOUSE_FITTS_B_MS`
- `SNOWFALL_MOUSE_HOVER_DEFAULT_MS`
- `SNOWFALL_MOUSE_MAX_DURATION_MS`
- `SNOWFALL_MOUSE_MIN_DURATION_MS`
- `SNOWFALL_MOUSE_REQUIRE_PROOF`
- `SNOWFALL_MOUSE_STEP_MS`
- `SNOWFALL_MOUSE_TOLERANCE_PX`
- `SNOWFALL_MOVEMENT_DEFAULT_HOLD_MS`
- `SNOWFALL_MOVEMENT_ENABLED`
- `SNOWFALL_MOVEMENT_MAX_HOLD_MS`
- `SNOWFALL_MOVEMENT_POLL_INTERVAL_MS`
- `SNOWFALL_MOVEMENT_REQUIRE_RELEASE_PROOF`
- `SNOWFALL_MOVEMENT_TAP_MAX_MS`
- `SNOWFALL_MOVING_IMAGE_ENABLED`
- `SNOWFALL_MOVING_IMAGE_MAX_RESULTS`
- `SNOWFALL_MOVING_IMAGE_MIN_CONFIDENCE`
- `SNOWFALL_MOVING_IMAGE_REQUIRE_PROOF`
- `SNOWFALL_OCR_COVERAGE_THRESHOLD`
- `SNOWFALL_OCR_ENABLED`
- `SNOWFALL_OCR_LANGUAGES`
- `SNOWFALL_OCR_MIN_CONFIDENCE`
- `SNOWFALL_OCR_TESSERACT_BINARY`
- `SNOWFALL_OCR_TIMEOUT_S`
- `SNOWFALL_OCR_VISION_ENDPOINT`
- `SNOWFALL_OCR_VISION_PROVIDER`
- `SNOWFALL_ONBOARDING_STOP_BUDGET_MS`
- `SNOWFALL_OVERLAYS_DISMISS_SETTLE_MS`
- `SNOWFALL_OVERLAYS_ENABLED`
- `SNOWFALL_OVERLAYS_FOCUS_SETTLE_MS`
- `SNOWFALL_OVERLAYS_PAUSE_ON_OVERLAY`
- `SNOWFALL_OVERLAYS_REQUIRE_PROOF`
- `SNOWFALL_OVERLAYS_UNKNOWN_POLICY`
- `SNOWFALL_PACKS_DIRECTORY`
- `SNOWFALL_PACKS_ENABLED`
- `SNOWFALL_PATHS_DIVERGENCE_DISTANCE`
- `SNOWFALL_PATHS_ENABLED`
- `SNOWFALL_PATHS_MAX_PATHS`
- `SNOWFALL_PATHS_MAX_WAYPOINTS`
- `SNOWFALL_PATHS_MIN_CONFIDENCE`
- `SNOWFALL_PATHS_REJOIN_DISTANCE`
- `SNOWFALL_PATHS_REQUIRE_PROOF`
- `SNOWFALL_PATHS_TURN_PENALTY`
- `SNOWFALL_PAUSE_ORDER`
- `SNOWFALL_PORT`
- `SNOWFALL_PRACTICE_ENABLED`
- `SNOWFALL_PRACTICE_HISTORY_PER_WORKFLOW`
- `SNOWFALL_PRACTICE_MAX_STEP_MS`
- `SNOWFALL_PRACTICE_MIN_COMPLETION`
- `SNOWFALL_PRACTICE_MIN_STEP_ACCURACY`
- `SNOWFALL_PRACTICE_MIN_TARGETING_ACCURACY`
- `SNOWFALL_PRACTICE_REQUIRED_REHEARSALS`
- `SNOWFALL_PREDICATE_REQUIREMENTS`
- `SNOWFALL_PROBE_BUDGET_S`
- `SNOWFALL_PROVIDER_BUDGET_DECIDER_MS`
- `SNOWFALL_PROVIDER_BUDGET_PLANNER_MS`
- `SNOWFALL_PROVIDER_BUDGET_REALTIME_MS`
- `SNOWFALL_PROVIDER_BUDGET_TRANSCRIBER_MS`
- `SNOWFALL_PROVIDER_DECIDER`
- `SNOWFALL_PROVIDER_DECIDER_ENDPOINT`
- `SNOWFALL_PROVIDER_KEYRING_SERVICE`
- `SNOWFALL_PROVIDER_PLANNER`
- `SNOWFALL_PROVIDER_PLANNER_ENDPOINT`
- `SNOWFALL_PROVIDER_PREFERRED_CAPABILITIES`
- `SNOWFALL_PROVIDER_REALTIME`
- `SNOWFALL_PROVIDER_REALTIME_ENDPOINT`
- `SNOWFALL_PROVIDER_REQUIRED_CAPABILITIES`
- `SNOWFALL_PROVIDER_TIMEOUT_S`
- `SNOWFALL_PROVIDER_TRANSCRIBER`
- `SNOWFALL_PROVIDER_TRANSCRIBER_ENDPOINT`
- `SNOWFALL_REALTIME_EXPIRY_MARGIN_S`
- `SNOWFALL_REALTIME_HYBRID_ENABLED`
- `SNOWFALL_REALTIME_SESSION_LIMIT_S`
- `SNOWFALL_RULEBOOK_SEND_COUNTDOWN_S`
- `SNOWFALL_RUN_LOG_LOCATION`
- `SNOWFALL_SHAPES_ENABLED`
- `SNOWFALL_SHAPES_MAX_POINTS`
- `SNOWFALL_SHAPES_MAX_RESULTS`
- `SNOWFALL_SHAPES_MIN_CONFIDENCE`
- `SNOWFALL_SHAPES_REQUIRE_PROOF`
- `SNOWFALL_SHAPES_TIE_MARGIN`
- `SNOWFALL_SPATIAL_ENABLED`
- `SNOWFALL_SPATIAL_HISTORY_PER_REGION`
- `SNOWFALL_SPATIAL_MAX_REGIONS`
- `SNOWFALL_SPATIAL_MISS_TOLERANCE`
- `SNOWFALL_SPATIAL_MOVE_THRESHOLD_PX`
- `SNOWFALL_SPATIAL_STORE_LOCATION`
- `SNOWFALL_SPEED_BATTERY_REPEATS`
- `SNOWFALL_SPEED_ENABLED`
- `SNOWFALL_SPEED_MIN_GAIN_PCT`
- `SNOWFALL_SPEED_SNAPSHOT_ELEMENTS`
- `SNOWFALL_SPEED_STORE_LOCATION`
- `SNOWFALL_TERMINAL_AWAIT_TIMEOUT_MS`
- `SNOWFALL_TERMINAL_ENABLED`
- `SNOWFALL_TERMINAL_MAX_COMMAND_CHARS`
- `SNOWFALL_TERMINAL_POLL_INTERVAL_MS`
- `SNOWFALL_TERMINAL_REQUIRE_PROMPT_PROOF`
- `SNOWFALL_THREED_ENABLED`
- `SNOWFALL_THREED_EYE_SEPARATION`
- `SNOWFALL_THREED_FOCAL_LENGTH`
- `SNOWFALL_THREED_MAX_FACES`
- `SNOWFALL_THREED_MAX_VOLUMES`
- `SNOWFALL_THREED_MIN_CONFIDENCE`
- `SNOWFALL_THREED_NEAR_PLANE`
- `SNOWFALL_THREED_OCCLUSION_THRESHOLD`
- `SNOWFALL_THREED_REQUIRE_PROOF`
- `SNOWFALL_UNICODE_ENABLED`
- `SNOWFALL_UNICODE_MAX_TEXT_CHARS`
- `SNOWFALL_UNICODE_REQUIRE_PROOF`
- `SNOWFALL_VERIFY_POLL_S`
- `SNOWFALL_VERIFY_QUIESCENCE_S`
- `SNOWFALL_VERIFY_SETTLE_TIMEOUT_S`
- `SNOWFALL_VISUAL_CONTRAST`
- `SNOWFALL_VISUAL_COVERAGE_THRESHOLD`
- `SNOWFALL_VISUAL_ENABLED`
- `SNOWFALL_VISUAL_ENDPOINT`
- `SNOWFALL_VISUAL_KNOWLEDGE_ENABLED`
- `SNOWFALL_VISUAL_KNOWLEDGE_MAX_ELEMENTS`
- `SNOWFALL_VISUAL_KNOWLEDGE_MIN_CONFIDENCE`
- `SNOWFALL_VISUAL_KNOWLEDGE_REQUIRE_PROOF`
- `SNOWFALL_VISUAL_MIN_CONFIDENCE`
- `SNOWFALL_VISUAL_PROVIDER`
- `SNOWFALL_VISUAL_TIMEOUT_S`
- `SNOWFALL_VOICE_ENDPOINTING`
- `SNOWFALL_VOICE_FRAME_MS`
- `SNOWFALL_VOICE_INTERRUPTION_BUDGET_MS`
- `SNOWFALL_VOICE_LIVE_AUDIO_STREAMING_ENABLED`
- `SNOWFALL_VOICE_TRANSCRIBER_STACK`
- `SNOWFALL_VR_ACTUATION_ENABLED`
- `SNOWFALL_VR_ACTUATION_FRESHNESS_WINDOW_MS`
- `SNOWFALL_VR_ACTUATION_STOP_BUDGET_MS`
- `SNOWFALL_VR_CONTROL_SOCKET`
- `SNOWFALL_VR_CONTROL_TIMEOUT_S`
- `SNOWFALL_VR_DRIVER_DIR`
- `SNOWFALL_VR_ENABLED`
- `SNOWFALL_VR_FRAME_MAX_EDGE`
- `SNOWFALL_VR_FRAME_RATE_HZ`
- `SNOWFALL_VR_FRAME_SOCKET`
- `SNOWFALL_VR_GAME_FLAVOURED`
- `SNOWFALL_VR_PERCEPTION_ENABLED`
- `SNOWFALL_VR_PERCEPTION_FRAME_BUDGET_MS`
- `SNOWFALL_VR_PERCEPTION_METADATA_RING`
- `SNOWFALL_VR_PERCEPTION_TELEMETRY_HZ`
- `SNOWFALL_VR_PROFILE`
- `SNOWFALL_VR_PROFILES`
- `SNOWFALL_VR_SESSION_TIMEOUT_S`
- `SNOWFALL_VR_STEAMVR_HOME`
- `SNOWFALL_WORKFLOW_DEMOTE_AFTER_FAILURES`
- `SNOWFALL_WORKFLOW_ENABLED`
- `SNOWFALL_WORKFLOW_HISTORY_PER_WORKFLOW`
- `SNOWFALL_WORKFLOW_HYPOTHESIS_DEMOS`
- `SNOWFALL_WORKFLOW_MAX_WORKFLOWS`
- `SNOWFALL_WORKFLOW_MIN_SIMILARITY`
- `SNOWFALL_WORKFLOW_STORE_LOCATION`
<!-- /GENERATED -->

## The guided first task

With onboarding complete, ask SnowFall to do the guided fixture task
from the bench corpus (BENCHMARKS.md): it negotiates, reads a frame,
takes an accessibility snapshot, plans, asks you to confirm, acts,
and tears down. If you stall anywhere following this guide, that is
a documentation defect — the SF-046 stranger test logs stalls
exactly that way.
