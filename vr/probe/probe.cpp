// SnowFall VR probe (SF-050).
//
// A small OpenVR client used by the SF-050 battery: connects to the
// running vrserver, waits for an HMD, and prints one JSON object with
// the HMD's identity properties, recommended render target size,
// display frequency, current tracked pose, and every controller's
// identity. Exit codes: 0 = HMD found and reported, 2 = no HMD within
// the timeout, 1 = VR_Init failed. Original code against the
// published OpenVR API (headers vendored with the driver).
#include "openvr.h"

#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <string>
#include <thread>

namespace
{

std::string JsonEscape( const std::string &value )
{
    std::string out;
    for ( char c : value )
    {
        if ( c == '"' ) out += "\\\"";
        else if ( c == '\\' ) out += "\\\\";
        else if ( static_cast<unsigned char>( c ) < 0x20 ) out += ' ';
        else out += c;
    }
    return out;
}

std::string StringProp( vr::IVRSystem *system, vr::TrackedDeviceIndex_t index, vr::ETrackedDeviceProperty prop )
{
    char buffer[ 512 ];
    buffer[ 0 ] = '\0';
    vr::ETrackedPropertyError error = vr::TrackedProp_Success;
    system->GetStringTrackedDeviceProperty( index, prop, buffer, sizeof( buffer ), &error );
    if ( error != vr::TrackedProp_Success ) return std::string();
    return std::string( buffer );
}

float FloatProp( vr::IVRSystem *system, vr::TrackedDeviceIndex_t index, vr::ETrackedDeviceProperty prop )
{
    vr::ETrackedPropertyError error = vr::TrackedProp_Success;
    float value = system->GetFloatTrackedDeviceProperty( index, prop, &error );
    return error == vr::TrackedProp_Success ? value : 0.0f;
}

void MatrixToPose( const vr::HmdMatrix34_t &m, double position[ 3 ], double rotation[ 4 ] )
{
    position[ 0 ] = m.m[ 0 ][ 3 ];
    position[ 1 ] = m.m[ 1 ][ 3 ];
    position[ 2 ] = m.m[ 2 ][ 3 ];
    const double trace = m.m[ 0 ][ 0 ] + m.m[ 1 ][ 1 ] + m.m[ 2 ][ 2 ];
    if ( trace > 0.0 )
    {
        double s = std::sqrt( trace + 1.0 ) * 2.0;
        rotation[ 0 ] = 0.25 * s;
        rotation[ 1 ] = ( m.m[ 2 ][ 1 ] - m.m[ 1 ][ 2 ] ) / s;
        rotation[ 2 ] = ( m.m[ 0 ][ 2 ] - m.m[ 2 ][ 0 ] ) / s;
        rotation[ 3 ] = ( m.m[ 1 ][ 0 ] - m.m[ 0 ][ 1 ] ) / s;
    }
    else if ( m.m[ 0 ][ 0 ] > m.m[ 1 ][ 1 ] && m.m[ 0 ][ 0 ] > m.m[ 2 ][ 2 ] )
    {
        double s = std::sqrt( 1.0 + m.m[ 0 ][ 0 ] - m.m[ 1 ][ 1 ] - m.m[ 2 ][ 2 ] ) * 2.0;
        rotation[ 0 ] = ( m.m[ 2 ][ 1 ] - m.m[ 1 ][ 2 ] ) / s;
        rotation[ 1 ] = 0.25 * s;
        rotation[ 2 ] = ( m.m[ 0 ][ 1 ] + m.m[ 1 ][ 0 ] ) / s;
        rotation[ 3 ] = ( m.m[ 0 ][ 2 ] + m.m[ 2 ][ 0 ] ) / s;
    }
    else if ( m.m[ 1 ][ 1 ] > m.m[ 2 ][ 2 ] )
    {
        double s = std::sqrt( 1.0 + m.m[ 1 ][ 1 ] - m.m[ 0 ][ 0 ] - m.m[ 2 ][ 2 ] ) * 2.0;
        rotation[ 0 ] = ( m.m[ 0 ][ 2 ] - m.m[ 2 ][ 0 ] ) / s;
        rotation[ 1 ] = ( m.m[ 0 ][ 1 ] + m.m[ 1 ][ 0 ] ) / s;
        rotation[ 2 ] = 0.25 * s;
        rotation[ 3 ] = ( m.m[ 1 ][ 2 ] + m.m[ 2 ][ 1 ] ) / s;
    }
    else
    {
        double s = std::sqrt( 1.0 + m.m[ 2 ][ 2 ] - m.m[ 0 ][ 0 ] - m.m[ 1 ][ 1 ] ) * 2.0;
        rotation[ 0 ] = ( m.m[ 1 ][ 0 ] - m.m[ 0 ][ 1 ] ) / s;
        rotation[ 1 ] = ( m.m[ 0 ][ 2 ] + m.m[ 2 ][ 0 ] ) / s;
        rotation[ 2 ] = ( m.m[ 1 ][ 2 ] + m.m[ 2 ][ 1 ] ) / s;
        rotation[ 3 ] = 0.25 * s;
    }
}

} // namespace

int main( int argc, char **argv )
{
    double timeoutS = 20.0;
    double settleS = 0.6;
    for ( int i = 1; i + 1 < argc; ++i )
    {
        if ( std::strcmp( argv[ i ], "--timeout" ) == 0 ) timeoutS = std::atof( argv[ i + 1 ] );
        if ( std::strcmp( argv[ i ], "--settle" ) == 0 ) settleS = std::atof( argv[ i + 1 ] );
    }

    // The session owns vrserver; a Background client must not spawn a
    // competing server (a Scene init does exactly that when the pipe
    // is not up yet). Retry the Background init until the deadline:
    // vrserver needs a moment to create its IPC namespace after spawn.
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::duration<double>( timeoutS );
    vr::EVRInitError error = vr::VRInitError_None;
    vr::IVRSystem *system = nullptr;
    while ( std::chrono::steady_clock::now() < deadline )
    {
        system = vr::VR_Init( &error, vr::VRApplication_Background );
        if ( system ) break;
        std::this_thread::sleep_for( std::chrono::milliseconds( 250 ) );
    }
    if ( !system )
    {
        std::printf( "{\"hmd_found\":false,\"error\":\"vr_init_failed\",\"code\":%d}\n", static_cast<int>( error ) );
        return 1;
    }

    bool found = false;
    while ( std::chrono::steady_clock::now() < deadline )
    {
        if ( system->GetTrackedDeviceClass( vr::k_unTrackedDeviceIndex_Hmd ) == vr::TrackedDeviceClass_HMD &&
             system->IsTrackedDeviceConnected( vr::k_unTrackedDeviceIndex_Hmd ) )
        {
            found = true;
            break;
        }
        std::this_thread::sleep_for( std::chrono::milliseconds( 200 ) );
    }
    if ( !found )
    {
        std::printf( "{\"hmd_found\":false,\"error\":\"no_hmd_within_timeout\"}\n" );
        vr::VR_Shutdown();
        return 2;
    }
    if ( settleS > 0.0 )
        std::this_thread::sleep_for( std::chrono::duration<double>( settleS ) );

    const vr::TrackedDeviceIndex_t hmd = vr::k_unTrackedDeviceIndex_Hmd;
    uint32_t renderW = 0, renderH = 0;
    system->GetRecommendedRenderTargetSize( &renderW, &renderH );

    vr::TrackedDevicePose_t poses[ vr::k_unMaxTrackedDeviceCount ];
    system->GetDeviceToAbsoluteTrackingPose( vr::TrackingUniverseStanding, 0.0f, poses, vr::k_unMaxTrackedDeviceCount );
    double position[ 3 ] = { 0.0, 0.0, 0.0 };
    double rotation[ 4 ] = { 1.0, 0.0, 0.0, 0.0 };
    bool poseValid = poses[ hmd ].bPoseIsValid;
    if ( poseValid ) MatrixToPose( poses[ hmd ].mDeviceToAbsoluteTracking, position, rotation );

    std::string out = "{\"hmd_found\":true";
    out += ",\"model\":\"" + JsonEscape( StringProp( system, hmd, vr::Prop_ModelNumber_String ) ) + "\"";
    out += ",\"manufacturer\":\"" + JsonEscape( StringProp( system, hmd, vr::Prop_ManufacturerName_String ) ) + "\"";
    out += ",\"serial\":\"" + JsonEscape( StringProp( system, hmd, vr::Prop_SerialNumber_String ) ) + "\"";
    out += ",\"tracking_system\":\"" + JsonEscape( StringProp( system, hmd, vr::Prop_TrackingSystemName_String ) ) + "\"";
    char numbers[ 256 ];
    std::snprintf( numbers, sizeof( numbers ), ",\"render_target\":[%u,%u],\"display_frequency\":%.3f",
                   renderW, renderH, FloatProp( system, hmd, vr::Prop_DisplayFrequency_Float ) );
    out += numbers;
    std::snprintf( numbers, sizeof( numbers ),
                   ",\"pose\":{\"valid\":%s,\"position\":[%.5f,%.5f,%.5f],\"rotation\":[%.5f,%.5f,%.5f,%.5f]}",
                   poseValid ? "true" : "false", position[ 0 ], position[ 1 ], position[ 2 ],
                   rotation[ 0 ], rotation[ 1 ], rotation[ 2 ], rotation[ 3 ] );
    out += numbers;
    out += ",\"controllers\":[";
    bool first = true;
    for ( vr::TrackedDeviceIndex_t i = 0; i < vr::k_unMaxTrackedDeviceCount; ++i )
    {
        if ( system->GetTrackedDeviceClass( i ) != vr::TrackedDeviceClass_Controller ) continue;
        if ( !first ) out += ",";
        first = false;
        vr::ETrackedPropertyError roleError = vr::TrackedProp_Success;
        int32_t role = system->GetInt32TrackedDeviceProperty( i, vr::Prop_ControllerRoleHint_Int32, &roleError );
        out += "{\"index\":" + std::to_string( i );
        out += ",\"role\":" + std::to_string( role );
        out += ",\"controller_type\":\"" + JsonEscape( StringProp( system, i, vr::Prop_ControllerType_String ) ) + "\"";
        out += ",\"model\":\"" + JsonEscape( StringProp( system, i, vr::Prop_ModelNumber_String ) ) + "\"";
        out += ",\"serial\":\"" + JsonEscape( StringProp( system, i, vr::Prop_SerialNumber_String ) ) + "\"";
        out += ",\"input_profile\":\"" + JsonEscape( StringProp( system, i, vr::Prop_InputProfilePath_String ) ) + "\"}";
    }
    out += "]}";
    std::printf( "%s\n", out.c_str() );
    vr::VR_Shutdown();
    return 0;
}
