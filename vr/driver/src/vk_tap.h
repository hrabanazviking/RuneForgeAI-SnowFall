// SnowFall VR Vulkan readback (SF-051).
//
// Recovers pixels from the compositor's shared swap images inside
// the driver process: a shared handle is turned into a dma-buf fd
// through the OpenVR IPC resource manager (RefResource ->
// ReceiveSharedFd), the fd is imported into the driver's own
// Vulkan device as an external image, and a transfer copies it
// into host-visible staging the CPU can read. The creating GPU is
// the compositor's, which the driver cannot know in advance, so
// import is attempted per physical device until one accepts the
// dma-buf. Read-only use: the tap never writes to a swap image.
// Original code against the published Vulkan and OpenVR APIs.
#pragma once

#include <cstdint>
#include <map>
#include <vector>
#include <mutex>
#include <string>

namespace snowfall_vr
{

struct ImportedImage;
struct VkCandidate;

class VkTap
{
public:
    VkTap();
    ~VkTap();

    // Imports (once, cached) and reads back the shared image.
    // On success fills pixelsOut with w*h*4 bytes (RGBA8, tightly
    // packed rows) and returns true.
    bool Readback( uint64_t sharedHandle, uint32_t width, uint32_t height, uint32_t format,
                   std::string &pixelsOut, std::string &errorOut );
    bool Ready() const { return m_winner != nullptr; }

private:
    bool InitInstanceLocked( std::string &errorOut );
    bool InitCandidateLocked( VkCandidate *candidate, std::string &errorOut );
    ImportedImage *ImportLocked( uint64_t handle, uint32_t width, uint32_t height, uint32_t format,
                                 std::string &errorOut );
    ImportedImage *BuildImported( VkCandidate *candidate, int fd, uint32_t handleType,
                                  uint32_t width, uint32_t height, uint32_t format,
                                  std::string &errorOut );
    void DestroyImageLocked( ImportedImage *img );

    std::mutex m_mutex;
    bool m_instanceReady = false;
    std::string m_initError;
    void *m_instance = nullptr; // VkInstance, kept opaque here
    std::vector<VkCandidate *> m_candidates;
    VkCandidate *m_winner = nullptr;
    std::map<uint64_t, ImportedImage *> m_images;
};

} // namespace snowfall_vr
