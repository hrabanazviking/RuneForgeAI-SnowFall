// SnowFall SF-054 proof application (Vulkan path).
//
// A minimal ORIGINAL OpenVR scene application in the hellovr class:
// it renders a small known world - a large static LANDMARK quad and
// a small MOVER quad sliding sideways in front of it - into per-eye
// Vulkan images and submits them through the standard OpenVR
// compositor path, exactly like a real title. The SnowFall driver
// is the display, so the frames this application renders are what
// SnowFall perception reads back through the driver frame tap.
//
// Rendering is a tiny software rasterizer (the machine has no
// shader compiler; the submission path - the thing under proof -
// is the real Vulkan one, following the recipe proven by the
// SF-051 test application). Identity in the scene is carried by
// GEOMETRY AND MOTION, not colour: the landmark is the large
// static quad, the mover the small sliding one. Brightness only
// separates them for the segmenter (landmark 255, mover 128).
//
// --swap-frame N exchanges the two objects' geometry, motion and
// shade at frame N while their log ids stay put: the C-240
// falsifier (a surviving track id is not a surviving object).
//
// The application logs ground truth per frame as JSON lines (the
// world as IT drew it, from its own matrices). Perception never
// reads this log; the experiment compares against it afterwards.
// Original code against the published OpenVR and Vulkan APIs.
#include "openvr.h"

#include <vulkan/vulkan.h>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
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

uint32_t FindType( VkPhysicalDevice physical, uint32_t bits, VkMemoryPropertyFlags wanted )
{
    VkPhysicalDeviceMemoryProperties props {};
    vkGetPhysicalDeviceMemoryProperties( physical, &props );
    for ( uint32_t i = 0; i < props.memoryTypeCount; ++i )
        if ( ( bits & ( 1u << i ) ) && ( props.memoryTypes[ i ].propertyFlags & wanted ) == wanted )
            return i;
    return UINT32_MAX;
}

struct EyeImage { VkImage image = VK_NULL_HANDLE; VkDeviceMemory memory = VK_NULL_HANDLE; };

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

// ---- small matrix helpers (row-major, OpenVR convention) ----
struct Mat4 { float m[ 4 ][ 4 ]; };
struct Vec3 { float x, y, z; };

Mat4 Mul( const Mat4 &a, const Mat4 &b )
{
    Mat4 r {};
    for ( int i = 0; i < 4; ++i )
        for ( int j = 0; j < 4; ++j )
        {
            float s = 0.0f;
            for ( int k = 0; k < 4; ++k ) s += a.m[ i ][ k ] * b.m[ k ][ j ];
            r.m[ i ][ j ] = s;
        }
    return r;
}

Mat4 From34( const vr::HmdMatrix34_t &m )
{
    Mat4 r {};
    for ( int i = 0; i < 3; ++i )
        for ( int j = 0; j < 4; ++j ) r.m[ i ][ j ] = m.m[ i ][ j ];
    r.m[ 3 ][ 0 ] = 0; r.m[ 3 ][ 1 ] = 0; r.m[ 3 ][ 2 ] = 0; r.m[ 3 ][ 3 ] = 1;
    return r;
}

Mat4 RigidInverse( const Mat4 &a )
{
    Mat4 r {};
    for ( int i = 0; i < 3; ++i )
        for ( int j = 0; j < 3; ++j ) r.m[ i ][ j ] = a.m[ j ][ i ];
    for ( int i = 0; i < 3; ++i )
        r.m[ i ][ 3 ] = -( r.m[ i ][ 0 ] * a.m[ 0 ][ 3 ] + r.m[ i ][ 1 ] * a.m[ 1 ][ 3 ] + r.m[ i ][ 2 ] * a.m[ 2 ][ 3 ] );
    r.m[ 3 ][ 0 ] = 0; r.m[ 3 ][ 1 ] = 0; r.m[ 3 ][ 2 ] = 0; r.m[ 3 ][ 3 ] = 1;
    return r;
}

void QuatFromMat( const Mat4 &m, float q[ 4 ] ) // w, x, y, z
{
    float t = m.m[ 0 ][ 0 ] + m.m[ 1 ][ 1 ] + m.m[ 2 ][ 2 ];
    if ( t > 0.0f )
    {
        float s = std::sqrt( t + 1.0f ) * 2.0f;
        q[ 0 ] = 0.25f * s;
        q[ 1 ] = ( m.m[ 2 ][ 1 ] - m.m[ 1 ][ 2 ] ) / s;
        q[ 2 ] = ( m.m[ 0 ][ 2 ] - m.m[ 2 ][ 0 ] ) / s;
        q[ 3 ] = ( m.m[ 1 ][ 0 ] - m.m[ 0 ][ 1 ] ) / s;
    }
    else if ( m.m[ 0 ][ 0 ] > m.m[ 1 ][ 1 ] && m.m[ 0 ][ 0 ] > m.m[ 2 ][ 2 ] )
    {
        float s = std::sqrt( 1.0f + m.m[ 0 ][ 0 ] - m.m[ 1 ][ 1 ] - m.m[ 2 ][ 2 ] ) * 2.0f;
        q[ 0 ] = ( m.m[ 2 ][ 1 ] - m.m[ 1 ][ 2 ] ) / s;
        q[ 1 ] = 0.25f * s;
        q[ 2 ] = ( m.m[ 0 ][ 1 ] + m.m[ 1 ][ 0 ] ) / s;
        q[ 3 ] = ( m.m[ 0 ][ 2 ] + m.m[ 2 ][ 0 ] ) / s;
    }
    else if ( m.m[ 1 ][ 1 ] > m.m[ 2 ][ 2 ] )
    {
        float s = std::sqrt( 1.0f + m.m[ 1 ][ 1 ] - m.m[ 0 ][ 0 ] - m.m[ 2 ][ 2 ] ) * 2.0f;
        q[ 0 ] = ( m.m[ 0 ][ 2 ] - m.m[ 2 ][ 0 ] ) / s;
        q[ 1 ] = ( m.m[ 0 ][ 1 ] + m.m[ 1 ][ 0 ] ) / s;
        q[ 2 ] = 0.25f * s;
        q[ 3 ] = ( m.m[ 1 ][ 2 ] + m.m[ 2 ][ 1 ] ) / s;
    }
    else
    {
        float s = std::sqrt( 1.0f + m.m[ 2 ][ 2 ] - m.m[ 0 ][ 0 ] - m.m[ 1 ][ 1 ] ) * 2.0f;
        q[ 0 ] = ( m.m[ 1 ][ 0 ] - m.m[ 0 ][ 1 ] ) / s;
        q[ 1 ] = ( m.m[ 0 ][ 2 ] + m.m[ 2 ][ 0 ] ) / s;
        q[ 2 ] = ( m.m[ 1 ][ 2 ] + m.m[ 2 ][ 1 ] ) / s;
        q[ 3 ] = 0.25f * s;
    }
}

// ---- software rasterizer ----
struct Raster
{
    int W = 0, H = 0;
    std::vector<uint8_t> px;
    std::vector<float> zb;
    void Init( int w, int h ) { W = w; H = h; px.assign( (size_t)W * H * 4, 0 ); zb.assign( (size_t)W * H, 0.0f ); }
    void Clear( uint8_t r, uint8_t g, uint8_t b )
    {
        for ( size_t i = 0; i + 3 < px.size(); i += 4 ) { px[ i ] = r; px[ i + 1 ] = g; px[ i + 2 ] = b; px[ i + 3 ] = 255; }
        std::fill( zb.begin(), zb.end(), 1e30f );
    }
    // Project a world point; returns false when behind the eye.
    bool Project( const Mat4 &vp, const Vec3 &p, float &sx, float &sy, float &depth ) const
    {
        float cx = vp.m[ 0 ][ 0 ] * p.x + vp.m[ 0 ][ 1 ] * p.y + vp.m[ 0 ][ 2 ] * p.z + vp.m[ 0 ][ 3 ];
        float cy = vp.m[ 1 ][ 0 ] * p.x + vp.m[ 1 ][ 1 ] * p.y + vp.m[ 1 ][ 2 ] * p.z + vp.m[ 1 ][ 3 ];
        float cw = vp.m[ 3 ][ 0 ] * p.x + vp.m[ 3 ][ 1 ] * p.y + vp.m[ 3 ][ 2 ] * p.z + vp.m[ 3 ][ 3 ];
        if ( cw <= 0.05f ) return false;
        float nx = cx / cw, ny = cy / cw;
        sx = ( nx * 0.5f + 0.5f ) * (float)W;
        sy = ( 0.5f - ny * 0.5f ) * (float)H;
        depth = cw; // view depth grows away from the eye
        return true;
    }
    void Tri( float x0, float y0, float d0, float x1, float y1, float d1,
              float x2, float y2, float d2, uint8_t shade )
    {
        float minx = std::max( 0.0f, std::floor( std::min( { x0, x1, x2 } ) ) );
        float maxx = std::min( (float)W - 1.0f, std::ceil( std::max( { x0, x1, x2 } ) ) );
        float miny = std::max( 0.0f, std::floor( std::min( { y0, y1, y2 } ) ) );
        float maxy = std::min( (float)H - 1.0f, std::ceil( std::max( { y0, y1, y2 } ) ) );
        float denom = ( y1 - y2 ) * ( x0 - x2 ) + ( x2 - x1 ) * ( y0 - y2 );
        if ( std::fabs( denom ) < 1e-9f ) return;
        for ( int y = (int)miny; y <= (int)maxy; ++y )
            for ( int x = (int)minx; x <= (int)maxx; ++x )
            {
                float w0 = ( ( y1 - y2 ) * ( x - x2 ) + ( x2 - x1 ) * ( y - y2 ) ) / denom;
                float w1 = ( ( y2 - y0 ) * ( x - x2 ) + ( x0 - x2 ) * ( y - y2 ) ) / denom;
                float w2 = 1.0f - w0 - w1;
                if ( w0 < 0.0f || w1 < 0.0f || w2 < 0.0f ) continue;
                float d = w0 * d0 + w1 * d1 + w2 * d2;
                size_t idx = (size_t)y * (size_t)W + (size_t)x;
                if ( d < zb[ idx ] )
                {
                    zb[ idx ] = d;
                    px[ idx * 4 ] = shade; px[ idx * 4 + 1 ] = shade; px[ idx * 4 + 2 ] = shade; px[ idx * 4 + 3 ] = 255;
                }
            }
    }
    void Quad( const Mat4 &vp, const Vec3 &center, float w, float h, uint8_t shade )
    {
        Vec3 c[ 4 ] = { { center.x - w / 2, center.y - h / 2, center.z },
                        { center.x + w / 2, center.y - h / 2, center.z },
                        { center.x + w / 2, center.y + h / 2, center.z },
                        { center.x - w / 2, center.y + h / 2, center.z } };
        float sx[ 4 ], sy[ 4 ], d[ 4 ];
        for ( int i = 0; i < 4; ++i )
            if ( !Project( vp, c[ i ], sx[ i ], sy[ i ], d[ i ] ) ) return;
        Tri( sx[ 0 ], sy[ 0 ], d[ 0 ], sx[ 1 ], sy[ 1 ], d[ 1 ], sx[ 2 ], sy[ 2 ], d[ 2 ], shade );
        Tri( sx[ 0 ], sy[ 0 ], d[ 0 ], sx[ 2 ], sy[ 2 ], d[ 2 ], sx[ 3 ], sy[ 3 ], d[ 3 ], shade );
    }
};

struct ObjSpec { Vec3 center; float w, h; uint8_t shade; };

} // namespace

int main( int argc, char **argv )
{
    long frames = 1200;
    long swapFrame = -1;
    bool moverOn = true;
    const char *logPath = "";
    for ( int i = 1; i < argc; ++i )
    {
        if ( std::strcmp( argv[ i ], "--frames" ) == 0 && i + 1 < argc ) frames = std::atol( argv[ ++i ] );
        else if ( std::strcmp( argv[ i ], "--swap-frame" ) == 0 && i + 1 < argc ) swapFrame = std::atol( argv[ ++i ] );
        else if ( std::strcmp( argv[ i ], "--mover" ) == 0 && i + 1 < argc ) moverOn = std::atoi( argv[ ++i ] ) != 0;
        else if ( std::strcmp( argv[ i ], "--log" ) == 0 && i + 1 < argc ) logPath = argv[ ++i ];
    }
    FILE *log = logPath[ 0 ] ? std::fopen( logPath, "w" ) : nullptr;

    vr::EVRInitError initError = vr::VRInitError_None;
    vr::IVRSystem *system = vr::VR_Init( &initError, vr::VRApplication_Scene );
    if ( !system ) return Fail( "VR_Init", (long)initError );
    vr::IVRCompositor *compositor = vr::VRCompositor();
    if ( !compositor ) return Fail( "VRCompositor", -1 );

    uint32_t targetW = 0, targetH = 0;
    system->GetRecommendedRenderTargetSize( &targetW, &targetH );
    if ( targetW == 0 || targetH == 0 ) return Fail( "render target size", -1 );

    char extBuffer[ 4096 ];
    compositor->GetVulkanInstanceExtensionsRequired( extBuffer, sizeof( extBuffer ) );
    std::vector<std::string> instNames = SplitExtensions( extBuffer );
    std::vector<const char *> instExts;
    for ( auto &n : instNames ) instExts.push_back( n.c_str() );
    VkApplicationInfo appInfo {};
    appInfo.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO;
    appInfo.apiVersion = VK_API_VERSION_1_1;
    appInfo.pApplicationName = "snowfall_vr_scene_app";
    VkInstanceCreateInfo instanceInfo {};
    instanceInfo.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO;
    instanceInfo.pApplicationInfo = &appInfo;
    instanceInfo.enabledExtensionCount = (uint32_t)instExts.size();
    instanceInfo.ppEnabledExtensionNames = instExts.data();
    VkInstance instance = VK_NULL_HANDLE;
    if ( vkCreateInstance( &instanceInfo, nullptr, &instance ) != VK_SUCCESS ) return Fail( "vkCreateInstance", -1 );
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
    compositor->GetVulkanDeviceExtensionsRequired( (VkPhysicalDevice_T *)physical, extBuffer, sizeof( extBuffer ) );
    std::vector<std::string> devNames = SplitExtensions( extBuffer );
    std::vector<const char *> devExts;
    for ( auto &n : devNames ) devExts.push_back( n.c_str() );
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
    deviceInfo.enabledExtensionCount = (uint32_t)devExts.size();
    deviceInfo.ppEnabledExtensionNames = devExts.data();
    VkDevice device = VK_NULL_HANDLE;
    if ( vkCreateDevice( physical, &deviceInfo, nullptr, &device ) != VK_SUCCESS ) return Fail( "vkCreateDevice", -1 );
    VkQueue queue = VK_NULL_HANDLE;
    vkGetDeviceQueue( device, queueFamily, 0, &queue );

    const VkFormat kFormat = VK_FORMAT_R8G8B8A8_UNORM;
    EyeImage eyes[ 2 ];
    for ( int eye = 0; eye < 2; ++eye )
        if ( !CreateImage( device, physical, targetW, targetH, kFormat, eyes[ eye ] ) )
            return Fail( "CreateImage(eye)", -1 );

    // Host-visible staging buffer for the rasterizer's output.
    const VkDeviceSize stageBytes = (VkDeviceSize)targetW * targetH * 4;
    VkBuffer stage = VK_NULL_HANDLE;
    VkDeviceMemory stageMem = VK_NULL_HANDLE;
    {
        VkBufferCreateInfo binfo {};
        binfo.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO;
        binfo.size = stageBytes;
        binfo.usage = VK_BUFFER_USAGE_TRANSFER_SRC_BIT;
        binfo.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
        if ( vkCreateBuffer( device, &binfo, nullptr, &stage ) != VK_SUCCESS ) return Fail( "vkCreateBuffer", -1 );
        VkMemoryRequirements req {};
        vkGetBufferMemoryRequirements( device, stage, &req );
        uint32_t type = FindType( physical, req.memoryTypeBits,
                                  VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT );
        if ( type == UINT32_MAX ) return Fail( "staging memory type", -1 );
        VkMemoryAllocateInfo alloc {};
        alloc.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO;
        alloc.allocationSize = req.size;
        alloc.memoryTypeIndex = type;
        if ( vkAllocateMemory( device, &alloc, nullptr, &stageMem ) != VK_SUCCESS ) return Fail( "vkAllocateMemory(stage)", -1 );
        if ( vkBindBufferMemory( device, stage, stageMem, 0 ) != VK_SUCCESS ) return Fail( "vkBindBufferMemory", -1 );
    }
    void *stagePtr = nullptr;
    if ( vkMapMemory( device, stageMem, 0, stageBytes, 0, &stagePtr ) != VK_SUCCESS ) return Fail( "vkMapMemory", -1 );

    VkCommandPoolCreateInfo poolInfo {};
    poolInfo.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO;
    poolInfo.queueFamilyIndex = queueFamily;
    poolInfo.flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT;
    VkCommandPool pool = VK_NULL_HANDLE;
    if ( vkCreateCommandPool( device, &poolInfo, nullptr, &pool ) != VK_SUCCESS ) return Fail( "vkCreateCommandPool", -1 );
    VkCommandBufferAllocateInfo cmdAlloc {};
    cmdAlloc.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO;
    cmdAlloc.commandPool = pool;
    cmdAlloc.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
    cmdAlloc.commandBufferCount = 1;
    VkCommandBuffer cmd = VK_NULL_HANDLE;
    if ( vkAllocateCommandBuffers( device, &cmdAlloc, &cmd ) != VK_SUCCESS ) return Fail( "vkAllocateCommandBuffers", -1 );

    auto barrier = [ & ]( VkImage image, VkImageLayout from, VkImageLayout to, VkAccessFlags src, VkAccessFlags dst ) {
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
        vkCmdPipelineBarrier( cmd, VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, VK_PIPELINE_STAGE_ALL_COMMANDS_BIT,
                              0, 0, nullptr, 0, nullptr, 1, &b );
    };

    Raster raster;
    raster.Init( (int)targetW, (int)targetH );
    std::printf( "{\"ok\":true,\"stage\":\"init\",\"width\":%u,\"height\":%u}\n", targetW, targetH );
    std::fflush( stdout );
    vr::TrackedDevicePose_t poses[ vr::k_unMaxTrackedDeviceCount ];
    const auto t0 = std::chrono::steady_clock::now();
    long submitted = 0;
    for ( long frame = 0; frame < frames; ++frame )
    {
        vr::EVRCompositorError waitError = compositor->WaitGetPoses( poses, vr::k_unMaxTrackedDeviceCount, nullptr, 0 );
        if ( waitError != vr::VRCompositorError_None && waitError != vr::VRCompositorError_DoNotHaveFocus )
            return Fail( "WaitGetPoses", (long)waitError );
        double t = std::chrono::duration<double>( std::chrono::steady_clock::now() - t0 ).count();
        bool swapped = ( swapFrame >= 0 && frame >= swapFrame );
        ObjSpec landmarkHome { { 0.0f, 1.6f, -6.0f }, 4.0f, 3.0f, 255 };
        ObjSpec moverNow { { (float)( 1.8 * std::sin( 0.9 * t ) ), 1.6f, -5.0f }, 1.0f, 1.0f, 128 };
        ObjSpec landmarkSpec = swapped ? moverNow : landmarkHome;
        ObjSpec moverSpec = swapped ? landmarkHome : moverNow;
        const auto &hmdPose = poses[ vr::k_unTrackedDeviceIndex_Hmd ];
        bool hmdValid = hmdPose.bPoseIsValid;
        Mat4 hmd = From34( hmdPose.mDeviceToAbsoluteTracking );
        float centroidLog[ 2 ][ 2 ][ 2 ]; // [object][eye] -> (x, y) source px
        bool centroidOk[ 2 ][ 2 ] = {};
        for ( int eye = 0; eye < 2; ++eye )
        {
            vr::HmdMatrix44_t projRaw = system->GetProjectionMatrix( eye == 0 ? vr::Eye_Left : vr::Eye_Right, 0.1f, 100.0f );
            Mat4 proj {};
            for ( int i = 0; i < 4; ++i ) for ( int j = 0; j < 4; ++j ) proj.m[ i ][ j ] = projRaw.m[ i ][ j ]; // HmdMatrix44 storage is row-major math order
            Mat4 eyeToHead = From34( system->GetEyeToHeadTransform( eye == 0 ? vr::Eye_Left : vr::Eye_Right ) );
            Mat4 vp = Mul( proj, RigidInverse( Mul( hmd, eyeToHead ) ) );
            raster.Clear( 12, 12, 18 );
            raster.Quad( vp, landmarkSpec.center, landmarkSpec.w, landmarkSpec.h, landmarkSpec.shade );
            if ( moverOn ) raster.Quad( vp, moverSpec.center, moverSpec.w, moverSpec.h, moverSpec.shade );
            const ObjSpec *specs[ 2 ] = { &landmarkSpec, &moverSpec };
            for ( int o = 0; o < 2; ++o )
            {
                float sx, sy, d;
                centroidOk[ o ][ eye ] = raster.Project( vp, specs[ o ]->center, sx, sy, d );
                centroidLog[ o ][ eye ][ 0 ] = sx;
                centroidLog[ o ][ eye ][ 1 ] = sy;
            }
            std::memcpy( stagePtr, raster.px.data(), (size_t)stageBytes );
            vkResetCommandBuffer( cmd, 0 );
            VkCommandBufferBeginInfo begin {};
            begin.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO;
            begin.flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
            vkBeginCommandBuffer( cmd, &begin );
            barrier( eyes[ eye ].image, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 0, VK_ACCESS_TRANSFER_WRITE_BIT );
            VkBufferImageCopy region {};
            region.bufferOffset = 0;
            region.bufferRowLength = 0;
            region.bufferImageHeight = 0;
            region.imageSubresource = { VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1 };
            region.imageOffset = { 0, 0, 0 };
            region.imageExtent = { targetW, targetH, 1 };
            vkCmdCopyBufferToImage( cmd, stage, eyes[ eye ].image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, &region );
            barrier( eyes[ eye ].image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_IMAGE_LAYOUT_GENERAL, VK_ACCESS_TRANSFER_WRITE_BIT, VK_ACCESS_MEMORY_READ_BIT );
            vkEndCommandBuffer( cmd );
            VkSubmitInfo submit {};
            submit.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO;
            submit.commandBufferCount = 1;
            submit.pCommandBuffers = &cmd;
            vkQueueSubmit( queue, 1, &submit, VK_NULL_HANDLE );
            vkQueueWaitIdle( queue );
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
        compositor->PostPresentHandoff();
        ++submitted;
        if ( log )
        {
            float q[ 4 ];
            QuatFromMat( hmd, q );
            std::fprintf( log, "{\"frame\":%ld,\"t\":%.3f,\"hmd_valid\":%s,\"hmd_pos\":[%.4f,%.4f,%.4f],\"hmd_rot\":[%.5f,%.5f,%.5f,%.5f],\"swapped\":%s,\"objects\":[",
                          frame, t, hmdValid ? "true" : "false",
                          hmd.m[ 0 ][ 3 ], hmd.m[ 1 ][ 3 ], hmd.m[ 2 ][ 3 ], q[ 0 ], q[ 1 ], q[ 2 ], q[ 3 ],
                          swapped ? "true" : "false" );
            const char *ids[ 2 ] = { "landmark", "mover" };
            const ObjSpec *specs[ 2 ] = { &landmarkSpec, &moverSpec };
            for ( int o = 0; o < 2; ++o )
            {
                std::fprintf( log, "%s{\"id\":\"%s\",\"shade\":%d,\"center\":[%.3f,%.3f,%.3f],\"size\":[%.2f,%.2f],\"centroid_left_px\":[%.1f,%.1f],\"centroid_right_px\":[%.1f,%.1f]}",
                              o ? "," : "", ids[ o ], (int)specs[ o ]->shade,
                              specs[ o ]->center.x, specs[ o ]->center.y, specs[ o ]->center.z,
                              specs[ o ]->w, specs[ o ]->h,
                              centroidLog[ o ][ 0 ][ 0 ], centroidLog[ o ][ 0 ][ 1 ],
                              centroidLog[ o ][ 1 ][ 0 ], centroidLog[ o ][ 1 ][ 1 ] );
            }
            std::fprintf( log, "]}\n" );
            std::fflush( log );
        }
    }
    std::printf( "{\"ok\":true,\"submitted\":%ld,\"width\":%u,\"height\":%u}\n", submitted, targetW, targetH );
    std::fflush( stdout );
    if ( log ) std::fclose( log );
    vr::VR_Shutdown();
    return 0;
}
