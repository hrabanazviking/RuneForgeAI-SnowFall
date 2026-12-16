// SnowFall VR driver entry point (SF-050).
//
// vrserver loads this shared library and calls HmdDriverFactory for
// the server tracked-device provider. Original code written against
// the published OpenVR driver API (headers vendored, with Valve's
// BSD licence, under ../third_party/openvr).
#include "openvr_driver.h"

#include "provider.h"

#include <cstring>

#if defined( __GNUC__ )
#define SNOWFALL_DLL_EXPORT extern "C" __attribute__( ( visibility( "default" ) ) )
#else
#define SNOWFALL_DLL_EXPORT extern "C"
#endif

namespace
{
snowfall_vr::Provider g_provider;
}

SNOWFALL_DLL_EXPORT void *HmdDriverFactory( const char *interfaceName, int *returnCode )
{
    if ( std::strcmp( interfaceName, vr::IServerTrackedDeviceProvider_Version ) == 0 )
        return &g_provider;
    if ( returnCode ) *returnCode = vr::VRInitError_Init_InterfaceNotFound;
    return nullptr;
}
