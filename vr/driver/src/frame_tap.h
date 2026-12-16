// SnowFall VR frame tap (SF-051).
//
// The driver IS the display: with the direct-mode component the
// compositor allocates its render targets through this driver
// (CreateSwapTextureSet), applications render into them, and the
// compositor hands the same shared handles back per layer
// (SubmitLayer) before Present. The tap:
//   - creates the swap images as IPC shared Vulkan images,
//   - on SubmitLayer, only enqueues the submitted eye image
//     (bounded queue, drop-oldest, counted) so the compositor's
//     frame loop is never stalled by the copy; the tap's worker
//     thread reads it back through the Vulkan tap (read-only),
//     TWICE - the swap buffer is triple-buffered and reused, so
//     a single read can catch it mid-rewrite; only two identical
//     reads are forwarded, torn captures are counted and
//     discarded. The worker then downscales and forwards.
//     with the OBSERVED pose (the submit layer's own HMD pose -
//     the tracked pose the runtime served and the application
//     rendered with - never the last commanded value) and with
//     submit/capture timestamps,
//   - forwards frames + periodic metadata heartbeats to SnowFall
//     over a Unix frame socket (path from the driver's settings;
//     never a network address). Rate-limited per eye; frames not
//     forwarded are counted, never silently lost.
// Original code against the published OpenVR driver API (vendored
// headers under ../third_party/openvr).
#pragma once

#include "openvr_driver.h"

#include "control_channel.h"
#include "driver_settings.h"
#include "vk_tap.h"

#include <array>
#include <condition_variable>
#include <deque>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <functional>
#include <map>
#include <mutex>
#include <string>
#include <thread>

namespace snowfall_vr
{

struct SwapSet
{
    uint32_t width = 0;
    uint32_t height = 0;
    uint32_t format = 0;
    std::array<vr::SharedTextureHandle_t, 3> handles { 0, 0, 0 };
    uint32_t nextIndex = 0;
    bool shared = false; // handles are real IPC shared images
};

struct TapStats
{
    uint64_t submitted = 0;
    uint64_t presented = 0;
    uint64_t forwarded = 0;
    uint64_t droppedRate = 0;
    uint64_t droppedNoClient = 0;
    uint64_t readbackCalls = 0;
    uint64_t readbackFailures = 0;
    uint64_t readbackTotalUs = 0;
    uint64_t readbackMaxUs = 0;
    uint64_t downscaleTotalUs = 0;
    uint64_t droppedQueue = 0;
    uint64_t tornDiscarded = 0;
    uint64_t submitStageTotalUs = 0;
    uint64_t submitStageMaxUs = 0;
};

// One eye's submitted layer, queued for the worker thread; the
// worker reads the pixels back (see the tear guard above).
struct TapJob
{
    int eye = 0;
    uint64_t handle = 0;
    uint32_t width = 0;
    uint32_t height = 0;
    uint32_t format = 0;
    int64_t tSubmitNs = 0;
    uint64_t submitStageUs = 0;
    uint64_t readbackUs = 0;
    std::string pixels;
    std::array<double, 3> obsPos {};
    std::array<double, 4> obsRot {};
    PoseState driverPose {};
};

class FrameTap
{
public:
    FrameTap();
    ~FrameTap();

    // Called from HmdDriver::Activate with the loaded settings and
    // a provider for the driver's currently served HMD pose.
    void Configure( const DriverSettings &settings, std::function<PoseState()> poseProvider );
    void Shutdown();

    void CreateSwapTextureSet( uint32_t pid, const vr::IVRDriverDirectModeComponent::SwapTextureSetDesc_t *desc,
                               vr::IVRDriverDirectModeComponent::SwapTextureSet_t *out );
    void DestroySwapTextureSet( vr::SharedTextureHandle_t handle );
    void DestroyAllSwapTextureSets( uint32_t pid );
    void GetNextSwapTextureSetIndex( vr::SharedTextureHandle_t handles[ 2 ], uint32_t ( *indices )[ 2 ] );
    void SubmitLayer( const vr::IVRDriverDirectModeComponent::SubmitLayerPerEye_t ( &perEye )[ 2 ] );
    void Present( vr::SharedTextureHandle_t syncTexture );
    void PostPresent();

private:
    void Log( const char *fmt, ... );
    void ChannelLoop();
    bool SendLine( const std::string &line );
    bool SendFrame( const std::string &header, const std::string &payload );
    void MaybeHeartbeat( int64_t nowNs );
    void WorkerLoop();
    void ProcessJob( TapJob &job );
    std::string PoseJson( const std::array<double, 3> &pos, const std::array<double, 4> &rot ) const;

    std::FILE *m_log = nullptr;
    DriverSettings m_settings;
    std::function<PoseState()> m_poseProvider;
    VkTap m_vk;

    std::mutex m_mutex;
    std::map<vr::SharedTextureHandle_t, SwapSet> m_sets; // keyed by handles[0]
    TapStats m_stats;
    int64_t m_lastForwardNs[ 2 ] = { 0, 0 };
    int64_t m_lastEnqueueNs[ 2 ] = { 0, 0 };

    std::mutex m_jobMutex;
    std::condition_variable m_jobCv;
    std::deque<TapJob> m_jobs;
    // Worker-thread scratch buffers, reused across jobs: a fresh
    // multi-megabyte allocation per frame pays kernel page
    // zeroing every time (measured: it dominated the downscale).
    std::string m_workerPixels;
    std::string m_workerPixels2;
    std::string m_workerSmall;
    std::atomic<bool> m_workerRunning { false };
    std::thread m_workerThread;
    int64_t m_lastHeartbeatNs = 0;
    uint64_t m_seq = 0;

    std::atomic<bool> m_channelRunning { false };
    std::thread m_channelThread;
    int m_listenFd = -1;
    std::mutex m_clientMutex;
    int m_clientFd = -1;
    std::string m_frameSocketPath;
};

} // namespace snowfall_vr
