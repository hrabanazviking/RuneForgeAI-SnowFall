// SnowFall VR provider implementation (SF-050).
#include "provider.h"

namespace snowfall_vr
{

vr::EVRInitError Provider::Init( vr::IVRDriverContext *driverContext )
{
    VR_INIT_SERVER_DRIVER_CONTEXT( driverContext );
    m_settings = DriverSettings::Load();

    std::string socketPath = m_settings.controlSocket;
    if ( socketPath.empty() )
    {
        const char *home = std::getenv( "HOME" );
        socketPath = std::string( home ? home : "/tmp" ) + "/.local/state/snowfall/snowfall-vr.sock";
    }
    m_channel.Start( socketPath, m_settings.profileName ); // failure is non-fatal: default poses still serve

    m_hmd = std::make_unique<HmdDriver>( m_settings, m_channel );
    if ( !vr::VRServerDriverHost()->TrackedDeviceAdded( m_hmd->Serial().c_str(), vr::TrackedDeviceClass_HMD, m_hmd.get() ) )
    {
        m_hmd.reset();
        return vr::VRInitError_Driver_Failed;
    }
    m_left = std::make_unique<ControllerDriver>( m_settings, m_channel, true );
    vr::VRServerDriverHost()->TrackedDeviceAdded( m_left->Serial().c_str(), vr::TrackedDeviceClass_Controller, m_left.get() );
    m_right = std::make_unique<ControllerDriver>( m_settings, m_channel, false );
    vr::VRServerDriverHost()->TrackedDeviceAdded( m_right->Serial().c_str(), vr::TrackedDeviceClass_Controller, m_right.get() );
    return vr::VRInitError_None;
}

void Provider::Cleanup()
{
    m_channel.Stop();
    m_right.reset();
    m_left.reset();
    m_hmd.reset();
    VR_CLEANUP_SERVER_DRIVER_CONTEXT();
}

const char * const *Provider::GetInterfaceVersions()
{
    return vr::k_InterfaceVersions;
}

void Provider::RunFrame()
{
    if ( m_hmd && m_hmd->ObjectId() != vr::k_unTrackedDeviceIndexInvalid )
    {
        vr::DriverPose_t pose = m_hmd->GetPose();
        vr::VRServerDriverHost()->TrackedDevicePoseUpdated( m_hmd->ObjectId(), pose, sizeof( vr::DriverPose_t ) );
    }
    for ( ControllerDriver *controller : { m_left.get(), m_right.get() } )
    {
        if ( controller && controller->ObjectId() != vr::k_unTrackedDeviceIndexInvalid )
        {
            vr::DriverPose_t pose = controller->GetPose();
            vr::VRServerDriverHost()->TrackedDevicePoseUpdated( controller->ObjectId(), pose, sizeof( vr::DriverPose_t ) );
            controller->PushInputs(); // SF-052: driven inputs ride the same frame
        }
    }
}

bool Provider::ShouldBlockStandbyMode() { return false; }
void Provider::EnterStandby() {}
void Provider::LeaveStandby() {}

} // namespace snowfall_vr
