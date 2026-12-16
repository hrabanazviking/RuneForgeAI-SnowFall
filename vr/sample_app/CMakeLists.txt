# SnowFall VR sample application build (SF-054).
#
# Builds snowfall_vr_sample_app against the vendored OpenVR API
# headers (../driver/third_party/openvr, Valve BSD licence) and
# SteamVR's shipped libopenvr_api.so, plus system EGL/OpenGL (Mesa
# surfaceless rendering). STEAMVR_HOME must point at a SteamVR
# install; the Python pack passes it from config / discovery.
cmake_minimum_required(VERSION 3.16)
project(snowfall_vr_sample_app CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Release)
endif()

set(OPENVR_INCLUDE_DIR ${CMAKE_CURRENT_SOURCE_DIR}/../driver/third_party/openvr)

find_library(EGL_LIBRARY NAMES EGL REQUIRED)
find_library(GL_LIBRARY NAMES GL REQUIRED)

if(DEFINED STEAMVR_HOME AND EXISTS "${STEAMVR_HOME}/bin/linux64/libopenvr_api.so")
    add_executable(snowfall_vr_sample_app sample_app.cpp)
    target_include_directories(snowfall_vr_sample_app PRIVATE ${OPENVR_INCLUDE_DIR})
    target_link_libraries(snowfall_vr_sample_app PRIVATE
        "${STEAMVR_HOME}/bin/linux64/libopenvr_api.so"
        ${EGL_LIBRARY} ${GL_LIBRARY} pthread dl)
    set_target_properties(snowfall_vr_sample_app PROPERTIES
        RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/bin
        BUILD_RPATH "${STEAMVR_HOME}/bin/linux64"
        INSTALL_RPATH "${STEAMVR_HOME}/bin/linux64")
else()
    message(FATAL_ERROR "STEAMVR_HOME with bin/linux64/libopenvr_api.so is required to build the sample app")
endif()
