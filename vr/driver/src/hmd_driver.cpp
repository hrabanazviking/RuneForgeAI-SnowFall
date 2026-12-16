// SnowFall virtual HMD device driver implementation (SF-050).
#include "hmd_driver.h"

#include <cmath>
#include <cstring>

namespace snowfall_vr
{
namespace
{
vr::DriverPose_t StandingPose( const PoseState &state )
{
    vr::DriverPose_t pose {};
    pose.poseTimeOffset = 0.0;
    pose.qWorldFromDriverRotation = { 1.0, 0.0, 0.0, 0.0 };
    pose.vecWorldFromDriverTranslation[ 0 ] = 0.0;
    pose.vecWorldFromDriverTranslation[ 1 ] = 0.0;
    pose.vecWorldFromDriverTranslation[ 2 ] = 0.0;
    pose.qDriverFromHeadRotation = { 1.0, 0.0, 0.0, 0.0 };
    pose.vecDriverFromHeadTranslation[ 0 ] = 0.0;
    pose.vecDriverFromHeadTranslation[ 1 ] = 0.0;
    pose.vecDriverFromHeadTranslation[ 2 ] = 0.0;
    if ( state.valid )
    {
        pose.vecPosition[ 0 ] = state.position[ 0 ];
        pose.vecPosition[ 1 ] = state.position[ 1 ];
        pose.vecPosition[ 2 ] = state.position[ 2 ];
        pose.qRotation = { state.rotation[ 0 ], state.rotation[ 1 ], state.rotation[ 2 ], state.rotation[ 3 ] };
    }
    else
    {
        // Built-in standing pose: 1.6 m eye height at the origin,
        // facing -Z (SteamVR room forward).
        pose.vecPosition[ 0 ] = 0.0;
        pose.vecPosition[ 1 ] = 1.6;
        pose.vecPosition[ 2 ] = 0.0;
        pose.qRotation = { 1.0, 0.0, 0.0, 0.0 };
    }
    pose.result = vr::TrackingResult_Running_OK;
    pose.poseIsValid = true;
    pose.willDriftInYaw = false;
    pose.shouldApplyHeadModel = false;
    pose.deviceIsConnected = true;
    return pose;
}
} // namespace

HmdDriver::HmdDriver( const DriverSettings &settings, ControlChannel &channel )
    : m_settings( settings ), m_channel( channel )
{
}

vr::EVRInitError HmdDriver::Activate( uint32_t objectId )
{
    m_objectId = objectId;
    vr::PropertyContainerHandle_t container =
        vr::VRProperties()->TrackedDeviceToPropertyContainer( m_objectId );
    vr::VRProperties()->SetStringProperty( container, vr::Prop_ModelNumber_String, m_settings.modelNumber.c_str() );
    vr::VRProperties()->SetStringProperty( container, vr::Prop_ManufacturerName_String, m_settings.manufacturerName.c_str() );
    vr::VRProperties()->SetStringProperty( container, vr::Prop_SerialNumber_String, m_settings.serialNumber.c_str() );
    vr::VRProperties()->SetStringProperty( container, vr::Prop_RenderModelName_String, m_settings.modelNumber.c_str() );
    vr::VRProperties()->SetStringProperty( container, vr::Prop_TrackingSystemName_String, m_settings.trackingSystemName.c_str() );
    vr::VRProperties()->SetFloatProperty( container, vr::Prop_DisplayFrequency_Float, m_settings.displayFrequency );
    vr::VRProperties()->SetFloatProperty( container, vr::Prop_SecondsFromVsyncToPhotons_Float,
                                          m_settings.displayFrequency > 0.0f ? 1.0f / m_settings.displayFrequency : 0.011f );
    // SF-054: no display component is claimed - this headset is a
    // virtual display only. Claiming a display component makes the
    // compositor attempt a direct-mode DRM lease for a display that
    // does not exist (VRInitError_Compositor_CannotDRMLeaseDisplay,
    // observed live 2026-12-15); the virtual display component is
    // the compositor's road to this driver. The IVRDisplayComponent
    // interface is still served (render size, projection, viewport)
    // for vrserver's own queries.
    vr::VRProperties()->SetBoolProperty( container, vr::Prop_HasDisplayComponent_Bool, false );
    vr::VRProperties()->SetBoolProperty( container, vr::Prop_HasVirtualDisplayComponent_Bool, true );
    m_tap.Configure( m_settings.controlSocket, m_settings.renderWidth, m_settings.renderHeight, m_settings.displayFrequency );
    vr::VRProperties()->SetBoolProperty( container, vr::Prop_ContainsProximitySensor_Bool, false );
    vr::VRProperties()->SetBoolProperty( container, vr::Prop_DeviceCanPowerOff_Bool, true );
    vr::VRProperties()->SetStringProperty( container, vr::Prop_RegisteredDeviceType_String,
                                           ( m_settings.trackingSystemName + "/snowfall_vr_hmd" ).c_str() );
    return vr::VRInitError_None;
}

void HmdDriver::Deactivate() { m_objectId = vr::k_unTrackedDeviceIndexInvalid; }
void HmdDriver::EnterStandby() {}

void *HmdDriver::GetComponent( const char *componentNameAndVersion )
{
    if ( std::strcmp( componentNameAndVersion, vr::IVRDisplayComponent_Version ) == 0 )
        return static_cast<vr::IVRDisplayComponent *>( this );
    if ( std::strcmp( componentNameAndVersion, vr::IVRVirtualDisplay_Version ) == 0 )
        return static_cast<vr::IVRVirtualDisplay *>( this );
    return nullptr;
}

void HmdDriver::DebugRequest( const char *request, char *responseBuffer, uint32_t responseBufferSize )
{
    if ( responseBufferSize == 0 ) return;
    std::string reply = "{\"profile\":\"" + m_settings.profileName + "\"}";
    if ( std::strcmp( request, "profile" ) != 0 ) reply = "{}";
    std::strncpy( responseBuffer, reply.c_str(), responseBufferSize - 1 );
    responseBuffer[ responseBufferSize - 1 ] = '\0';
}

vr::DriverPose_t HmdDriver::GetPose()
{
    m_channel.NotePoseServe(); // SF-051: one honest count per serve
    return StandingPose( m_channel.GetPose( "hmd" ) );
}

void HmdDriver::GetWindowBounds( int32_t *x, int32_t *y, uint32_t *width, uint32_t *height )
{
    *x = 0;
    *y = 0;
    *width = static_cast<uint32_t>( m_settings.renderWidth );
    *height = static_cast<uint32_t>( m_settings.renderHeight );
}

bool HmdDriver::IsDisplayOnDesktop() { return false; }
bool HmdDriver::IsDisplayRealDisplay() { return false; }

void HmdDriver::GetRecommendedRenderTargetSize( uint32_t *width, uint32_t *height )
{
    *width = static_cast<uint32_t>( m_settings.renderWidth );
    *height = static_cast<uint32_t>( m_settings.renderHeight );
}

void HmdDriver::GetEyeOutputViewport( vr::EVREye eye, uint32_t *x, uint32_t *y, uint32_t *width, uint32_t *height )
{
    *y = 0;
    *width = static_cast<uint32_t>( m_settings.renderWidth );
    *height = static_cast<uint32_t>( m_settings.renderHeight );
    *x = ( eye == vr::Eye_Right ) ? *width : 0;
}

void HmdDriver::GetProjectionRaw( vr::EVREye, float *left, float *right, float *top, float *bottom )
{
    // Symmetric per-eye projection from the profile FOV. The profile's
    // horizontal FOV is the combined figure; each eye sees half of it
    // around its own forward axis in this simulation.
    const double halfH = ( static_cast<double>( m_settings.fovHorizontalDeg ) * 0.5 ) * 3.141592653589793 / 180.0;
    const double halfV = ( static_cast<double>( m_settings.fovVerticalDeg ) * 0.5 ) * 3.141592653589793 / 180.0;
    const float tanH = static_cast<float>( std::tan( halfH ) );
    const float tanV = static_cast<float>( std::tan( halfV ) );
    *left = -tanH;
    *right = tanH;
    *top = tanV;
    *bottom = -tanV;
}

vr::DistortionCoordinates_t HmdDriver::ComputeDistortion( vr::EVREye, float u, float v )
{
    // No lens in a virtual headset: distortion is the identity map.
    vr::DistortionCoordinates_t out {};
    out.rfRed[ 0 ] = u;   out.rfRed[ 1 ] = v;
    out.rfGreen[ 0 ] = u; out.rfGreen[ 1 ] = v;
    out.rfBlue[ 0 ] = u;  out.rfBlue[ 1 ] = v;
    return out;
}

void HmdDriver::Present( const vr::PresentInfo_t *pPresentInfo, uint32_t )
{
    if ( !pPresentInfo ) return;
    m_tap.OnPresent( static_cast<uint64_t>( pPresentInfo->backbufferTextureHandle ),
                     pPresentInfo->nFrameId, pPresentInfo->flVSyncTimeInSeconds );
}

void HmdDriver::WaitForPresent() { m_tap.WaitForPresent(); }

bool HmdDriver::GetTimeSinceLastVsync( float *pfSecondsSinceLastVsync, uint64_t *pulFrameCounter )
{
    if ( pfSecondsSinceLastVsync ) *pfSecondsSinceLastVsync = static_cast<float>( m_tap.SecondsSinceLastPresent() );
    if ( pulFrameCounter ) *pulFrameCounter = m_tap.FrameCounter();
    return true;
}

bool HmdDriver::ComputeInverseDistortion( vr::HmdVector2_t *result, vr::EVREye, uint32_t, float u, float v )
{
    if ( !result ) return false;
    result->v[ 0 ] = u;
    result->v[ 1 ] = v;
    return true;
}

} // namespace snowfall_vr
