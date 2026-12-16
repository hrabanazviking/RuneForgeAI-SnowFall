// SnowFall VR driver settings (SF-050).
//
// The driver's identity IS a headset profile. SnowFall's Python pack
// renders the chosen profile into the driver's default.vrsettings
// (section "driver_snowfall_vr") at session-install time; the driver
// reads it back through IVRSettings. Nothing about a specific headset
// is compiled in: swap the profile in config and the same driver binary
// wears a different headset.
#pragma once

#include <string>

namespace snowfall_vr
{

struct DriverSettings
{
    std::string profileName = "quest3";
    std::string modelNumber = "Meta Quest 3";
    std::string manufacturerName = "Oculus";
    std::string serialNumber = "SFV1-QUEST3-0001";
    std::string trackingSystemName = "oculus";
    int32_t renderWidth = 2064;
    int32_t renderHeight = 2208;
    float displayFrequency = 90.0f;
    float fovHorizontalDeg = 110.0f;
    float fovVerticalDeg = 96.0f;
    std::string controllerType = "oculus_touch";
    std::string inputProfilePath = "{snowfall_vr}/input/oculus_touch_profile.json";
    std::string controlSocket; // empty = driver default under the driver dir
    std::string frameSocket;   // SF-051 frame channel; empty = derived from controlSocket
    int32_t frameMaxEdge = 512;  // SF-051 tap downscale: longest edge of forwarded frames
    float frameRateHz = 30.0f;   // SF-051 tap forward rate limit per eye

    static DriverSettings Load();
};

} // namespace snowfall_vr
