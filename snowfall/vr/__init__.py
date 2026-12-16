"""SnowFall VR pack (SF-050): a virtual PCVR headset for SteamVR.

Optional by design - a machine without SteamVR (or with the pack
disabled in config) has no VR surface and the desktop product is
unaffected. See docs/VR-DESIGN.md for the design and the honest
scope of the headset simulation.
"""
from snowfall.vr.profiles import (DEFAULT_PROFILES, HeadsetProfile,
                                  get_profile, load_profiles)
from snowfall.vr.perception import (EyeFrameSource, SyntheticStereoSource,
                                    VRPerception)
from snowfall.vr.actuation import VRActuator, VRStopReport, expand_vr_actions
from snowfall.vr.session import VRSession, VRSessionError
from snowfall.vr.gate_profile import (VR_ACTIONS, VRProfile,
                                      bind_vr_session, classify_vr_action,
                                      judge_vr_action, vr_profile_for_mode,
                                      wearing_line)

__all__ = ["DEFAULT_PROFILES", "EyeFrameSource", "HeadsetProfile",
           "SyntheticStereoSource", "VRActuator", "VRPerception", "VRSession",
           "VRSessionError", "VRStopReport", "expand_vr_actions",
           "get_profile", "load_profiles", "VR_ACTIONS", "VRProfile",
           "bind_vr_session", "classify_vr_action", "judge_vr_action",
           "vr_profile_for_mode", "wearing_line"]
