// SnowFall VR frame tap implementation (SF-051). See frame_tap.h.
#include "frame_tap.h"

#include <arpa/inet.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

#include <chrono>
#include <cmath>
#include <cstdarg>
#include <cstdlib>
#include <cstring>

namespace snowfall_vr
{
namespace
{
int64_t NowNs()
{
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
               std::chrono::steady_clock::now().time_since_epoch() )
        .count();
}

// The compositor's SwapTextureSetDesc nFormat arrives as a VkFormat
// value on Linux (observed: 43 = VK_FORMAT_R8G8B8A8_SRGB); Valve's
// Windows documentation describes DXGI_FORMAT values, so map the
// common DXGI colour formats and pass anything else through as-is.
uint32_t ToVkFormat( uint32_t nFormat )
{
    switch ( nFormat )
    {
    case 28: return 37;  // DXGI R8G8B8A8_UNORM -> VK R8G8B8A8_UNORM
    case 87: return 44;  // DXGI B8G8R8A8_UNORM -> VK B8G8R8A8_UNORM
    case 10: return 97;  // DXGI R16G16B16A16_FLOAT -> VK R16G16B16A16_SFLOAT
    default: return nFormat;
    }
}

void MatrixToPose( const vr::HmdMatrix34_t &m, std::array<double, 3> &pos, std::array<double, 4> &rot )
{
    pos = { m.m[ 0 ][ 3 ], m.m[ 1 ][ 3 ], m.m[ 2 ][ 3 ] };
    const double r00 = m.m[ 0 ][ 0 ], r01 = m.m[ 0 ][ 1 ], r02 = m.m[ 0 ][ 2 ];
    const double r10 = m.m[ 1 ][ 0 ], r11 = m.m[ 1 ][ 1 ], r12 = m.m[ 1 ][ 2 ];
    const double r20 = m.m[ 2 ][ 0 ], r21 = m.m[ 2 ][ 1 ], r22 = m.m[ 2 ][ 2 ];
    const double trace = r00 + r11 + r22;
    double w, x, y, z;
    if ( trace > 0.0 )
    {
        const double s = std::sqrt( trace + 1.0 ) * 2.0;
        w = 0.25 * s; x = ( r21 - r12 ) / s; y = ( r02 - r20 ) / s; z = ( r10 - r01 ) / s;
    }
    else if ( r00 > r11 && r00 > r22 )
    {
        const double s = std::sqrt( 1.0 + r00 - r11 - r22 ) * 2.0;
        w = ( r21 - r12 ) / s; x = 0.25 * s; y = ( r01 + r10 ) / s; z = ( r02 + r20 ) / s;
    }
    else if ( r11 > r22 )
    {
        const double s = std::sqrt( 1.0 + r11 - r00 - r22 ) * 2.0;
        w = ( r02 - r20 ) / s; x = ( r01 + r10 ) / s; y = 0.25 * s; z = ( r12 + r21 ) / s;
    }
    else
    {
        const double s = std::sqrt( 1.0 + r22 - r00 - r11 ) * 2.0;
        w = ( r10 - r01 ) / s; x = ( r02 + r20 ) / s; y = ( r12 + r21 ) / s; z = 0.25 * s;
    }
    const double norm = std::sqrt( w * w + x * x + y * y + z * z );
    if ( norm > 1e-12 ) { w /= norm; x /= norm; y /= norm; z /= norm; }
    rot = { w, x, y, z };
}

void DownscaleBox( const std::string &src, uint32_t w, uint32_t h, uint32_t factor,
                   uint32_t &outW, uint32_t &outH, std::string &out )
{
    if ( factor <= 1 ) { outW = w; outH = h; out = src; return; }
    outW = std::max( 1u, w / factor );
    outH = std::max( 1u, h / factor );
    out.assign( (size_t)outW * outH * 4, '\0' );
    for ( uint32_t oy = 0; oy < outH; ++oy )
    {
        const uint32_t y0 = oy * factor, y1 = std::min( y0 + factor, h );
        for ( uint32_t ox = 0; ox < outW; ++ox )
        {
            const uint32_t x0 = ox * factor, x1 = std::min( x0 + factor, w );
            uint32_t sum[ 4 ] = { 0, 0, 0, 0 };
            uint32_t count = 0;
            for ( uint32_t y = y0; y < y1; ++y )
            {
                const uint8_t *row = (const uint8_t *)src.data() + (size_t)y * w * 4;
                for ( uint32_t x = x0; x < x1; ++x )
                {
                    const uint8_t *px = row + (size_t)x * 4;
                    for ( int c = 0; c < 4; ++c ) sum[ c ] += px[ c ];
                    ++count;
                }
            }
            uint8_t *dst = (uint8_t *)out.data() + ( (size_t)oy * outW + ox ) * 4;
            for ( int c = 0; c < 4; ++c ) dst[ c ] = count ? (uint8_t)( sum[ c ] / count ) : 0;
        }
    }
}

std::string Num( double v )
{
    char buf[ 40 ];
    std::snprintf( buf, sizeof( buf ), "%.6f", v );
    return buf;
}
} // namespace

FrameTap::FrameTap()
{
    const char *home = std::getenv( "HOME" );
    std::string dir = std::string( home ? home : "/tmp" ) + "/.local/state/snowfall";
    std::string cmd = "mkdir -p \"" + dir + "\"";
    if ( std::system( cmd.c_str() ) != 0 ) { /* log open below fails silently */ }
    m_log = std::fopen( ( dir + "/vr-frame-tap.log" ).c_str(), "a" );
    Log( "frame tap constructed" );
}

FrameTap::~FrameTap()
{
    Shutdown();
    if ( m_log ) std::fclose( m_log );
}

void FrameTap::Log( const char *fmt, ... )
{
    if ( !m_log ) return;
    std::va_list args;
    va_start( args, fmt );
    std::vfprintf( m_log, fmt, args );
    va_end( args );
    std::fputc( '\n', m_log );
    std::fflush( m_log );
}

void FrameTap::Configure( const DriverSettings &settings, std::function<PoseState()> poseProvider )
{
    m_settings = settings;
    m_poseProvider = std::move( poseProvider );
    m_frameSocketPath = settings.frameSocket;
    if ( m_frameSocketPath.empty() )
    {
        m_frameSocketPath = settings.controlSocket;
        const std::string suffix = "snowfall-vr.sock";
        if ( m_frameSocketPath.size() > suffix.size() &&
             m_frameSocketPath.compare( m_frameSocketPath.size() - suffix.size(), suffix.size(), suffix ) == 0 )
            m_frameSocketPath.replace( m_frameSocketPath.size() - suffix.size(), suffix.size(), "snowfall-vr-frames.sock" );
        else
            m_frameSocketPath += ".frames";
    }
    if ( m_frameSocketPath.empty() ) return;
    m_workerRunning = true;
    m_workerThread = std::thread( &FrameTap::WorkerLoop, this );
    m_channelRunning = true;
    m_channelThread = std::thread( &FrameTap::ChannelLoop, this );
    Log( "frame channel listening at %s (maxEdge=%d rateHz=%.1f)", m_frameSocketPath.c_str(),
         settings.frameMaxEdge, (double)settings.frameRateHz );
}

void FrameTap::Shutdown()
{
    if ( m_workerRunning.exchange( false ) )
    {
        m_jobCv.notify_all();
        if ( m_workerThread.joinable() ) m_workerThread.join();
    }
    if ( m_channelRunning.exchange( false ) )
    {
        if ( m_listenFd >= 0 ) { ::shutdown( m_listenFd, SHUT_RDWR ); ::close( m_listenFd ); m_listenFd = -1; }
        if ( m_channelThread.joinable() ) m_channelThread.join();
        {
            std::lock_guard<std::mutex> lock( m_clientMutex );
            if ( m_clientFd >= 0 ) { ::close( m_clientFd ); m_clientFd = -1; }
        }
        if ( !m_frameSocketPath.empty() ) ::unlink( m_frameSocketPath.c_str() );
    }
}

void FrameTap::ChannelLoop()
{
    ::unlink( m_frameSocketPath.c_str() );
    int fd = ::socket( AF_UNIX, SOCK_STREAM, 0 );
    if ( fd < 0 ) { Log( "frame channel: socket() failed" ); return; }
    sockaddr_un addr {};
    addr.sun_family = AF_UNIX;
    std::strncpy( addr.sun_path, m_frameSocketPath.c_str(), sizeof( addr.sun_path ) - 1 );
    if ( ::bind( fd, (sockaddr *)&addr, sizeof( addr ) ) != 0 || ::listen( fd, 2 ) != 0 )
    {
        Log( "frame channel: bind/listen failed at %s", m_frameSocketPath.c_str() );
        ::close( fd );
        return;
    }
    m_listenFd = fd;
    while ( m_channelRunning )
    {
        fd_set readSet;
        FD_ZERO( &readSet );
        FD_SET( fd, &readSet );
        timeval tv { 0, 200000 };
        if ( ::select( fd + 1, &readSet, nullptr, nullptr, &tv ) <= 0 ) continue;
        int client = ::accept( fd, nullptr, nullptr );
        if ( client < 0 ) continue;
        std::lock_guard<std::mutex> lock( m_clientMutex );
        if ( m_clientFd >= 0 ) ::close( m_clientFd );
        m_clientFd = client;
        Log( "frame channel: client connected" );
    }
}

bool FrameTap::SendLine( const std::string &line )
{
    std::lock_guard<std::mutex> lock( m_clientMutex );
    if ( m_clientFd < 0 ) return false;
    const char *p = line.data();
    size_t left = line.size();
    while ( left > 0 )
    {
        ssize_t sent = ::send( m_clientFd, p, left, MSG_NOSIGNAL );
        if ( sent <= 0 ) { ::close( m_clientFd ); m_clientFd = -1; return false; }
        p += sent; left -= (size_t)sent;
    }
    return true;
}

bool FrameTap::SendFrame( const std::string &header, const std::string &payload )
{
    std::lock_guard<std::mutex> lock( m_clientMutex );
    if ( m_clientFd < 0 ) return false;
    auto writeAll = [ this ]( const char *p, size_t left ) {
        while ( left > 0 )
        {
            ssize_t sent = ::send( m_clientFd, p, left, MSG_NOSIGNAL );
            if ( sent <= 0 ) { ::close( m_clientFd ); m_clientFd = -1; return false; }
            p += sent; left -= (size_t)sent;
        }
        return true;
    };
    return writeAll( header.data(), header.size() ) && writeAll( payload.data(), payload.size() );
}

std::string FrameTap::PoseJson( const std::array<double, 3> &pos, const std::array<double, 4> &rot ) const
{
    return "{\"position\":[" + Num( pos[ 0 ] ) + "," + Num( pos[ 1 ] ) + "," + Num( pos[ 2 ] ) +
           "],\"rotation\":[" + Num( rot[ 0 ] ) + "," + Num( rot[ 1 ] ) + "," + Num( rot[ 2 ] ) + "," +
           Num( rot[ 3 ] ) + "]}";
}

void FrameTap::CreateSwapTextureSet( uint32_t pid, const vr::IVRDriverDirectModeComponent::SwapTextureSetDesc_t *desc,
                                     vr::IVRDriverDirectModeComponent::SwapTextureSet_t *out )
{
    std::lock_guard<std::mutex> lock( m_mutex );
    SwapSet set;
    set.width = desc->nWidth;
    set.height = desc->nHeight;
    set.format = desc->nFormat;
    bool shared = false;
    vr::IVRIPCResourceManagerClient *manager = nullptr;
    try { manager = vr::VRIPCResourceManager(); } catch ( ... ) { manager = nullptr; }
    Log( "CreateSwapTextureSet pid=%u %ux%u format=%u samples=%u manager=%p",
         pid, desc->nWidth, desc->nHeight, desc->nFormat, desc->nSampleCount, (void *)manager );
    if ( manager )
    {
        shared = true;
        for ( int i = 0; i < 3; ++i )
        {
            vr::SharedTextureHandle_t handle = 0;
            bool ok = manager->NewSharedVulkanImage( ToVkFormat( desc->nFormat ), desc->nWidth, desc->nHeight,
                                                     true, true, false, false, false, 1, 1, 0, 0, &handle );
            if ( !ok || handle == 0 )
            {
                Log( "  NewSharedVulkanImage[%d] FAILED (vkformat=%u)", i, ToVkFormat( desc->nFormat ) );
                shared = false;
                break;
            }
            set.handles[ i ] = handle;
        }
    }
    if ( !shared )
    {
        static uint64_t fakeCounter = 0;
        for ( int i = 0; i < 3; ++i )
            set.handles[ i ] = 0x5F51000000000000ULL | ( ++fakeCounter );
        Log( "  falling back to placeholder handles" );
    }
    set.shared = shared;
    out->rSharedTextureHandles[ 0 ] = set.handles[ 0 ];
    out->rSharedTextureHandles[ 1 ] = set.handles[ 1 ];
    out->rSharedTextureHandles[ 2 ] = set.handles[ 2 ];
    out->unTextureFlags = 0;
    m_sets[ set.handles[ 0 ] ] = set;
}

void FrameTap::DestroySwapTextureSet( vr::SharedTextureHandle_t handle )
{
    std::lock_guard<std::mutex> lock( m_mutex );
    for ( auto it = m_sets.begin(); it != m_sets.end(); ++it )
    {
        bool member = false;
        for ( auto h : it->second.handles ) member = member || ( h == handle && handle != 0 );
        if ( !member ) continue;
        if ( it->second.shared )
        {
            if ( auto *manager = vr::VRIPCResourceManager() )
                for ( auto h : it->second.handles ) manager->UnrefResource( h );
        }
        m_sets.erase( it );
        return;
    }
}

void FrameTap::DestroyAllSwapTextureSets( uint32_t pid )
{
    Log( "DestroyAllSwapTextureSets pid=%u", pid );
}

void FrameTap::GetNextSwapTextureSetIndex( vr::SharedTextureHandle_t handles[ 2 ], uint32_t ( *indices )[ 2 ] )
{
    std::lock_guard<std::mutex> lock( m_mutex );
    for ( int eye = 0; eye < 2; ++eye )
    {
        SwapSet *found = nullptr;
        for ( auto &entry : m_sets )
            for ( auto h : entry.second.handles )
                if ( h == handles[ eye ] && handles[ eye ] != 0 ) found = &entry.second;
        uint32_t index = found ? found->nextIndex : 0;
        ( *indices )[ eye ] = index;
        if ( found ) found->nextIndex = ( found->nextIndex + 1 ) % 3;
    }
}

void FrameTap::SubmitLayer( const vr::IVRDriverDirectModeComponent::SubmitLayerPerEye_t ( &perEye )[ 2 ] )
{
    const int64_t tSubmit = NowNs();
    std::lock_guard<std::mutex> lock( m_mutex );
    ++m_stats.submitted;
    const bool haveClient = [ this ] {
        std::lock_guard<std::mutex> clientLock( m_clientMutex );
        return m_clientFd >= 0;
    }();
    const int64_t minIntervalNs = m_settings.frameRateHz > 0.0f
        ? (int64_t)( 1e9 / (double)m_settings.frameRateHz ) : 0;
    for ( int eye = 0; eye < 2; ++eye )
    {
        const int64_t tStageStart = NowNs();
        const auto &layer = perEye[ eye ];
        if ( layer.hTexture == 0 ) continue;
        SwapSet *set = nullptr;
        for ( auto &entry : m_sets )
            for ( auto h : entry.second.handles )
                if ( h == layer.hTexture ) set = &entry.second;
        if ( !set || !set->shared ) continue;
        if ( !haveClient ) { ++m_stats.droppedNoClient; continue; }
        if ( minIntervalNs > 0 && m_lastEnqueueNs[ eye ] != 0 && tSubmit - m_lastEnqueueNs[ eye ] < minIntervalNs )
        { ++m_stats.droppedRate; continue; }
        TapJob job;
        job.eye = eye;
        job.handle = (uint64_t)layer.hTexture;
        job.width = set->width;
        job.height = set->height;
        job.format = ToVkFormat( set->format );
        job.tSubmitNs = tSubmit;
        MatrixToPose( layer.mHmdPose, job.obsPos, job.obsRot );
        job.driverPose = m_poseProvider ? m_poseProvider() : PoseState {};
        job.submitStageUs = (uint64_t)( ( NowNs() - tStageStart ) / 1000 );
        m_stats.submitStageTotalUs += job.submitStageUs;
        m_stats.submitStageMaxUs = std::max( m_stats.submitStageMaxUs, job.submitStageUs );
        {
            std::lock_guard<std::mutex> jobLock( m_jobMutex );
            // Bounded queue: the freshest frames are the valuable
            // ones; an overrun drops the OLDEST job and counts it.
            while ( m_jobs.size() >= 8 )
            { m_jobs.pop_front(); ++m_stats.droppedQueue; }
            m_jobs.push_back( std::move( job ) );
        }
        m_jobCv.notify_one();
        m_lastEnqueueNs[ eye ] = tSubmit;
    }
    if ( m_stats.submitted <= 3 || m_stats.submitted % 90 == 0 )
        Log( "SubmitLayer #%llu fwd=%llu dropRate=%llu dropNoClient=%llu dropQueue=%llu rbFail=%llu",
             (unsigned long long)m_stats.submitted, (unsigned long long)m_stats.forwarded,
             (unsigned long long)m_stats.droppedRate, (unsigned long long)m_stats.droppedNoClient,
             (unsigned long long)m_stats.droppedQueue, (unsigned long long)m_stats.readbackFailures );
}

void FrameTap::WorkerLoop()
{
    while ( m_workerRunning )
    {
        TapJob job;
        {
            std::unique_lock<std::mutex> lock( m_jobMutex );
            m_jobCv.wait_for( lock, std::chrono::milliseconds( 100 ),
                              [ this ] { return !m_workerRunning || !m_jobs.empty(); } );
            if ( !m_workerRunning ) break;
            if ( m_jobs.empty() )
            {
                // Heartbeats ride the worker, not Present():
                // the compositor's Present cadence is its own
                // business, but perception's metadata heartbeat
                // must continue while the tap is alive - that is
                // what "alive but unchanged" means on the wire.
                std::lock_guard<std::mutex> statLock( m_mutex );
                MaybeHeartbeat( NowNs() );
                continue;
            }
            // Newest-first: perception wants the freshest frame,
            // and a saturated queue must not turn into latency.
            // Take the newest job; any older queued job for the
            // same eye is stale on arrival - drop and count it.
            job = std::move( m_jobs.back() );
            m_jobs.pop_back();
            for ( auto it = m_jobs.begin(); it != m_jobs.end(); )
            {
                if ( it->eye == job.eye )
                {
                    it = m_jobs.erase( it );
                    std::lock_guard<std::mutex> statLock( m_mutex );
                    ++m_stats.droppedQueue;
                }
                else ++it;
            }
        }
        ProcessJob( job );
        {
            std::lock_guard<std::mutex> statLock( m_mutex );
            MaybeHeartbeat( NowNs() );
        }
    }
}

void FrameTap::ProcessJob( TapJob &job )
{
    // The swap buffer is read here, off the frame loop - but it
    // is triple-buffered and the compositor reuses it, so a
    // single read can catch the buffer mid-rewrite (a torn
    // frame: two frames' content in one image - measured in
    // this battery). The worker therefore reads TWICE and
    // forwards only when both reads agree byte for byte; a
    // disagreement is a torn capture, counted and discarded,
    // never forwarded as perception.
    std::string &pixels = m_workerPixels;
    std::string error;
    const int64_t tReadStart = NowNs();
    bool ok = m_vk.Readback( job.handle, job.width, job.height, job.format, pixels, error );
    if ( ok )
    {
        std::string &again = m_workerPixels2;
        ok = m_vk.Readback( job.handle, job.width, job.height, job.format, again, error );
        if ( ok && ( again.size() != pixels.size() || memcmp( again.data(), pixels.data(), pixels.size() ) != 0 ) )
        {
            std::lock_guard<std::mutex> lock( m_mutex );
            ++m_stats.tornDiscarded;
            return;
        }
    }
    const int64_t tReadDone = NowNs();
    const uint64_t readUs = (uint64_t)( ( tReadDone - tReadStart ) / 1000 );
    {
        std::lock_guard<std::mutex> lock( m_mutex );
        ++m_stats.readbackCalls;
        m_stats.readbackTotalUs += readUs;
        m_stats.readbackMaxUs = std::max( m_stats.readbackMaxUs, readUs );
        if ( !ok )
        {
            ++m_stats.readbackFailures;
            if ( m_stats.readbackFailures <= 5 || m_stats.readbackFailures % 90 == 0 )
                Log( "Readback FAILED eye=%d handle=%llu: %s", job.eye, (unsigned long long)job.handle, error.c_str() );
        }
    }
    if ( !ok ) return;
    const uint32_t maxDim = std::max( job.width, job.height );
    const uint32_t factor = m_settings.frameMaxEdge > 0
        ? std::max( 1u, ( maxDim + (uint32_t)m_settings.frameMaxEdge - 1 ) / (uint32_t)m_settings.frameMaxEdge ) : 1;
    uint32_t outW = 0, outH = 0;
    std::string &small = m_workerSmall;
    DownscaleBox( pixels, job.width, job.height, factor, outW, outH, small );
    const int64_t tCaptured = NowNs();
    const uint64_t downUs = (uint64_t)( ( tCaptured - tReadDone ) / 1000 );
    uint64_t seq;
    {
        std::lock_guard<std::mutex> lock( m_mutex );
        m_stats.downscaleTotalUs += downUs;
        seq = ++m_seq;
    }
    std::string header = "{\"type\":\"frame\",\"seq\":" + std::to_string( seq ) +
        ",\"eye\":\"" + ( job.eye == 0 ? "left" : "right" ) + "\"" +
        ",\"width\":" + std::to_string( outW ) + ",\"height\":" + std::to_string( outH ) +
        ",\"channels\":4,\"format\":\"RGBA8\"" +
        ",\"src_width\":" + std::to_string( job.width ) + ",\"src_height\":" + std::to_string( job.height ) +
        ",\"scale\":" + Num( factor > 0 ? 1.0 / (double)factor : 1.0 ) +
        ",\"t_submit_ns\":" + std::to_string( job.tSubmitNs ) +
        ",\"t_captured_ns\":" + std::to_string( tCaptured ) +
        ",\"readback_us\":" + std::to_string( readUs ) +
        ",\"downscale_us\":" + std::to_string( downUs ) +
        ",\"submit_stage_us\":" + std::to_string( job.submitStageUs ) +
        ",\"observed_pose\":" + PoseJson( job.obsPos, job.obsRot ) +
        ",\"driver_pose\":" + PoseJson( job.driverPose.position, job.driverPose.rotation ) +
        ",\"driver_pose_valid\":" + ( job.driverPose.valid ? "true" : "false" ) +
        ",\"payload_bytes\":" + std::to_string( small.size() ) + "}\n";
    if ( SendFrame( header, small ) )
    {
        std::lock_guard<std::mutex> lock( m_mutex );
        ++m_stats.forwarded;
        m_lastForwardNs[ job.eye ] = job.tSubmitNs;
        // NOTE: forwarding a frame must NOT reset the heartbeat
        // clock. The tap forwards at up to the tap rate even for
        // a held (unchanging) scene - perception-side change
        // gating is what makes that silence - and the metadata
        // heartbeat is the "alive but unchanged" signal. When it
        // was reset here, continuous forwarding starved it
        // entirely (measured in this battery).
    }
}

void FrameTap::MaybeHeartbeat( int64_t nowNs )
{
    if ( nowNs - m_lastHeartbeatNs < 250'000'000 ) return;
    const bool haveClient = [ this ] {
        std::lock_guard<std::mutex> clientLock( m_clientMutex );
        return m_clientFd >= 0;
    }();
    if ( !haveClient ) return;
    m_lastHeartbeatNs = nowNs;
    PoseState driverPose = m_poseProvider ? m_poseProvider() : PoseState {};
    const uint64_t meanUs = m_stats.readbackCalls ? m_stats.readbackTotalUs / m_stats.readbackCalls : 0;
    std::string line = "{\"type\":\"heartbeat\",\"t_ns\":" + std::to_string( nowNs ) +
        ",\"submitted\":" + std::to_string( m_stats.submitted ) +
        ",\"presented\":" + std::to_string( m_stats.presented ) +
        ",\"forwarded\":" + std::to_string( m_stats.forwarded ) +
        ",\"dropped_rate\":" + std::to_string( m_stats.droppedRate ) +
        ",\"dropped_no_client\":" + std::to_string( m_stats.droppedNoClient ) +
        ",\"torn_discarded\":" + std::to_string( m_stats.tornDiscarded ) +
        ",\"readback_calls\":" + std::to_string( m_stats.readbackCalls ) +
        ",\"readback_failures\":" + std::to_string( m_stats.readbackFailures ) +
        ",\"readback_mean_us\":" + std::to_string( meanUs ) +
        ",\"readback_max_us\":" + std::to_string( m_stats.readbackMaxUs ) +
        ",\"driver_pose\":" + PoseJson( driverPose.position, driverPose.rotation ) +
        ",\"driver_pose_valid\":" + ( driverPose.valid ? "true" : "false" ) + "}\n";
    SendLine( line );
}

void FrameTap::Present( vr::SharedTextureHandle_t )
{
    std::lock_guard<std::mutex> lock( m_mutex );
    ++m_stats.presented;
    MaybeHeartbeat( NowNs() );
}

void FrameTap::PostPresent() {}

} // namespace snowfall_vr
