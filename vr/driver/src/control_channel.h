// SnowFall VR driver control channel (SF-050).
//
// A Unix-domain stream socket owned by the driver inside vrserver.
// SnowFall's Python pack connects and sends newline-delimited JSON
// pose commands; the driver serves the latest pose per device to
// SteamVR. Protocol (one JSON object per line):
//   {"cmd":"set_pose","device":"hmd"|"left"|"right",
//    "position":[x,y,z],"rotation":[w,x,y,z]}
//   {"cmd":"ping"}
//   {"cmd":"get_pose","device":"hmd"|"left"|"right"}   (SF-051)
//   {"cmd":"get_telemetry"}                              (SF-051)
// Replies are one JSON object per line: {"ok":true,...} or
// {"ok":false,"error":"..."}. Original code; the socket path comes
// from the driver's own vrsettings (never a network address).
#pragma once

#include <array>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <map>
#include <mutex>
#include <string>
#include <vector>
#include <thread>

namespace snowfall_vr
{

struct PoseState
{
    bool valid = false;
    std::array<double, 3> position { 0.0, 0.0, 0.0 };
    std::array<double, 4> rotation { 1.0, 0.0, 0.0, 0.0 }; // w, x, y, z
};

// SF-052: one hand's driven input state. Booleans are the click
// sources; scalars are trigger value + thumbstick axes. The channel
// owns the COMMANDED state; ControllerDriver pushes changes into
// SteamVR input components, and get_input reads this state back -
// the read-back surface for commanded-vs-observed verification.
struct InputState
{
    std::map<std::string, bool> bools;
    std::map<std::string, double> scalars;
    uint64_t updates = 0;
};

class ControlChannel
{
public:
    ControlChannel();
    ~ControlChannel();

    // Starts listening on the given unix socket path. Returns false if
    // the socket could not be created (the driver then serves its
    // built-in default poses).
    bool Start( const std::string &socketPath, const std::string &profileName );
    void Stop();

    PoseState GetPose( const std::string &device ) const;
    bool HasPose( const std::string &device ) const;

    // SF-051 telemetry: the device drivers call NotePoseServe() on
    // every GetPose they serve to SteamVR; get_telemetry reports the
    // count and the channel uptime. Honest counting only: a serve is
    // counted when a driver actually serves a pose, never estimated.
    // SF-052 input state (per hand; device "left"/"right" only).
    void SetBoolInput( const std::string &device, const std::string &path, bool value );
    void SetScalarInput( const std::string &device, const std::string &path, double value );
    InputState GetInput( const std::string &device ) const;
    // Release = every bool false, every scalar centred/zero. Returns
    // the paths that were non-neutral (the release list).
    std::vector<std::string> ReleaseInputs( const std::string &device );

    void NotePoseServe() { m_poseServes.fetch_add( 1, std::memory_order_relaxed ); }
    uint64_t PoseServes() const { return m_poseServes.load( std::memory_order_relaxed ); }
    double UptimeSeconds() const;
    double StartedMonoSeconds() const;

private:
    void ListenLoop();
    void HandleClient( int clientFd );
    std::string HandleLine( const std::string &line );
    void SetPose( const std::string &device, const PoseState &pose );

    std::string m_socketPath;
    std::string m_profileName;
    int m_listenFd = -1;
    bool m_attached = false; // SF-054: a live channel elsewhere owns the socket; this instance listens not at all
    std::atomic<bool> m_running { false };
    std::thread m_thread;
    mutable std::mutex m_mutex;
    PoseState m_hmd;
    std::atomic<uint64_t> m_poseServes { 0 };
    std::chrono::steady_clock::time_point m_startedAt {};
    bool m_started = false;
    PoseState m_left;
    PoseState m_right;
    InputState m_leftInput;
    InputState m_rightInput;
};

} // namespace snowfall_vr
