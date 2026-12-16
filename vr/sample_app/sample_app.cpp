// SnowFall VR sample application (SF-054).
//
// A minimal ORIGINAL OpenVR scene application, written against
// Valve's published API: it renders a simple world - one fixed
// landmark quad and one moving quad - into per-eye OpenGL textures
// and submits them to the SteamVR compositor, frame by frame,
// exactly as a real VR application does. Every frame it appends a
// ground-truth record (the HMD pose it rendered from, the objects
// it drew, their colours and positions, the compositor frame index)
// to a JSONL log: the external truth the SF-054 landmark experiment
// grades perception against. The application itself has no pixel
// tap: perception reads the frames where the compositor hands them
// to the display - SnowFall's driver (SF-054 frame tap).
//
// The --swap-frame option supports the C-240 falsifier case: at
// that frame the two objects exchange colours while keeping their
// ids in the ground-truth log. An observer tracking by the id alone
// would certify the wrong object; an observer tracking the object's
// properties sees the change.
//
// Usage: snowfall_vr_sample_app [--frames N] [--log PATH]
//        [--swap-frame N] [--mover 0|1]
#include "openvr.h"

#include <EGL/egl.h>
#include <EGL/eglext.h>
#define GL_GLEXT_PROTOTYPES 1
#include <GL/gl.h>
#include <GL/glext.h>

#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <string>

namespace
{

struct Mat4 { float m[ 16 ]; }; // column-major

Mat4 Identity()
{
    Mat4 r {};
    r.m[ 0 ] = r.m[ 5 ] = r.m[ 10 ] = r.m[ 15 ] = 1.0f;
    return r;
}

Mat4 Multiply( const Mat4 &a, const Mat4 &b ) // a * b (apply b first)
{
    Mat4 r {};
    for ( int col = 0; col < 4; ++col )
        for ( int row = 0; row < 4; ++row )
        {
            float sum = 0.0f;
            for ( int k = 0; k < 4; ++k ) sum += a.m[ k * 4 + row ] * b.m[ col * 4 + k ];
            r.m[ col * 4 + row ] = sum;
        }
    return r;
}

Mat4 From34( const vr::HmdMatrix34_t &s )
{
    Mat4 r = Identity();
    for ( int row = 0; row < 3; ++row )
        for ( int col = 0; col < 4; ++col ) r.m[ col * 4 + row ] = s.m[ row ][ col ];
    return r;
}

Mat4 From44( const vr::HmdMatrix44_t &s )
{
    Mat4 r {};
    for ( int row = 0; row < 4; ++row )
        for ( int col = 0; col < 4; ++col ) r.m[ col * 4 + row ] = s.m[ row ][ col ];
    return r;
}

Mat4 RigidInverse( const Mat4 &a ) // inverse of a rotation+translation matrix
{
    Mat4 r = Identity();
    for ( int row = 0; row < 3; ++row )
        for ( int col = 0; col < 3; ++col ) r.m[ col * 4 + row ] = a.m[ row * 4 + col ];
    const float tx = a.m[ 12 ], ty = a.m[ 13 ], tz = a.m[ 14 ];
    r.m[ 12 ] = -( r.m[ 0 ] * tx + r.m[ 4 ] * ty + r.m[ 8 ] * tz );
    r.m[ 13 ] = -( r.m[ 1 ] * tx + r.m[ 5 ] * ty + r.m[ 9 ] * tz );
    r.m[ 14 ] = -( r.m[ 2 ] * tx + r.m[ 6 ] * ty + r.m[ 10 ] * tz );
    return r;
}

Mat4 TranslateScale( float cx, float cy, float cz, float sx, float sy )
{
    Mat4 r = Identity();
    r.m[ 0 ] = sx;
    r.m[ 5 ] = sy;
    r.m[ 12 ] = cx;
    r.m[ 13 ] = cy;
    r.m[ 14 ] = cz;
    return r;
}

void QuatFromMat34( const vr::HmdMatrix34_t &s, double q[ 4 ] ) // w, x, y, z
{
    const double r00 = s.m[ 0 ][ 0 ], r01 = s.m[ 0 ][ 1 ], r02 = s.m[ 0 ][ 2 ];
    const double r10 = s.m[ 1 ][ 0 ], r11 = s.m[ 1 ][ 1 ], r12 = s.m[ 1 ][ 2 ];
    const double r20 = s.m[ 2 ][ 0 ], r21 = s.m[ 2 ][ 1 ], r22 = s.m[ 2 ][ 2 ];
    const double trace = r00 + r11 + r22;
    if ( trace > 0.0 )
    {
        const double t = std::sqrt( trace + 1.0 ) * 2.0;
        q[ 0 ] = 0.25 * t; q[ 1 ] = ( r21 - r12 ) / t; q[ 2 ] = ( r02 - r20 ) / t; q[ 3 ] = ( r10 - r01 ) / t;
    }
    else if ( r00 > r11 && r00 > r22 )
    {
        const double t = std::sqrt( 1.0 + r00 - r11 - r22 ) * 2.0;
        q[ 0 ] = ( r21 - r12 ) / t; q[ 1 ] = 0.25 * t; q[ 2 ] = ( r01 + r10 ) / t; q[ 3 ] = ( r02 + r20 ) / t;
    }
    else if ( r11 > r22 )
    {
        const double t = std::sqrt( 1.0 + r11 - r00 - r22 ) * 2.0;
        q[ 0 ] = ( r02 - r20 ) / t; q[ 1 ] = ( r01 + r10 ) / t; q[ 2 ] = 0.25 * t; q[ 3 ] = ( r12 + r21 ) / t;
    }
    else
    {
        const double t = std::sqrt( 1.0 + r22 - r00 - r11 ) * 2.0;
        q[ 0 ] = ( r10 - r01 ) / t; q[ 1 ] = ( r02 + r20 ) / t; q[ 2 ] = ( r12 + r21 ) / t; q[ 3 ] = 0.25 * t;
    }
}

GLuint CompileShader( GLenum type, const char *source )
{
    GLuint shader = glCreateShader( type );
    glShaderSource( shader, 1, &source, nullptr );
    glCompileShader( shader );
    GLint ok = 0;
    glGetShaderiv( shader, GL_COMPILE_STATUS, &ok );
    if ( !ok )
    {
        char log[ 1024 ] = {};
        glGetShaderInfoLog( shader, sizeof( log ), nullptr, log );
        std::fprintf( stderr, "shader compile failed: %s\n", log );
        return 0;
    }
    return shader;
}

struct EyeTarget
{
    GLuint fbo = 0;
    GLuint tex = 0;
    GLuint depth = 0;
    uint32_t width = 0;
    uint32_t height = 0;
};

bool MakeEyeTarget( EyeTarget &eye, uint32_t width, uint32_t height )
{
    eye.width = width;
    eye.height = height;
    glGenTextures( 1, &eye.tex );
    glBindTexture( GL_TEXTURE_2D, eye.tex );
    glTexImage2D( GL_TEXTURE_2D, 0, GL_RGBA8, static_cast<GLsizei>( width ), static_cast<GLsizei>( height ), 0, GL_RGBA, GL_UNSIGNED_BYTE, nullptr );
    glTexParameteri( GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR );
    glTexParameteri( GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR );
    glGenRenderbuffers( 1, &eye.depth );
    glBindRenderbuffer( GL_RENDERBUFFER, eye.depth );
    glRenderbufferStorage( GL_RENDERBUFFER, GL_DEPTH_COMPONENT24, static_cast<GLsizei>( width ), static_cast<GLsizei>( height ) );
    glGenFramebuffers( 1, &eye.fbo );
    glBindFramebuffer( GL_FRAMEBUFFER, eye.fbo );
    glFramebufferTexture2D( GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, eye.tex, 0 );
    glFramebufferRenderbuffer( GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, eye.depth );
    const bool complete = glCheckFramebufferStatus( GL_FRAMEBUFFER ) == GL_FRAMEBUFFER_COMPLETE;
    glBindFramebuffer( GL_FRAMEBUFFER, 0 );
    return complete;
}

} // namespace

int main( int argc, char **argv )
{
    int framesWanted = 900;
    int swapFrame = -1;
    int moverOn = 1;
    std::string logPath = "sample_app_log.jsonl";
    for ( int i = 1; i < argc; ++i )
    {
        std::string arg = argv[ i ];
        auto next = [&]( const char *name ) -> std::string {
            if ( i + 1 >= argc ) { std::fprintf( stderr, "missing value for %s\n", name ); std::exit( 64 ); }
            return argv[ ++i ];
        };
        if ( arg == "--frames" ) framesWanted = std::stoi( next( "--frames" ) );
        else if ( arg == "--swap-frame" ) swapFrame = std::stoi( next( "--swap-frame" ) );
        else if ( arg == "--mover" ) moverOn = std::stoi( next( "--mover" ) );
        else if ( arg == "--log" ) logPath = next( "--log" );
        else { std::fprintf( stderr, "unknown argument %s\n", arg.c_str() ); return 64; }
    }

    EGLDisplay display = eglGetDisplay( EGL_DEFAULT_DISPLAY );
    if ( display == EGL_NO_DISPLAY || !eglInitialize( display, nullptr, nullptr ) )
    {
        std::fprintf( stderr, "EGL initialisation failed\n" );
        return 3;
    }
    eglBindAPI( EGL_OPENGL_API );
    const EGLint configAttrs[] = { EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_BIT,
                                   EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8,
                                   EGL_DEPTH_SIZE, 24, EGL_NONE };
    EGLConfig config = nullptr;
    EGLint configCount = 0;
    if ( !eglChooseConfig( display, configAttrs, &config, 1, &configCount ) || configCount < 1 )
    {
        std::fprintf( stderr, "EGL config selection failed\n" );
        return 3;
    }
    const EGLint contextAttrs[] = { EGL_CONTEXT_MAJOR_VERSION, 3, EGL_CONTEXT_MINOR_VERSION, 3,
                                    EGL_CONTEXT_OPENGL_PROFILE_MASK, EGL_CONTEXT_OPENGL_CORE_PROFILE_BIT, EGL_NONE };
    EGLContext context = eglCreateContext( display, config, EGL_NO_CONTEXT, contextAttrs );
    if ( context == EGL_NO_CONTEXT )
    {
        std::fprintf( stderr, "EGL context creation failed\n" );
        return 3;
    }
    EGLSurface surface = EGL_NO_SURFACE;
    if ( !eglMakeCurrent( display, EGL_NO_SURFACE, EGL_NO_SURFACE, context ) )
    {
        const EGLint pbufferAttrs[] = { EGL_WIDTH, 16, EGL_HEIGHT, 16, EGL_NONE };
        surface = eglCreatePbufferSurface( display, config, pbufferAttrs );
        if ( surface == EGL_NO_SURFACE || !eglMakeCurrent( display, surface, surface, context ) )
        {
            std::fprintf( stderr, "EGL make-current failed\n" );
            return 3;
        }
    }
    std::fprintf( stderr, "GL renderer: %s\n", reinterpret_cast<const char *>( glGetString( GL_RENDERER ) ) );

    vr::EVRInitError initError = vr::VRInitError_None;
    vr::IVRSystem *system = vr::VR_Init( &initError, vr::VRApplication_Scene );
    if ( initError != vr::VRInitError_None || !system )
    {
        std::fprintf( stderr, "VR_Init failed: %s\n", vr::VR_GetVRInitErrorAsEnglishDescription( initError ) );
        return 2;
    }
    if ( !vr::VRCompositor() )
    {
        std::fprintf( stderr, "no compositor interface\n" );
        vr::VR_Shutdown();
        return 2;
    }
    uint32_t renderWidth = 0, renderHeight = 0;
    system->GetRecommendedRenderTargetSize( &renderWidth, &renderHeight );
    EyeTarget eyes[ 2 ];
    if ( !MakeEyeTarget( eyes[ 0 ], renderWidth, renderHeight ) || !MakeEyeTarget( eyes[ 1 ], renderWidth, renderHeight ) )
    {
        std::fprintf( stderr, "eye render target creation failed\n" );
        vr::VR_Shutdown();
        return 3;
    }

    const char *vertexSource =
        "#version 330 core\nlayout(location=0) in vec3 p;\nuniform mat4 mvp;\n"
        "void main(){ gl_Position = mvp * vec4(p, 1.0); }\n";
    const char *fragmentSource =
        "#version 330 core\nuniform vec4 tint;\nout vec4 outColor;\n"
        "void main(){ outColor = tint; }\n";
    GLuint vsh = CompileShader( GL_VERTEX_SHADER, vertexSource );
    GLuint fsh = CompileShader( GL_FRAGMENT_SHADER, fragmentSource );
    GLuint program = glCreateProgram();
    glAttachShader( program, vsh );
    glAttachShader( program, fsh );
    glLinkProgram( program );
    GLint linked = 0;
    glGetProgramiv( program, GL_LINK_STATUS, &linked );
    if ( !linked )
    {
        std::fprintf( stderr, "shader link failed\n" );
        vr::VR_Shutdown();
        return 3;
    }
    const GLint mvpLocation = glGetUniformLocation( program, "mvp" );
    const GLint tintLocation = glGetUniformLocation( program, "tint" );
    const float quadVerts[] = { -0.5f, -0.5f, 0.0f, 0.5f, -0.5f, 0.0f, 0.5f, 0.5f, 0.0f,
                                -0.5f, -0.5f, 0.0f, 0.5f, 0.5f, 0.0f, -0.5f, 0.5f, 0.0f };
    GLuint vao = 0, vbo = 0;
    glGenVertexArrays( 1, &vao );
    glBindVertexArray( vao );
    glGenBuffers( 1, &vbo );
    glBindBuffer( GL_ARRAY_BUFFER, vbo );
    glBufferData( GL_ARRAY_BUFFER, sizeof( quadVerts ), quadVerts, GL_STATIC_DRAW );
    glEnableVertexAttribArray( 0 );
    glVertexAttribPointer( 0, 3, GL_FLOAT, GL_FALSE, 3 * sizeof( float ), nullptr );

    std::ofstream log( logPath, std::ios::trunc );
    if ( !log )
    {
        std::fprintf( stderr, "cannot open log %s\n", logPath.c_str() );
        vr::VR_Shutdown();
        return 64;
    }
    log << "{\"event\":\"start\",\"render_width\":" << renderWidth << ",\"render_height\":" << renderHeight
        << ",\"swap_frame\":" << swapFrame << ",\"mover\":" << moverOn << "}\n";
    log.flush();

    const auto started = std::chrono::steady_clock::now();
    int submitFailures = 0;
    for ( int frame = 0; frame < framesWanted; ++frame )
    {
        vr::TrackedDevicePose_t poses[ vr::k_unMaxTrackedDeviceCount ];
        vr::VRCompositor()->WaitGetPoses( poses, vr::k_unMaxTrackedDeviceCount, nullptr, 0 );
        const double t = std::chrono::duration<double>( std::chrono::steady_clock::now() - started ).count();
        const bool swapped = swapFrame >= 0 && frame >= swapFrame;
        const vr::TrackedDevicePose_t &hmdPose = poses[ vr::k_unTrackedDeviceIndex_Hmd ];
        const bool hmdValid = hmdPose.bPoseIsValid;
        const Mat4 headPose = hmdValid ? From34( hmdPose.mDeviceToAbsoluteTracking ) : Identity();
        double quat[ 4 ] = { 1.0, 0.0, 0.0, 0.0 };
        if ( hmdValid ) QuatFromMat34( hmdPose.mDeviceToAbsoluteTracking, quat );

        const double landmarkColor[ 3 ] = { 0.0, swapped ? 0.0 : 1.0, swapped ? 1.0 : 0.0 };
        const double moverColor[ 3 ] = { swapped ? 0.0 : 1.0, swapped ? 1.0 : 0.0, 0.0 };
        const double moverX = moverOn ? 1.8 * std::sin( 0.9 * t ) : 10.0;
        const double landmarkCenter[ 3 ] = { 0.0, 1.6, -6.0 };
        const double moverCenter[ 3 ] = { moverX, 1.6, -5.0 };

        int submitErrors[ 2 ] = { 0, 0 };
        for ( int eyeIndex = 0; eyeIndex < 2; ++eyeIndex )
        {
            const vr::EVREye eye = eyeIndex == 0 ? vr::Eye_Left : vr::Eye_Right;
            const Mat4 projection = From44( system->GetProjectionMatrix( eye, 0.1f, 100.0f ) );
            const Mat4 eyeToHead = From34( system->GetEyeToHeadTransform( eye ) );
            const Mat4 viewProj = Multiply( projection, Multiply( RigidInverse( eyeToHead ), RigidInverse( headPose ) ) );
            EyeTarget &target = eyes[ eyeIndex ];
            glBindFramebuffer( GL_FRAMEBUFFER, target.fbo );
            glViewport( 0, 0, static_cast<GLsizei>( target.width ), static_cast<GLsizei>( target.height ) );
            glClearColor( 0.05f, 0.05f, 0.09f, 1.0f );
            glClear( GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT );
            glEnable( GL_DEPTH_TEST );
            glUseProgram( program );
            glBindVertexArray( vao );
            auto drawQuad = [&]( const Mat4 &model, const double color[ 3 ] ) {
                const Mat4 mvp = Multiply( viewProj, model );
                glUniformMatrix4fv( mvpLocation, 1, GL_FALSE, mvp.m );
                glUniform4f( tintLocation, static_cast<float>( color[ 0 ] ), static_cast<float>( color[ 1 ] ),
                             static_cast<float>( color[ 2 ] ), 1.0f );
                glDrawArrays( GL_TRIANGLES, 0, 6 );
            };
            drawQuad( TranslateScale( landmarkCenter[ 0 ], landmarkCenter[ 1 ], landmarkCenter[ 2 ], 4.0f, 3.0f ), landmarkColor );
            if ( moverOn ) drawQuad( TranslateScale( moverCenter[ 0 ], moverCenter[ 1 ], moverCenter[ 2 ], 1.0f, 1.0f ), moverColor );
            glBindFramebuffer( GL_FRAMEBUFFER, 0 );
            vr::Texture_t texture {};
            texture.handle = reinterpret_cast<void *>( static_cast<uintptr_t>( target.tex ) );
            texture.eType = vr::TextureType_OpenGL;
            texture.eColorSpace = vr::ColorSpace_Auto;
            vr::VRTextureBounds_t bounds {};
            bounds.uMin = 0.0f; bounds.vMin = 0.0f; bounds.uMax = 1.0f; bounds.vMax = 1.0f;
            submitErrors[ eyeIndex ] = static_cast<int>( vr::VRCompositor()->Submit( eye, &texture, &bounds, vr::Submit_Default ) );
            if ( submitErrors[ eyeIndex ] != 0 ) ++submitFailures;
        }
        vr::VRCompositor()->PostPresentHandoff();
        vr::Compositor_FrameTiming timing {};
        timing.m_nSize = sizeof( timing );
        long long compositorIndex = -1;
        if ( vr::VRCompositor()->GetFrameTiming( &timing, 0 ) ) compositorIndex = static_cast<long long>( timing.m_nFrameIndex );
        char line[ 1024 ];
        std::snprintf( line, sizeof( line ),
                       "{\"frame\":%d,\"t\":%.4f,\"hmd_valid\":%s,\"hmd_pos\":[%.4f,%.4f,%.4f],\"hmd_rot\":[%.5f,%.5f,%.5f,%.5f],"
                       "\"compositor_frame_index\":%lld,\"swapped\":%s,"
                       "\"objects\":[{\"id\":\"landmark\",\"color\":[%.1f,%.1f,%.1f],\"center\":[%.3f,%.3f,%.3f],\"size\":[4.0,3.0]},"
                       "{\"id\":\"mover\",\"color\":[%.1f,%.1f,%.1f],\"center\":[%.3f,%.3f,%.3f],\"size\":[1.0,1.0]}],"
                       "\"submit_errors\":[%d,%d]}",
                       frame, t, hmdValid ? "true" : "false",
                       headPose.m[ 12 ], headPose.m[ 13 ], headPose.m[ 14 ], quat[ 0 ], quat[ 1 ], quat[ 2 ], quat[ 3 ],
                       compositorIndex, swapped ? "true" : "false",
                       landmarkColor[ 0 ], landmarkColor[ 1 ], landmarkColor[ 2 ], landmarkCenter[ 0 ], landmarkCenter[ 1 ], landmarkCenter[ 2 ],
                       moverColor[ 0 ], moverColor[ 1 ], moverColor[ 2 ], moverCenter[ 0 ], moverCenter[ 1 ], moverCenter[ 2 ],
                       submitErrors[ 0 ], submitErrors[ 1 ] );
        log << line << "\n";
        log.flush();
    }
    log << "{\"event\":\"end\",\"frames\":" << framesWanted << ",\"submit_failures\":" << submitFailures << "}\n";
    log.flush();
    vr::VR_Shutdown();
    std::printf( "{\"frames\":%d,\"submit_failures\":%d}\n", framesWanted, submitFailures );
    return 0;
}
