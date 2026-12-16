// SnowFall VR driver settings loading (SF-050). See driver_settings.h.
#include "driver_settings.h"

#include "openvr_driver.h"

#include <cstring>

namespace snowfall_vr
{
namespace
{
const char *kSection = "driver_snowfall_vr";

std::string ReadString( const char *key, const std::string &fallback )
{
    char buffer[ 512 ];
    buffer[ 0 ] = '\0';
    vr::EVRSettingsError error = vr::VRSettingsError_None;
    vr::VRSettings()->GetString( kSection, key, buffer, sizeof( buffer ), &error );
    if ( error != vr::VRSettingsError_None || buffer[ 0 ] == '\0' ) return fallback;
    return std::string( buffer );
}

int32_t ReadInt( const char *key, int32_t fallback )
{
    vr::EVRSettingsError error = vr::VRSettingsError_None;
    int32_t value = vr::VRSettings()->GetInt32( kSection, key, &error );
    return error == vr::VRSettingsError_None ? value : fallback;
}

float ReadFloat( const char *key, float fallback )
{
    vr::EVRSettingsError error = vr::VRSettingsError_None;
    float value = vr::VRSettings()->GetFloat( kSection, key, &error );
    return error == vr::VRSettingsError_None ? value : fallback;
}
} // namespace

DriverSettings DriverSettings::Load()
{
    DriverSettings s;
    s.profileName = ReadString( "profileName", s.profileName );
    s.modelNumber = ReadString( "modelNumber", s.modelNumber );
    s.manufacturerName = ReadString( "manufacturerName", s.manufacturerName );
    s.serialNumber = ReadString( "serialNumber", s.serialNumber );
    s.trackingSystemName = ReadString( "trackingSystemName", s.trackingSystemName );
    s.renderWidth = ReadInt( "renderWidth", s.renderWidth );
    s.renderHeight = ReadInt( "renderHeight", s.renderHeight );
    s.displayFrequency = ReadFloat( "displayFrequency", s.displayFrequency );
    s.fovHorizontalDeg = ReadFloat( "fovHorizontalDeg", s.fovHorizontalDeg );
    s.fovVerticalDeg = ReadFloat( "fovVerticalDeg", s.fovVerticalDeg );
    s.controllerType = ReadString( "controllerType", s.controllerType );
    s.inputProfilePath = ReadString( "inputProfilePath", s.inputProfilePath );
    s.controlSocket = ReadString( "controlSocket", s.controlSocket );
    s.frameSocket = ReadString( "frameSocket", s.frameSocket );
    s.frameMaxEdge = ReadInt( "frameMaxEdge", s.frameMaxEdge );
    s.frameRateHz = ReadFloat( "frameRateHz", s.frameRateHz );
    if ( s.frameMaxEdge < 0 ) s.frameMaxEdge = 0;
    if ( s.frameRateHz < 0.0f ) s.frameRateHz = 0.0f;
    if ( s.renderWidth <= 0 ) s.renderWidth = 2064;
    if ( s.renderHeight <= 0 ) s.renderHeight = 2208;
    if ( s.displayFrequency <= 0.0f ) s.displayFrequency = 90.0f;
    return s;
}

} // namespace snowfall_vr
