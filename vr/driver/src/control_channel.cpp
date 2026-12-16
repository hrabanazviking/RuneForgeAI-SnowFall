// SnowFall VR driver control channel implementation (SF-050).
// See control_channel.h for the protocol. The JSON handling here is a
// small purpose-built extractor for our own fixed schema (two array
// fields and two string fields); it is not a general JSON parser and
// rejects anything outside that schema.
#include "control_channel.h"

#include <cerrno>
#include <cstdio>
#include <cmath>
#include <cstring>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

namespace snowfall_vr
{
namespace
{

// Finds "key" followed by a string value in a flat JSON object.
bool ExtractString( const std::string &text, const char *key, std::string &out )
{
    std::string needle = std::string( "\"" ) + key + "\"";
    size_t pos = text.find( needle );
    if ( pos == std::string::npos ) return false;
    pos = text.find( ':', pos + needle.size() );
    if ( pos == std::string::npos ) return false;
    pos = text.find( '"', pos );
    if ( pos == std::string::npos ) return false;
    size_t end = text.find( '"', pos + 1 );
    if ( end == std::string::npos ) return false;
    out = text.substr( pos + 1, end - pos - 1 );
    return true;
}

// Finds "key" followed by a numeric array of exactly N doubles.
template <size_t N>
bool ExtractArray( const std::string &text, const char *key, std::array<double, N> &out )
{
    std::string needle = std::string( "\"" ) + key + "\"";
    size_t pos = text.find( needle );
    if ( pos == std::string::npos ) return false;
    pos = text.find( '[', pos + needle.size() );
    if ( pos == std::string::npos ) return false;
    size_t end = text.find( ']', pos );
    if ( end == std::string::npos ) return false;
    std::string body = text.substr( pos + 1, end - pos - 1 );
    size_t cursor = 0;
    for ( size_t i = 0; i < N; ++i )
    {
        size_t comma = ( i + 1 < N ) ? body.find( ',', cursor ) : body.size();
        if ( comma == std::string::npos ) return false;
        std::string token = body.substr( cursor, comma - cursor );
        try
        {
            size_t used = 0;
            double value = std::stod( token, &used );
            if ( used == 0 || !std::isfinite( value ) ) return false;
            out[ i ] = value;
        }
        catch ( ... )
        {
            return false;
        }
        cursor = comma + 1;
    }
    return true;
}

// Finds "key" followed by a number (for scalar input values).
bool ExtractNumber( const std::string &text, const char *key, double &out )
{
    std::string needle = std::string( "\"" ) + key + "\"";
    size_t pos = text.find( needle );
    if ( pos == std::string::npos ) return false;
    pos = text.find( ':', pos + needle.size() );
    if ( pos == std::string::npos ) return false;
    try { size_t used = 0; double v = std::stod( text.substr( pos + 1 ), &used ); if ( used == 0 || !std::isfinite( v ) ) return false; out = v; return true; }
    catch ( ... ) { return false; }
}

// Finds "key" followed by true/false or a number (bool input values).
bool ExtractBoolValue( const std::string &text, const char *key, bool &out )
{
    std::string needle = std::string( "\"" ) + key + "\"";
    size_t pos = text.find( needle );
    if ( pos == std::string::npos ) return false;
    pos = text.find( ':', pos + needle.size() );
    if ( pos == std::string::npos ) return false;
    std::string rest = text.substr( pos + 1 );
    size_t b = rest.find_first_not_of( " \t" );
    if ( b == std::string::npos ) return false;
    rest = rest.substr( b );
    if ( rest.rfind( "true", 0 ) == 0 ) { out = true; return true; }
    if ( rest.rfind( "false", 0 ) == 0 ) { out = false; return true; }
    double v = 0.0; if ( ExtractNumber( text, key, v ) ) { out = ( v != 0.0 ); return true; }
    return false;
}

std::string JsonEscapePath( const std::string &path ) { return path; } // paths are fixed /input/... tokens

} // namespace

ControlChannel::ControlChannel() = default;
ControlChannel::~ControlChannel() { Stop(); }

bool ControlChannel::Start( const std::string &socketPath, const std::string &profileName )
{
    m_socketPath = socketPath;
    m_profileName = profileName;
    if ( m_socketPath.empty() || m_socketPath.size() >= 100 ) return false;

    // SF-054 guard: a second process loading this driver (the
    // compositor, for the virtual display) must not unlink and steal
    // the live channel from the process that owns it. If a live
    // listener already answers on the socket, run detached: no
    // listener, no unlink, poses stay with the owning process.
    {
        int probe = ::socket( AF_UNIX, SOCK_STREAM, 0 );
        if ( probe >= 0 )
        {
            sockaddr_un addr {};
            addr.sun_family = AF_UNIX;
            std::strncpy( addr.sun_path, m_socketPath.c_str(), sizeof( addr.sun_path ) - 1 );
            if ( ::connect( probe, reinterpret_cast<sockaddr *>( &addr ), sizeof( addr ) ) == 0 )
            {
                ::close( probe );
                m_attached = true;
                return true;
            }
            ::close( probe );
        }
    }

    m_listenFd = ::socket( AF_UNIX, SOCK_STREAM, 0 );
    if ( m_listenFd < 0 ) return false;

    ::unlink( m_socketPath.c_str() ); // stale socket from a crashed run
    sockaddr_un addr {};
    addr.sun_family = AF_UNIX;
    std::strncpy( addr.sun_path, m_socketPath.c_str(), sizeof( addr.sun_path ) - 1 );
    if ( ::bind( m_listenFd, reinterpret_cast<sockaddr *>( &addr ), sizeof( addr ) ) != 0 )
    {
        ::close( m_listenFd );
        m_listenFd = -1;
        return false;
    }
    if ( ::listen( m_listenFd, 4 ) != 0 )
    {
        ::close( m_listenFd );
        m_listenFd = -1;
        ::unlink( m_socketPath.c_str() );
        return false;
    }
    m_startedAt = std::chrono::steady_clock::now();
    m_started = true;
    m_running = true;
    m_thread = std::thread( &ControlChannel::ListenLoop, this );
    return true;
}

void ControlChannel::Stop()
{
    if ( !m_running.exchange( false ) ) return;
    if ( m_listenFd >= 0 )
    {
        ::shutdown( m_listenFd, SHUT_RDWR );
        ::close( m_listenFd );
        m_listenFd = -1;
    }
    if ( m_thread.joinable() ) m_thread.join();
    if ( !m_socketPath.empty() ) ::unlink( m_socketPath.c_str() );
}

void ControlChannel::ListenLoop()
{
    while ( m_running )
    {
        int client = ::accept( m_listenFd, nullptr, nullptr );
        if ( client < 0 )
        {
            if ( m_running ) continue;
            break;
        }
        HandleClient( client );
        ::close( client );
    }
}

void ControlChannel::HandleClient( int clientFd )
{
    std::string buffer;
    char chunk[ 2048 ];
    while ( m_running )
    {
        ssize_t n = ::recv( clientFd, chunk, sizeof( chunk ), 0 );
        if ( n <= 0 ) break;
        buffer.append( chunk, static_cast<size_t>( n ) );
        size_t nl;
        while ( ( nl = buffer.find( '\n' ) ) != std::string::npos )
        {
            std::string line = buffer.substr( 0, nl );
            buffer.erase( 0, nl + 1 );
            if ( line.empty() ) continue;
            std::string reply = HandleLine( line ) + "\n";
            ::send( clientFd, reply.data(), reply.size(), 0 );
        }
        if ( buffer.size() > 65536 ) break; // a line must fit; refuse floods
    }
}

std::string ControlChannel::HandleLine( const std::string &line )
{
    std::string cmd;
    if ( !ExtractString( line, "cmd", cmd ) ) return "{\"ok\":false,\"error\":\"missing cmd\"}";
    if ( cmd == "ping" )
    {
        return "{\"ok\":true,\"reply\":\"pong\",\"profile\":\"" + m_profileName + "\"}";
    }
    if ( cmd == "get_pose" )
    {
        std::string device;
        if ( !ExtractString( line, "device", device ) )
            return "{\"ok\":false,\"error\":\"missing device\"}";
        if ( device != "hmd" && device != "left" && device != "right" )
            return "{\"ok\":false,\"error\":\"unknown device\"}";
        PoseState pose = GetPose( device );
        char buf[ 512 ];
        std::snprintf( buf, sizeof( buf ),
            "{\"ok\":true,\"device\":\"%s\",\"valid\":%s,"
            "\"position\":[%.17g,%.17g,%.17g],\"rotation\":[%.17g,%.17g,%.17g,%.17g]}",
            device.c_str(), pose.valid ? "true" : "false",
            pose.position[ 0 ], pose.position[ 1 ], pose.position[ 2 ],
            pose.rotation[ 0 ], pose.rotation[ 1 ], pose.rotation[ 2 ], pose.rotation[ 3 ] );
        return std::string( buf );
    }
    if ( cmd == "get_telemetry" )
    {
        char buf[ 256 ];
        std::snprintf( buf, sizeof( buf ),
            "{\"ok\":true,\"pose_serves\":%llu,\"pose_requests\":%llu,"
            "\"uptime_s\":%.6f,\"started_mono_s\":%.6f}",
            static_cast<unsigned long long>( PoseServes() ),
            static_cast<unsigned long long>( PoseServes() ),
            UptimeSeconds(), StartedMonoSeconds() );
        return std::string( buf );
    }
    if ( cmd == "set_pose" )
    {
        std::string device;
        PoseState pose;
        if ( !ExtractString( line, "device", device ) )
            return "{\"ok\":false,\"error\":\"missing device\"}";
        if ( device != "hmd" && device != "left" && device != "right" )
            return "{\"ok\":false,\"error\":\"unknown device\"}";
        if ( !ExtractArray<3>( line, "position", pose.position ) )
            return "{\"ok\":false,\"error\":\"bad position\"}";
        if ( !ExtractArray<4>( line, "rotation", pose.rotation ) )
            return "{\"ok\":false,\"error\":\"bad rotation\"}";
        double norm = 0.0;
        for ( double v : pose.rotation ) norm += v * v;
        norm = std::sqrt( norm );
        if ( norm < 1e-9 ) return "{\"ok\":false,\"error\":\"zero quaternion\"}";
        for ( double &v : pose.rotation ) v /= norm;
        pose.valid = true;
        SetPose( device, pose );
        return "{\"ok\":true}";
    }
    if ( cmd == "set_input" )
    {
        std::string device, path, kind;
        if ( !ExtractString( line, "device", device ) ) return "{\"ok\":false,\"error\":\"missing device\"}";
        if ( device != "left" && device != "right" ) return "{\"ok\":false,\"error\":\"unknown device\"}";
        if ( !ExtractString( line, "path", path ) ) return "{\"ok\":false,\"error\":\"missing path\"}";
        if ( path.rfind( "/input/", 0 ) != 0 ) return "{\"ok\":false,\"error\":\"bad path\"}";
        if ( !ExtractString( line, "kind", kind ) ) return "{\"ok\":false,\"error\":\"missing kind\"}";
        if ( kind == "bool" )
        {
            bool v = false; if ( !ExtractBoolValue( line, "value", v ) ) return "{\"ok\":false,\"error\":\"bad bool value\"}";
            SetBoolInput( device, path, v ); return "{\"ok\":true}";
        }
        if ( kind == "scalar" )
        {
            double v = 0.0; if ( !ExtractNumber( line, "value", v ) ) return "{\"ok\":false,\"error\":\"bad scalar value\"}";
            double lo = 0.0, hi = 0.0;
            if ( path == "/input/trigger/value" ) { lo = 0.0; hi = 1.0; }
            else if ( path == "/input/thumbstick/x" || path == "/input/thumbstick/y" ) { lo = -1.0; hi = 1.0; }
            else return "{\"ok\":false,\"error\":\"unknown scalar path\"}";
            if ( !std::isfinite( v ) || v < lo || v > hi ) return "{\"ok\":false,\"error\":\"scalar out of range, refused not clamped\"}";
            SetScalarInput( device, path, v ); return "{\"ok\":true}";
        }
        return "{\"ok\":false,\"error\":\"unknown kind\"}";
    }
    if ( cmd == "get_input" )
    {
        std::string device;
        if ( !ExtractString( line, "device", device ) ) return "{\"ok\":false,\"error\":\"missing device\"}";
        if ( device != "left" && device != "right" ) return "{\"ok\":false,\"error\":\"unknown device\"}";
        InputState st = GetInput( device );
        std::string out = "{\"ok\":true,\"device\":\"" + device + "\",\"updates\":" + std::to_string( st.updates ) + ",\"bools\":{";
        bool first = true;
        for ( auto &kv : st.bools ) { if ( !first ) out += ","; first = false; out += "\"" + kv.first + "\":" + ( kv.second ? "true" : "false" ); }
        out += "},\"scalars\":{"; first = true; char nb[ 64 ];
        for ( auto &kv : st.scalars ) { if ( !first ) out += ","; first = false; std::snprintf( nb, sizeof( nb ), "%.17g", kv.second ); out += "\"" + kv.first + "\":" + nb; }
        out += "}}"; return out;
    }
    if ( cmd == "release_inputs" )
    {
        std::string device;
        if ( !ExtractString( line, "device", device ) ) return "{\"ok\":false,\"error\":\"missing device\"}";
        std::vector<std::string> released;
        if ( device == "all" ) { auto a = ReleaseInputs( "left" ); auto b = ReleaseInputs( "right" ); released.insert( released.end(), a.begin(), a.end() ); released.insert( released.end(), b.begin(), b.end() ); }
        else if ( device == "left" || device == "right" ) released = ReleaseInputs( device );
        else return "{\"ok\":false,\"error\":\"unknown device\"}";
        std::string out = "{\"ok\":true,\"released\":["; bool first = true;
        for ( auto &r : released ) { if ( !first ) out += ","; first = false; out += "\"" + r + "\""; }
        out += "]}"; return out;
    }
    return "{\"ok\":false,\"error\":\"unknown cmd\"}";
}

void ControlChannel::SetBoolInput( const std::string &device, const std::string &path, bool value )
{ std::lock_guard<std::mutex> lock( m_mutex ); InputState &st = ( device == "left" ) ? m_leftInput : m_rightInput; st.bools[ path ] = value; st.updates++; }
void ControlChannel::SetScalarInput( const std::string &device, const std::string &path, double value )
{ std::lock_guard<std::mutex> lock( m_mutex ); InputState &st = ( device == "left" ) ? m_leftInput : m_rightInput; st.scalars[ path ] = value; st.updates++; }
InputState ControlChannel::GetInput( const std::string &device ) const
{ std::lock_guard<std::mutex> lock( m_mutex ); return ( device == "left" ) ? m_leftInput : m_rightInput; }
std::vector<std::string> ControlChannel::ReleaseInputs( const std::string &device )
{
    std::lock_guard<std::mutex> lock( m_mutex ); InputState &st = ( device == "left" ) ? m_leftInput : m_rightInput;
    std::vector<std::string> released;
    for ( auto &kv : st.bools ) if ( kv.second ) { released.push_back( device + ":" + kv.first ); kv.second = false; st.updates++; }
    for ( auto &kv : st.scalars ) if ( kv.second != 0.0 ) { released.push_back( device + ":" + kv.first ); kv.second = 0.0; st.updates++; }
    return released;
}

void ControlChannel::SetPose( const std::string &device, const PoseState &pose )
{
    std::lock_guard<std::mutex> lock( m_mutex );
    if ( device == "hmd" ) m_hmd = pose;
    else if ( device == "left" ) m_left = pose;
    else if ( device == "right" ) m_right = pose;
}

PoseState ControlChannel::GetPose( const std::string &device ) const
{
    std::lock_guard<std::mutex> lock( m_mutex );
    if ( device == "left" ) return m_left;
    if ( device == "right" ) return m_right;
    return m_hmd;
}

bool ControlChannel::HasPose( const std::string &device ) const
{
    return GetPose( device ).valid;
}

double ControlChannel::UptimeSeconds() const
{
    if ( !m_started ) return 0.0;
    return std::chrono::duration<double>( std::chrono::steady_clock::now() - m_startedAt ).count();
}

double ControlChannel::StartedMonoSeconds() const
{
    if ( !m_started ) return 0.0;
    return std::chrono::duration<double>( m_startedAt.time_since_epoch() ).count();
}

} // namespace snowfall_vr
