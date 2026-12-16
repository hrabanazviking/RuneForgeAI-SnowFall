// SnowFall virtual controller device driver implementation (SF-050).
#include "controller_driver.h"

#include <cstring>

namespace snowfall_vr
{
namespace
{
// The input sources this driver creates components for. The input
// profile the pack generates declares exactly these paths.
const char *kBooleanSources[] = {
    "/input/system/click",
    "/input/trigger/click",
    "/input/grip/click",
    "/input/thumbstick/click",
    "/input/a/click",
    "/input/b/click",
};
} // namespace

ControllerDriver::ControllerDriver( const DriverSettings &settings, ControlChannel &channel, bool leftHand )
    : m_settings( settings ), m_channel( channel ), m_leftHand( leftHand )
{
    m_serial = settings.serialNumber + ( leftHand ? "-L" : "-R" );
}

vr::EVRInitError ControllerDriver::Activate( uint32_t objectId )
{
    m_objectId = objectId;
    vr::PropertyContainerHandle_t container =
        vr::VRProperties()->TrackedDeviceToPropertyContainer( m_objectId );
    vr::VRProperties()->SetStringProperty( container, vr::Prop_ModelNumber_String, m_settings.modelNumber.c_str() );
    vr::VRProperties()->SetStringProperty( container, vr::Prop_ManufacturerName_String, m_settings.manufacturerName.c_str() );
    vr::VRProperties()->SetStringProperty( container, vr::Prop_SerialNumber_String, m_serial.c_str() );
    vr::VRProperties()->SetStringProperty( container, vr::Prop_RenderModelName_String,
                                           ( m_settings.controllerType + ( m_leftHand ? "_left" : "_right" ) ).c_str() );
    vr::VRProperties()->SetStringProperty( container, vr::Prop_TrackingSystemName_String, m_settings.trackingSystemName.c_str() );
    vr::VRProperties()->SetStringProperty( container, vr::Prop_ControllerType_String, m_settings.controllerType.c_str() );
    vr::VRProperties()->SetStringProperty( container, vr::Prop_InputProfilePath_String, m_settings.inputProfilePath.c_str() );
    vr::VRProperties()->SetInt32Property( container, vr::Prop_ControllerRoleHint_Int32,
                                          m_leftHand ? vr::TrackedControllerRole_LeftHand : vr::TrackedControllerRole_RightHand );
    vr::VRProperties()->SetStringProperty( container, vr::Prop_RegisteredDeviceType_String,
                                           ( m_settings.trackingSystemName + "/" + m_settings.controllerType ).c_str() );

    for ( const char *path : kBooleanSources )
    {
        vr::VRInputComponentHandle_t handle = vr::k_ulInvalidInputComponentHandle;
        if ( vr::VRDriverInput()->CreateBooleanComponent( container, path, &handle ) == vr::VRInputError_None )
            { m_components.push_back( handle ); m_boolComponents[ path ] = handle; }
    }
    vr::VRInputComponentHandle_t trigger = vr::k_ulInvalidInputComponentHandle;
    if ( vr::VRDriverInput()->CreateScalarComponent( container, "/input/trigger/value", &trigger,
                                                      vr::VRScalarType_Absolute, vr::VRScalarUnits_NormalizedOneSided ) == vr::VRInputError_None )
        { m_components.push_back( trigger ); m_scalarComponents[ "/input/trigger/value" ] = trigger; }
    for ( const char *axis : { "/input/thumbstick/x", "/input/thumbstick/y" } )
    {
        vr::VRInputComponentHandle_t stick = vr::k_ulInvalidInputComponentHandle;
        if ( vr::VRDriverInput()->CreateScalarComponent( container, axis, &stick,
                                                          vr::VRScalarType_Absolute, vr::VRScalarUnits_NormalizedTwoSided ) == vr::VRInputError_None )
            { m_components.push_back( stick ); m_scalarComponents[ axis ] = stick; }
    }
    vr::VRInputComponentHandle_t haptic = vr::k_ulInvalidInputComponentHandle;
    if ( vr::VRDriverInput()->CreateHapticComponent( container, "/output/haptic", &haptic ) == vr::VRInputError_None )
        m_components.push_back( haptic );
    return vr::VRInitError_None;
}

void ControllerDriver::Deactivate()
{
    m_objectId = vr::k_unTrackedDeviceIndexInvalid;
    m_components.clear(); m_boolComponents.clear(); m_scalarComponents.clear();
    m_lastBools.clear(); m_lastScalars.clear();
}

void ControllerDriver::PushInputs()
{
    if ( m_objectId == vr::k_unTrackedDeviceIndexInvalid ) return;
    InputState state = m_channel.GetInput( ChannelName() );
    for ( auto &kv : state.bools )
    {
        auto it = m_boolComponents.find( kv.first ); if ( it == m_boolComponents.end() ) continue;
        auto last = m_lastBools.find( kv.first );
        if ( last != m_lastBools.end() && last->second == kv.second ) continue;
        vr::VRDriverInput()->UpdateBooleanComponent( it->second, kv.second, 0.0 );
        m_lastBools[ kv.first ] = kv.second;
    }
    for ( auto &kv : state.scalars )
    {
        auto it = m_scalarComponents.find( kv.first ); if ( it == m_scalarComponents.end() ) continue;
        auto last = m_lastScalars.find( kv.first );
        if ( last != m_lastScalars.end() && last->second == kv.second ) continue;
        vr::VRDriverInput()->UpdateScalarComponent( it->second, static_cast<float>( kv.second ), 0.0 );
        m_lastScalars[ kv.first ] = kv.second;
    }
}

void ControllerDriver::EnterStandby() {}
void *ControllerDriver::GetComponent( const char * ) { return nullptr; }

void ControllerDriver::DebugRequest( const char *, char *responseBuffer, uint32_t responseBufferSize )
{
    if ( responseBufferSize == 0 ) return;
    std::strncpy( responseBuffer, "{}", responseBufferSize - 1 );
    responseBuffer[ responseBufferSize - 1 ] = '\0';
}

vr::DriverPose_t ControllerDriver::GetPose()
{
    m_channel.NotePoseServe(); // SF-051: controllers share the channel counter
    vr::DriverPose_t pose {};
    pose.poseTimeOffset = 0.0;
    pose.qWorldFromDriverRotation = { 1.0, 0.0, 0.0, 0.0 };
    pose.qDriverFromHeadRotation = { 1.0, 0.0, 0.0, 0.0 };
    PoseState state = m_channel.GetPose( ChannelName() );
    if ( state.valid )
    {
        pose.vecPosition[ 0 ] = state.position[ 0 ];
        pose.vecPosition[ 1 ] = state.position[ 1 ];
        pose.vecPosition[ 2 ] = state.position[ 2 ];
        pose.qRotation = { state.rotation[ 0 ], state.rotation[ 1 ], state.rotation[ 2 ], state.rotation[ 3 ] };
    }
    else
    {
        // Built-in hand pose: down at waist height, half a metre
        // forward, offset to the hand's side.
        pose.vecPosition[ 0 ] = m_leftHand ? -0.22 : 0.22;
        pose.vecPosition[ 1 ] = 1.25;
        pose.vecPosition[ 2 ] = -0.45;
        pose.qRotation = { 1.0, 0.0, 0.0, 0.0 };
    }
    pose.result = vr::TrackingResult_Running_OK;
    pose.poseIsValid = true;
    pose.deviceIsConnected = true;
    return pose;
}

} // namespace snowfall_vr
