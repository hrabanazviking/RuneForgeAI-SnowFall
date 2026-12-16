// SnowFall VR Vulkan readback implementation (SF-051). See vk_tap.h.
#include "vk_tap.h"

#include "openvr_driver.h"

#include <vulkan/vulkan.h>

#include <cstring>
#include <unistd.h>
#include <vector>

namespace snowfall_vr
{

struct ImportedImage
{
    VkCandidate *candidate = nullptr;
    VkImage image = VK_NULL_HANDLE;
    VkDeviceMemory memory = VK_NULL_HANDLE;
    VkBuffer staging = VK_NULL_HANDLE;
    VkDeviceMemory stagingMemory = VK_NULL_HANDLE;
    uint32_t width = 0;
    uint32_t height = 0;
    VkDeviceSize stagingSize = 0;
};

struct VkCandidate
{
    VkPhysicalDevice physical = VK_NULL_HANDLE;
    VkDevice device = VK_NULL_HANDLE;
    VkQueue queue = VK_NULL_HANDLE;
    uint32_t queueFamily = 0;
    VkCommandPool pool = VK_NULL_HANDLE;
    bool tried = false;
    bool ready = false;
    std::string error;
    std::string name;
};

namespace
{
std::string VkErr( const char *what, VkResult result )
{
    return std::string( what ) + " failed: VkResult " + std::to_string( (int)result );
}

uint32_t FindMemoryType( VkPhysicalDevice physical, uint32_t typeBits, VkMemoryPropertyFlags wanted )
{
    VkPhysicalDeviceMemoryProperties props {};
    vkGetPhysicalDeviceMemoryProperties( physical, &props );
    for ( uint32_t i = 0; i < props.memoryTypeCount; ++i )
    {
        if ( ( typeBits & ( 1u << i ) ) && ( props.memoryTypes[ i ].propertyFlags & wanted ) == wanted )
            return i;
    }
    return UINT32_MAX;
}
} // namespace

VkTap::VkTap() = default;

VkTap::~VkTap()
{
    std::lock_guard<std::mutex> lock( m_mutex );
    for ( auto &entry : m_images ) DestroyImageLocked( entry.second );
    m_images.clear();
    for ( VkCandidate *candidate : m_candidates )
    {
        if ( candidate->device )
        {
            vkDeviceWaitIdle( candidate->device );
            if ( candidate->pool ) vkDestroyCommandPool( candidate->device, candidate->pool, nullptr );
            vkDestroyDevice( candidate->device, nullptr );
        }
        delete candidate;
    }
    if ( m_instance ) vkDestroyInstance( (VkInstance)m_instance, nullptr );
}

void VkTap::DestroyImageLocked( ImportedImage *img )
{
    if ( !img || !img->candidate || !img->candidate->device ) { delete img; return; }
    VkDevice device = img->candidate->device;
    if ( img->staging ) vkDestroyBuffer( device, img->staging, nullptr );
    if ( img->stagingMemory ) vkFreeMemory( device, img->stagingMemory, nullptr );
    if ( img->image ) vkDestroyImage( device, img->image, nullptr );
    if ( img->memory ) vkFreeMemory( device, img->memory, nullptr );
    delete img;
}

bool VkTap::InitInstanceLocked( std::string &errorOut )
{
    if ( m_instanceReady ) return true;
    if ( !m_initError.empty() ) { errorOut = m_initError; return false; }
    VkApplicationInfo appInfo {};
    appInfo.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO;
    appInfo.apiVersion = VK_API_VERSION_1_1;
    appInfo.pApplicationName = "snowfall_vr_tap";
    const char *instanceExts[] = { VK_KHR_EXTERNAL_MEMORY_CAPABILITIES_EXTENSION_NAME,
                                   VK_KHR_GET_PHYSICAL_DEVICE_PROPERTIES_2_EXTENSION_NAME };
    VkInstanceCreateInfo instanceInfo {};
    instanceInfo.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO;
    instanceInfo.pApplicationInfo = &appInfo;
    instanceInfo.enabledExtensionCount = 2;
    instanceInfo.ppEnabledExtensionNames = instanceExts;
    VkInstance instance = VK_NULL_HANDLE;
    VkResult result = vkCreateInstance( &instanceInfo, nullptr, &instance );
    if ( result != VK_SUCCESS ) { m_initError = VkErr( "vkCreateInstance", result ); errorOut = m_initError; return false; }
    m_instance = instance;
    uint32_t deviceCount = 0;
    vkEnumeratePhysicalDevices( instance, &deviceCount, nullptr );
    if ( deviceCount == 0 ) { m_initError = "no Vulkan physical devices"; errorOut = m_initError; return false; }
    std::vector<VkPhysicalDevice> devices( deviceCount );
    vkEnumeratePhysicalDevices( instance, &deviceCount, devices.data() );
    for ( auto physical : devices )
    {
        auto *candidate = new VkCandidate();
        candidate->physical = physical;
        VkPhysicalDeviceProperties props {};
        vkGetPhysicalDeviceProperties( physical, &props );
        candidate->name = props.deviceName;
        m_candidates.push_back( candidate );
    }
    m_instanceReady = true;
    return true;
}

bool VkTap::InitCandidateLocked( VkCandidate *candidate, std::string &errorOut )
{
    if ( candidate->ready ) return true;
    if ( candidate->tried ) { errorOut = candidate->error; return false; }
    candidate->tried = true;
    auto fail = [ candidate, &errorOut ]( const std::string &msg ) { candidate->error = msg; errorOut = msg; return false; };
    uint32_t familyCount = 0;
    vkGetPhysicalDeviceQueueFamilyProperties( candidate->physical, &familyCount, nullptr );
    std::vector<VkQueueFamilyProperties> families( familyCount );
    vkGetPhysicalDeviceQueueFamilyProperties( candidate->physical, &familyCount, families.data() );
    candidate->queueFamily = UINT32_MAX;
    for ( uint32_t i = 0; i < familyCount; ++i )
        if ( families[ i ].queueFlags & VK_QUEUE_GRAPHICS_BIT ) { candidate->queueFamily = i; break; }
    if ( candidate->queueFamily == UINT32_MAX ) return fail( "no graphics queue family" );
    const char *deviceExts[] = { VK_KHR_EXTERNAL_MEMORY_FD_EXTENSION_NAME,
                                 VK_EXT_EXTERNAL_MEMORY_DMA_BUF_EXTENSION_NAME };
    float priority = 1.0f;
    VkDeviceQueueCreateInfo queueInfo {};
    queueInfo.sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO;
    queueInfo.queueFamilyIndex = candidate->queueFamily;
    queueInfo.queueCount = 1;
    queueInfo.pQueuePriorities = &priority;
    VkDeviceCreateInfo deviceInfo {};
    deviceInfo.sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO;
    deviceInfo.queueCreateInfoCount = 1;
    deviceInfo.pQueueCreateInfos = &queueInfo;
    deviceInfo.enabledExtensionCount = 2;
    deviceInfo.ppEnabledExtensionNames = deviceExts;
    VkResult result = vkCreateDevice( candidate->physical, &deviceInfo, nullptr, &candidate->device );
    if ( result != VK_SUCCESS ) return fail( VkErr( "vkCreateDevice", result ) );
    vkGetDeviceQueue( candidate->device, candidate->queueFamily, 0, &candidate->queue );
    VkCommandPoolCreateInfo poolInfo {};
    poolInfo.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO;
    poolInfo.queueFamilyIndex = candidate->queueFamily;
    poolInfo.flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT;
    result = vkCreateCommandPool( candidate->device, &poolInfo, nullptr, &candidate->pool );
    if ( result != VK_SUCCESS ) return fail( VkErr( "vkCreateCommandPool", result ) );
    candidate->ready = true;
    return true;
}

ImportedImage *VkTap::ImportLocked( uint64_t handle, uint32_t width, uint32_t height, uint32_t format,
                                     std::string &errorOut )
{
    auto found = m_images.find( handle );
    if ( found != m_images.end() ) return found->second;
    if ( !InitInstanceLocked( errorOut ) ) return nullptr;
    vr::IVRIPCResourceManagerClient *manager = vr::VRIPCResourceManager();
    if ( !manager ) { errorOut = "no IPC resource manager"; return nullptr; }

    std::string lastError = "no candidate device accepted the shared image";
    // If a winner is known, only it is tried; otherwise every
    // candidate gets a chance with a fresh fd reference.
    std::vector<VkCandidate *> order;
    if ( m_winner ) order.push_back( m_winner );
    else order = m_candidates;
    for ( VkCandidate *candidate : order )
    {
        std::string candidateError;
        if ( !InitCandidateLocked( candidate, candidateError ) ) { lastError = candidateError; continue; }
        uint64_t ipcHandle = 0;
        if ( !manager->RefResource( (vr::SharedTextureHandle_t)handle, &ipcHandle ) )
        { errorOut = "RefResource failed"; return nullptr; }
        int fd = -1;
        if ( !manager->ReceiveSharedFd( ipcHandle, &fd ) || fd < 0 )
        { errorOut = "ReceiveSharedFd failed"; return nullptr; }
        const uint32_t handleTypesToTry[ 2 ] = { VK_EXTERNAL_MEMORY_HANDLE_TYPE_DMA_BUF_BIT_EXT,
                                                 VK_EXTERNAL_MEMORY_HANDLE_TYPE_OPAQUE_FD_BIT };
        ImportedImage *built = nullptr;
        for ( int attempt = 0; attempt < 2 && !built; ++attempt )
        {
            int attemptFd = ::dup( fd );
            if ( attemptFd < 0 ) { lastError = "dup(fd) failed"; break; }
            std::string attemptError;
            built = BuildImported( candidate, attemptFd, handleTypesToTry[ attempt ], width, height, format, attemptError );
            if ( !built ) lastError = candidate->name + ": " + attemptError;
        }
        ::close( fd );
        if ( built )
        {
            m_winner = candidate;
            m_images[ handle ] = built;
            return built;
        }
    }
    errorOut = lastError;
    return nullptr;
}

ImportedImage *VkTap::BuildImported( VkCandidate *candidate, int fd, uint32_t handleType,
                                     uint32_t width, uint32_t height, uint32_t format,
                                     std::string &errorOut )
{
    VkDevice device = candidate->device;
    auto *img = new ImportedImage();
    img->candidate = candidate;
    img->width = width;
    img->height = height;
    bool fdOwnedByVulkan = false;
    auto fail = [ & ]( const std::string &msg ) {
        errorOut = msg;
        if ( !fdOwnedByVulkan ) ::close( fd );
        if ( img->staging ) vkDestroyBuffer( device, img->staging, nullptr );
        if ( img->stagingMemory ) vkFreeMemory( device, img->stagingMemory, nullptr );
        if ( img->image ) vkDestroyImage( device, img->image, nullptr );
        if ( img->memory ) vkFreeMemory( device, img->memory, nullptr );
        delete img;
        return nullptr;
    };

    VkExternalMemoryImageCreateInfo externalInfo {};
    externalInfo.sType = VK_STRUCTURE_TYPE_EXTERNAL_MEMORY_IMAGE_CREATE_INFO;
    externalInfo.handleTypes = handleType;
    VkImageCreateInfo imageInfo {};
    imageInfo.sType = VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO;
    imageInfo.pNext = &externalInfo;
    imageInfo.imageType = VK_IMAGE_TYPE_2D;
    imageInfo.format = (VkFormat)format;
    imageInfo.extent = { width, height, 1 };
    imageInfo.mipLevels = 1;
    imageInfo.arrayLayers = 1;
    imageInfo.samples = VK_SAMPLE_COUNT_1_BIT;
    imageInfo.tiling = VK_IMAGE_TILING_OPTIMAL;
    imageInfo.usage = VK_IMAGE_USAGE_TRANSFER_SRC_BIT;
    imageInfo.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
    imageInfo.initialLayout = VK_IMAGE_LAYOUT_UNDEFINED;
    VkResult result = vkCreateImage( device, &imageInfo, nullptr, &img->image );
    if ( result != VK_SUCCESS ) return fail( VkErr( "vkCreateImage(external)", result ) );

    // Extension function: not exported by the loader directly.
    auto pfnGetMemoryFdProperties = (PFN_vkGetMemoryFdPropertiesKHR)
        vkGetDeviceProcAddr( device, "vkGetMemoryFdPropertiesKHR" );
    if ( !pfnGetMemoryFdProperties ) return fail( "vkGetMemoryFdPropertiesKHR not available on this device" );
    VkMemoryFdPropertiesKHR fdProps {};
    fdProps.sType = VK_STRUCTURE_TYPE_MEMORY_FD_PROPERTIES_KHR;
    result = pfnGetMemoryFdProperties( device, (VkExternalMemoryHandleTypeFlagBits)handleType, fd, &fdProps );
    if ( result != VK_SUCCESS ) return fail( VkErr( "vkGetMemoryFdPropertiesKHR", result ) );

    VkMemoryRequirements memReq {};
    vkGetImageMemoryRequirements( device, img->image, &memReq );
    uint32_t typeIndex = FindMemoryType( candidate->physical, fdProps.memoryTypeBits & memReq.memoryTypeBits, 0 );
    if ( typeIndex == UINT32_MAX ) typeIndex = FindMemoryType( candidate->physical, fdProps.memoryTypeBits, 0 );
    if ( typeIndex == UINT32_MAX ) return fail( "no compatible memory type for imported image" );

    VkImportMemoryFdInfoKHR importInfo {};
    importInfo.sType = VK_STRUCTURE_TYPE_IMPORT_MEMORY_FD_INFO_KHR;
    importInfo.handleType = (VkExternalMemoryHandleTypeFlagBits)handleType;
    importInfo.fd = fd;
    VkMemoryDedicatedAllocateInfo dedicated {};
    dedicated.sType = VK_STRUCTURE_TYPE_MEMORY_DEDICATED_ALLOCATE_INFO;
    dedicated.image = img->image;
    importInfo.pNext = &dedicated;
    VkMemoryAllocateInfo allocInfo {};
    allocInfo.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO;
    allocInfo.pNext = &importInfo;
    // A dedicated import allocates the fd's own size: seek the
    // dma-buf to its end for the authoritative byte count.
    VkDeviceSize fdSize = 0;
    {
        off_t end = ::lseek( fd, 0, SEEK_END );
        if ( end > 0 ) fdSize = (VkDeviceSize)end;
        ::lseek( fd, 0, SEEK_SET );
    }
    allocInfo.allocationSize = fdSize > memReq.size ? fdSize : memReq.size;
    allocInfo.memoryTypeIndex = typeIndex;
    result = vkAllocateMemory( device, &allocInfo, nullptr, &img->memory );
    if ( result != VK_SUCCESS ) return fail( VkErr( "vkAllocateMemory(import)", result ) );
    fdOwnedByVulkan = true; // a successful import consumes the fd
    result = vkBindImageMemory( device, img->image, img->memory, 0 );
    if ( result != VK_SUCCESS ) return fail( VkErr( "vkBindImageMemory", result ) );

    img->stagingSize = (VkDeviceSize)width * height * 4;
    VkBufferCreateInfo bufferInfo {};
    bufferInfo.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO;
    bufferInfo.size = img->stagingSize;
    bufferInfo.usage = VK_BUFFER_USAGE_TRANSFER_DST_BIT;
    bufferInfo.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
    result = vkCreateBuffer( device, &bufferInfo, nullptr, &img->staging );
    if ( result != VK_SUCCESS ) return fail( VkErr( "vkCreateBuffer(staging)", result ) );
    VkMemoryRequirements bufferReq {};
    vkGetBufferMemoryRequirements( device, img->staging, &bufferReq );
    // Prefer HOST_CACHED staging: an uncached host-visible type
    // makes the CPU-side read of the mapped buffer crawl (measured
    // ~90 MB/s on the Renoir APU, ~94 ms for one eye frame), while
    // the GPU copy itself is milliseconds.
    uint32_t stagingType = FindMemoryType( candidate->physical, bufferReq.memoryTypeBits,
                                           VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT |
                                           VK_MEMORY_PROPERTY_HOST_CACHED_BIT );
    if ( stagingType == UINT32_MAX )
        stagingType = FindMemoryType( candidate->physical, bufferReq.memoryTypeBits,
                                      VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT );
    if ( stagingType == UINT32_MAX ) return fail( "no host-visible staging memory type" );
    VkMemoryAllocateInfo stagingAlloc {};
    stagingAlloc.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO;
    stagingAlloc.allocationSize = bufferReq.size;
    stagingAlloc.memoryTypeIndex = stagingType;
    result = vkAllocateMemory( device, &stagingAlloc, nullptr, &img->stagingMemory );
    if ( result != VK_SUCCESS ) return fail( VkErr( "vkAllocateMemory(staging)", result ) );
    result = vkBindBufferMemory( device, img->staging, img->stagingMemory, 0 );
    if ( result != VK_SUCCESS ) return fail( VkErr( "vkBindBufferMemory", result ) );
    return img;
}

bool VkTap::Readback( uint64_t sharedHandle, uint32_t width, uint32_t height, uint32_t format,
                      std::string &pixelsOut, std::string &errorOut )
{
    std::lock_guard<std::mutex> lock( m_mutex );
    ImportedImage *img = ImportLocked( sharedHandle, width, height, format, errorOut );
    if ( !img ) return false;
    VkCandidate *candidate = img->candidate;
    VkDevice device = candidate->device;

    VkCommandBufferAllocateInfo cmdAlloc {};
    cmdAlloc.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO;
    cmdAlloc.commandPool = candidate->pool;
    cmdAlloc.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
    cmdAlloc.commandBufferCount = 1;
    VkCommandBuffer cmd = VK_NULL_HANDLE;
    VkResult result = vkAllocateCommandBuffers( device, &cmdAlloc, &cmd );
    if ( result != VK_SUCCESS ) { errorOut = VkErr( "vkAllocateCommandBuffers", result ); return false; }
    auto done = [ & ]( bool ok, const std::string &msg ) {
        if ( !ok ) errorOut = msg;
        vkFreeCommandBuffers( device, candidate->pool, 1, &cmd );
        return ok;
    };
    VkCommandBufferBeginInfo beginInfo {};
    beginInfo.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO;
    beginInfo.flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
    result = vkBeginCommandBuffer( cmd, &beginInfo );
    if ( result != VK_SUCCESS ) return done( false, VkErr( "vkBeginCommandBuffer", result ) );
    VkBufferImageCopy region {};
    region.imageSubresource = { VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1 };
    region.imageExtent = { img->width, img->height, 1 };
    vkCmdCopyImageToBuffer( cmd, img->image, VK_IMAGE_LAYOUT_GENERAL, img->staging, 1, &region );
    result = vkEndCommandBuffer( cmd );
    if ( result != VK_SUCCESS ) return done( false, VkErr( "vkEndCommandBuffer", result ) );
    VkSubmitInfo submit {};
    submit.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO;
    submit.commandBufferCount = 1;
    submit.pCommandBuffers = &cmd;
    result = vkQueueSubmit( candidate->queue, 1, &submit, VK_NULL_HANDLE );
    if ( result != VK_SUCCESS ) return done( false, VkErr( "vkQueueSubmit", result ) );
    result = vkQueueWaitIdle( candidate->queue );
    if ( result != VK_SUCCESS ) return done( false, VkErr( "vkQueueWaitIdle", result ) );
    void *mapped = nullptr;
    result = vkMapMemory( device, img->stagingMemory, 0, img->stagingSize, 0, &mapped );
    if ( result != VK_SUCCESS ) return done( false, VkErr( "vkMapMemory", result ) );
    pixelsOut.assign( (const char *)mapped, (size_t)img->stagingSize );
    vkUnmapMemory( device, img->stagingMemory );
    return done( true, "" );
}

} // namespace snowfall_vr
