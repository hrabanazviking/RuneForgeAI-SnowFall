// SnowFall VR server tracked-device provider (SF-050).
//
// Owns the virtual devices: reads the profile from driver settings,
// starts the control channel, registers the HMD and both controllers
// with vrserver, and pushes their poses every server frame.
#pragma once

#include "openvr_driver.h"

#include "control_channel.h"
#include "controller_driver.h"
#include "driver_settings.h"
#include "hmd_driver.h"

#include <memory>

namespace snowfall_vr
{

class Provider final : public vr::IServerTrackedDeviceProvider
{
public:
    Provider() = default;
    ~Provider() = default;

    vr::EVRInitError Init( vr::IVRDriverContext *driverContext ) override;
    void Cleanup() override;
    const char * const *GetInterfaceVersions() override;
    void RunFrame() override;
    bool ShouldBlockStandbyMode() override;
    void EnterStandby() override;
    void LeaveStandby() override;

private:
    DriverSettings m_settings;
    ControlChannel m_channel;
    std::unique_ptr<HmdDriver> m_hmd;
    std::unique_ptr<ControllerDriver> m_left;
    std::unique_ptr<ControllerDriver> m_right;
};

} // namespace snowfall_vr
