// SnowFall virtual HMD device driver (SF-050).
//
// Presents the profiled headset to SteamVR: identity properties from
// the driver settings, a fictional (non-desktop) display component
// whose render target and projection come from the profile, and a
// pose served from the control channel (built-in standing pose until
// SnowFall sets one). Original code against the published OpenVR
// driver API (vendored headers under ../third_party/openvr).
#pragma once

#include "openvr_driver.h"

#include "control_channel.h"
#include "frame_tap.h"
#include "driver_settings.h"

#include <string>

namespace snowfall_vr
{

class HmdDriver final : public vr::ITrackedDeviceServerDriver, public vr::IVRDisplayComponent,
                        public vr::IVRDriverDirectModeComponent
{
public:
    HmdDriver( const DriverSettings &settings, ControlChannel &channel );
    ~HmdDriver() = default;

    // ITrackedDeviceServerDriver
    vr::EVRInitError Activate( uint32_t objectId ) override;
    void Deactivate() override;
    void EnterStandby() override;
    void *GetComponent( const char *componentNameAndVersion ) override;
    void DebugRequest( const char *request, char *responseBuffer, uint32_t responseBufferSize ) override;
    vr::DriverPose_t GetPose() override;

    // IVRDisplayComponent
    void GetWindowBounds( int32_t *x, int32_t *y, uint32_t *width, uint32_t *height ) override;
    bool IsDisplayOnDesktop() override;
    bool IsDisplayRealDisplay() override;
    void GetRecommendedRenderTargetSize( uint32_t *width, uint32_t *height ) override;
    void GetEyeOutputViewport( vr::EVREye eye, uint32_t *x, uint32_t *y, uint32_t *width, uint32_t *height ) override;
    void GetProjectionRaw( vr::EVREye eye, float *left, float *right, float *top, float *bottom ) override;
    vr::DistortionCoordinates_t ComputeDistortion( vr::EVREye eye, float u, float v ) override;
    bool ComputeInverseDistortion( vr::HmdVector2_t *result, vr::EVREye eye, uint32_t channel, float u, float v ) override;

    // IVRDriverDirectModeComponent (SF-051): the driver is the
    // display; submitted eye frames arrive through the frame tap.
    void CreateSwapTextureSet( uint32_t unPid, const SwapTextureSetDesc_t *desc, SwapTextureSet_t *out ) override
    { m_tap.CreateSwapTextureSet( unPid, desc, out ); }
    void DestroySwapTextureSet( vr::SharedTextureHandle_t handle ) override { m_tap.DestroySwapTextureSet( handle ); }
    void DestroyAllSwapTextureSets( uint32_t unPid ) override { m_tap.DestroyAllSwapTextureSets( unPid ); }
    void GetNextSwapTextureSetIndex( vr::SharedTextureHandle_t handles[ 2 ], uint32_t ( *indices )[ 2 ] ) override
    { m_tap.GetNextSwapTextureSetIndex( handles, indices ); }
    void SubmitLayer( const SubmitLayerPerEye_t ( &perEye )[ 2 ] ) override { m_tap.SubmitLayer( perEye ); }
    void Present( vr::SharedTextureHandle_t syncTexture ) override { m_tap.Present( syncTexture ); }
    void PostPresent( const Throttling_t * ) override { m_tap.PostPresent(); }

    uint32_t ObjectId() const { return m_objectId; }
    const std::string &Serial() const { return m_settings.serialNumber; }

private:
    DriverSettings m_settings;
    ControlChannel &m_channel;
    FrameTap m_tap;
    uint32_t m_objectId = vr::k_unTrackedDeviceIndexInvalid;
};

} // namespace snowfall_vr
