// SnowFall SF-051 test application (Vulkan path).
//
// A minimal OpenVR scene application that submits KNOWN frames
// through the standard Vulkan texture path: each eye image is a
// flat grey field carrying a SPATIAL encoding - the frame
// counter as white blocks (bits in the top quarter, complement
// in the second), the eye as a white bottom half (left half =
// left eye, right half = right eye). Spatial, not colour: the
// compositor's colour processing cannot corrupt it, and the
// bit/complement agreement is the decode's self-check. (An
// earlier colour encoding decoded unreliably through the
// compositor's colour processing; the record is in SF-051's
// PROJECT_MEMORY_MAP entry.)
// is copied in at the column the counter selects. The perception
// battery decodes the counter, the eye and the marker position
// back out of the captured pixels -- the application never reports
// content out of band (its stdout carries liveness only).
//
// Modes: default submits --frames N incrementing frames;
// --hold N submits frame 0 unchanged N times (for the
// changed-frame silence check).
// Original code against the published OpenVR and Vulkan APIs.
#include "openvr.h"

#include <vulkan/vulkan.h>

#include <cstdint>
#include <cstdio>
#include <cstring>
#include <functional>
#include <string>
#include <vector>

namespace
{

std::vector<std::string> SplitExtensions( const char *text )
{
    std::vector<std::string> out;
    std::string current;
    for ( const char *p = text; ; ++p )
    {
        if ( *p == ' ' || *p == '\0' )
        {
            if ( !current.empty() ) { out.push_back( current ); current.clear(); }
            if ( *p == '\0' ) break;
        }
        else current.push_back( *p );
    }
    return out;
}

struct EyeImage
{
    VkImage image = VK_NULL_HANDLE;
    VkDeviceMemory memory = VK_NULL_HANDLE;
};

uint32_t FindType( VkPhysicalDevice physical, uint32_t bits, VkMemoryPropertyFlags wanted )
{
    VkPhysicalDeviceMemoryProperties props {};
    vkGetPhysicalDeviceMemoryProperties( physical, &props );
    for ( uint32_t i = 0; i < props.memoryTypeCount; ++i )
        if ( ( bits & ( 1u << i ) ) && ( props.memoryTypes[ i ].propertyFlags & wanted ) == wanted )
            return i;
    return UINT32_MAX;
}

bool CreateImage( VkDevice device, VkPhysicalDevice physical, uint32_t w, uint32_t h,
                  VkFormat format, EyeImage &out )
{
    VkImageCreateInfo info {};
    info.sType = VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO;
    info.imageType = VK_IMAGE_TYPE_2D;
    info.format = format;
    info.extent = { w, h, 1 };
    info.mipLevels = 1;
    info.arrayLayers = 1;
    info.samples = VK_SAMPLE_COUNT_1_BIT;
    info.tiling = VK_IMAGE_TILING_OPTIMAL;
    info.usage = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | VK_IMAGE_USAGE_TRANSFER_DST_BIT |
                 VK_IMAGE_USAGE_TRANSFER_SRC_BIT | VK_IMAGE_USAGE_SAMPLED_BIT;
    info.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
    info.initialLayout = VK_IMAGE_LAYOUT_UNDEFINED;
    if ( vkCreateImage( device, &info, nullptr, &out.image ) != VK_SUCCESS ) return false;
    VkMemoryRequirements req {};
    vkGetImageMemoryRequirements( device, out.image, &req );
    uint32_t type = FindType( physical, req.memoryTypeBits, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT );
    if ( type == UINT32_MAX ) return false;
    VkMemoryAllocateInfo alloc {};
    alloc.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO;
    alloc.allocationSize = req.size;
    alloc.memoryTypeIndex = type;
    if ( vkAllocateMemory( device, &alloc, nullptr, &out.memory ) != VK_SUCCESS ) return false;
    return vkBindImageMemory( device, out.image, out.memory, 0 ) == VK_SUCCESS;
}

int Fail( const std::string &what, long code )
{
    std::printf( "{\"ok\":false,\"error\":\"%s: %ld\"}\n", what.c_str(), code );
    std::fflush( stdout );
    return 1;
}

} // namespace

int main( int argc, char **argv )
{
    long frames = 240;
    bool hold = false;
    for ( int i = 1; i < argc; ++i )
    {
        if ( std::strcmp( argv[ i ], "--frames" ) == 0 && i + 1 < argc ) frames = std::atol( argv[ ++i ] );
        else if ( std::strcmp( argv[ i ], "--hold" ) == 0 && i + 1 < argc ) { hold = true; frames = std::atol( argv[ ++i ] ); }
    }

    vr::EVRInitError initError = vr::VRInitError_None;
    vr::IVRSystem *system = vr::VR_Init( &initError, vr::VRApplication_Scene );
    if ( !system ) return Fail( "VR_Init", (long)initError );
    vr::IVRCompositor *compositor = vr::VRCompositor();
    if ( !compositor ) return Fail( "VRCompositor", -1 );

    uint32_t targetW = 0, targetH = 0;
    system->GetRecommendedRenderTargetSize( &targetW, &targetH );
    if ( targetW == 0 || targetH == 0 ) return Fail( "render target size", -1 );

    // Instance with the compositor's required extensions.
    char extBuffer[ 4096 ];
    vr::VRCompositor()->GetVulkanInstanceExtensionsRequired( extBuffer, sizeof( extBuffer ) );
    std::vector<std::string> instanceExtNames = SplitExtensions( extBuffer );
    std::vector<const char *> instanceExts;
    for ( auto &name : instanceExtNames ) instanceExts.push_back( name.c_str() );
    VkApplicationInfo appInfo {};
    appInfo.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO;
    appInfo.apiVersion = VK_API_VERSION_1_1;
    appInfo.pApplicationName = "snowfall_vr_testapp";
    VkInstanceCreateInfo instanceInfo {};
    instanceInfo.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO;
    instanceInfo.pApplicationInfo = &appInfo;
    instanceInfo.enabledExtensionCount = (uint32_t)instanceExts.size();
    instanceInfo.ppEnabledExtensionNames = instanceExts.data();
    VkInstance instance = VK_NULL_HANDLE;
    if ( vkCreateInstance( &instanceInfo, nullptr, &instance ) != VK_SUCCESS )
        return Fail( "vkCreateInstance", -1 );

    uint32_t deviceCount = 0;
    vkEnumeratePhysicalDevices( instance, &deviceCount, nullptr );
    if ( deviceCount == 0 ) return Fail( "no physical devices", -1 );
    std::vector<VkPhysicalDevice> physicals( deviceCount );
    vkEnumeratePhysicalDevices( instance, &deviceCount, physicals.data() );
    VkPhysicalDevice physical = physicals[ 0 ];
    uint32_t familyCount = 0;
    vkGetPhysicalDeviceQueueFamilyProperties( physical, &familyCount, nullptr );
    std::vector<VkQueueFamilyProperties> families( familyCount );
    vkGetPhysicalDeviceQueueFamilyProperties( physical, &familyCount, families.data() );
    uint32_t queueFamily = UINT32_MAX;
    for ( uint32_t i = 0; i < familyCount; ++i )
        if ( families[ i ].queueFlags & VK_QUEUE_GRAPHICS_BIT ) { queueFamily = i; break; }
    if ( queueFamily == UINT32_MAX ) return Fail( "no graphics queue", -1 );

    vr::VRCompositor()->GetVulkanDeviceExtensionsRequired( (VkPhysicalDevice_T *)physical, extBuffer, sizeof( extBuffer ) );
    std::vector<std::string> deviceExtNames = SplitExtensions( extBuffer );
    std::vector<const char *> deviceExts;
    for ( auto &name : deviceExtNames ) deviceExts.push_back( name.c_str() );
    float priority = 1.0f;
    VkDeviceQueueCreateInfo queueInfo {};
    queueInfo.sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO;
    queueInfo.queueFamilyIndex = queueFamily;
    queueInfo.queueCount = 1;
    queueInfo.pQueuePriorities = &priority;
    VkDeviceCreateInfo deviceInfo {};
    deviceInfo.sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO;
    deviceInfo.queueCreateInfoCount = 1;
    deviceInfo.pQueueCreateInfos = &queueInfo;
    deviceInfo.enabledExtensionCount = (uint32_t)deviceExts.size();
    deviceInfo.ppEnabledExtensionNames = deviceExts.data();
    VkDevice device = VK_NULL_HANDLE;
    if ( vkCreateDevice( physical, &deviceInfo, nullptr, &device ) != VK_SUCCESS )
        return Fail( "vkCreateDevice", -1 );
    VkQueue queue = VK_NULL_HANDLE;
    vkGetDeviceQueue( device, queueFamily, 0, &queue );

    const VkFormat kFormat = VK_FORMAT_R8G8B8A8_SRGB;
    EyeImage eyes[ 2 ];
    for ( int eye = 0; eye < 2; ++eye )
        if ( !CreateImage( device, physical, targetW, targetH, kFormat, eyes[ eye ] ) )
            return Fail( "CreateImage(eye)", -1 );
    EyeImage stripe;
    const uint32_t stripeW = targetW / 8;
    if ( !CreateImage( device, physical, stripeW, targetH, kFormat, stripe ) )
        return Fail( "CreateImage(stripe)", -1 );

    VkCommandPoolCreateInfo poolInfo {};
    poolInfo.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO;
    poolInfo.queueFamilyIndex = queueFamily;
    poolInfo.flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT;
    VkCommandPool pool = VK_NULL_HANDLE;
    if ( vkCreateCommandPool( device, &poolInfo, nullptr, &pool ) != VK_SUCCESS )
        return Fail( "vkCreateCommandPool", -1 );
    VkCommandBufferAllocateInfo cmdAlloc {};
    cmdAlloc.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO;
    cmdAlloc.commandPool = pool;
    cmdAlloc.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
    cmdAlloc.commandBufferCount = 1;
    VkCommandBuffer cmd = VK_NULL_HANDLE;
    if ( vkAllocateCommandBuffers( device, &cmdAlloc, &cmd ) != VK_SUCCESS )
        return Fail( "vkAllocateCommandBuffers", -1 );

    // The stripe source is solid white, cleared once.
    auto recordAndSubmit = [ & ]( const std::function<void( VkCommandBuffer )> &record ) {
        vkResetCommandBuffer( cmd, 0 );
        VkCommandBufferBeginInfo begin {};
        begin.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO;
        begin.flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
        vkBeginCommandBuffer( cmd, &begin );
        record( cmd );
        vkEndCommandBuffer( cmd );
        VkSubmitInfo submit {};
        submit.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO;
        submit.commandBufferCount = 1;
        submit.pCommandBuffers = &cmd;
        vkQueueSubmit( queue, 1, &submit, VK_NULL_HANDLE );
        vkQueueWaitIdle( queue );
    };
    auto barrier = [ & ]( VkCommandBuffer c, VkImage image, VkImageLayout from, VkImageLayout to,
                          VkAccessFlags src, VkAccessFlags dst ) {
        VkImageMemoryBarrier b {};
        b.sType = VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER;
        b.oldLayout = from;
        b.newLayout = to;
        b.srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED;
        b.dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED;
        b.image = image;
        b.subresourceRange = { VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1 };
        b.srcAccessMask = src;
        b.dstAccessMask = dst;
        vkCmdPipelineBarrier( c, VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, VK_PIPELINE_STAGE_ALL_COMMANDS_BIT,
                              0, 0, nullptr, 0, nullptr, 1, &b );
    };
    recordAndSubmit( [ & ]( VkCommandBuffer c ) {
        barrier( c, stripe.image, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 0, VK_ACCESS_TRANSFER_WRITE_BIT );
        VkClearColorValue white {};
        white.float32[ 0 ] = 1.0f; white.float32[ 1 ] = 1.0f; white.float32[ 2 ] = 1.0f; white.float32[ 3 ] = 1.0f;
        VkImageSubresourceRange range { VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1 };
        vkCmdClearColorImage( c, stripe.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, &white, 1, &range );
        barrier( c, stripe.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, VK_ACCESS_TRANSFER_WRITE_BIT, VK_ACCESS_TRANSFER_READ_BIT );
    } );

    vr::TrackedDevicePose_t poses[ vr::k_unMaxTrackedDeviceCount ];
    long submitted = 0;
    for ( long frame = 0; frame < frames; ++frame )
    {
        vr::EVRCompositorError waitError = compositor->WaitGetPoses( poses, vr::k_unMaxTrackedDeviceCount, nullptr, 0 );
        if ( waitError != vr::VRCompositorError_None && waitError != vr::VRCompositorError_DoNotHaveFocus )
            return Fail( "WaitGetPoses", (long)waitError );
        const long counter = hold ? 0 : frame;
        for ( int eye = 0; eye < 2; ++eye )
        {
            // Spatial encoding (see the file header): the field is
            // flat grey; white blocks carry the counter bits in
            // the top quarter, their complement in the second
            // quarter, and the eye as a white half in the bottom
            // half. Colour is not used: the compositor's colour
            // processing is free to do what it likes.
            recordAndSubmit( [ & ]( VkCommandBuffer c ) {
                barrier( c, eyes[ eye ].image, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 0, VK_ACCESS_TRANSFER_WRITE_BIT );
                VkClearColorValue color {};
                color.float32[ 0 ] = 0.25f; color.float32[ 1 ] = 0.25f; color.float32[ 2 ] = 0.25f; color.float32[ 3 ] = 1.0f;
                VkImageSubresourceRange range { VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1 };
                vkCmdClearColorImage( c, eyes[ eye ].image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, &color, 1, &range );
                const uint32_t quarterH = targetH / 4;
                VkImageCopy regions[ 20 ];
                uint32_t regionCount = 0;
                auto addCopy = [ & ]( uint32_t dstX, uint32_t dstY, uint32_t copyH ) {
                    VkImageCopy &r = regions[ regionCount++ ];
                    r.srcSubresource = { VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1 };
                    r.srcOffset = { 0, 0, 0 };
                    r.dstSubresource = { VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1 };
                    r.dstOffset = { (int32_t)dstX, (int32_t)dstY, 0 };
                    r.extent = { stripeW, copyH, 1 };
                };
                for ( uint32_t k = 0; k < 8; ++k )
                {
                    if ( ( counter >> k ) & 1 ) addCopy( k * stripeW, 0, quarterH );
                    else addCopy( k * stripeW, quarterH, quarterH );
                }
                const uint32_t eyeStart = ( eye == 0 ) ? 0 : 4 * stripeW;
                for ( uint32_t i = 0; i < 4; ++i ) addCopy( eyeStart + i * stripeW, targetH / 2, targetH - targetH / 2 );
                vkCmdCopyImage( c, stripe.image, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,
                                eyes[ eye ].image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, regionCount, regions );
                barrier( c, eyes[ eye ].image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_IMAGE_LAYOUT_GENERAL, VK_ACCESS_TRANSFER_WRITE_BIT, VK_ACCESS_MEMORY_READ_BIT );
            } );
            vr::VRVulkanTextureData_t data {};
            data.m_nImage = (uint64_t)eyes[ eye ].image;
            data.m_pDevice = (VkDevice_T *)device;
            data.m_pPhysicalDevice = (VkPhysicalDevice_T *)physical;
            data.m_pInstance = (VkInstance_T *)instance;
            data.m_pQueue = (VkQueue_T *)queue;
            data.m_nQueueFamilyIndex = queueFamily;
            data.m_nWidth = targetW;
            data.m_nHeight = targetH;
            data.m_nFormat = (uint32_t)kFormat;
            data.m_nSampleCount = 1;
            vr::Texture_t texture {};
            texture.handle = &data;
            texture.eType = vr::TextureType_Vulkan;
            texture.eColorSpace = vr::ColorSpace_Auto;
            vr::EVRCompositorError submitError = compositor->Submit( eye == 0 ? vr::Eye_Left : vr::Eye_Right, &texture );
            if ( submitError != vr::VRCompositorError_None )
            {
                std::printf( "{\"ok\":false,\"error\":\"Submit eye %d failed: %d\",\"frame\":%ld}\n", eye, (int)submitError, frame );
                std::fflush( stdout );
                return 1;
            }
        }
        ++submitted;
    }
    std::printf( "{\"ok\":true,\"submitted\":%ld,\"width\":%u,\"height\":%u}\n", submitted, targetW, targetH );
    std::fflush( stdout );
    vr::VR_Shutdown();
    return 0;
}
