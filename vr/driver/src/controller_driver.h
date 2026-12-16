// SnowFall virtual controller device driver (SF-050).
//
// One instance per hand. Presents the profile's controller identity
// (controller type string + input profile) and a pose served from the
// control channel (built-in hand offsets until SnowFall sets poses).
// The input components declared here are exactly the sources the
// generated input profile declares; driving them is SF-052's work.
#pragma once

#include "openvr_driver.h"

#include "control_channel.h"
#include "driver_settings.h"

#include <map>
#include <string>
#include <vector>

namespace snowfall_vr
{

class ControllerDriver final : public vr::ITrackedDeviceServerDriver
{
public:
    ControllerDriver( const DriverSettings &settings, ControlChannel &channel, bool leftHand );
    ~ControllerDriver() = default;

    vr::EVRInitError Activate( uint32_t objectId ) override;
    void Deactivate() override;
    void EnterStandby() override;
    void *GetComponent( const char *componentNameAndVersion ) override;
    void DebugRequest( const char *request, char *responseBuffer, uint32_t responseBufferSize ) override;
    vr::DriverPose_t GetPose() override;

    // SF-052: push the channel's commanded input state into the
    // SteamVR input components (change-only; called every RunFrame).
    void PushInputs();

    uint32_t ObjectId() const { return m_objectId; }
    const std::string &Serial() const { return m_serial; }
    const char *ChannelName() const { return m_leftHand ? "left" : "right"; }

private:
    DriverSettings m_settings;
    ControlChannel &m_channel;
    bool m_leftHand;
    std::string m_serial;
    uint32_t m_objectId = vr::k_unTrackedDeviceIndexInvalid;
    std::vector<vr::VRInputComponentHandle_t> m_components;
    std::map<std::string, vr::VRInputComponentHandle_t> m_boolComponents;
    std::map<std::string, vr::VRInputComponentHandle_t> m_scalarComponents;
    std::map<std::string, bool> m_lastBools;
    std::map<std::string, double> m_lastScalars;
};

} // namespace snowfall_vr
