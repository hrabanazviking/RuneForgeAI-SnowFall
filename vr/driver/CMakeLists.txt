# SnowFall VR driver + probe build (SF-050).
#
# Builds libdriver_snowfall_vr.so against the vendored OpenVR API
# headers (third_party/openvr, Valve BSD licence) and the snowfall VR
# probe against SteamVR's shipped libopenvr_api.so. STEAMVR_HOME must
# point at a SteamVR install (the Python pack passes it from config /
# discovery); the driver itself has no SteamVR link dependency.
cmake_minimum_required(VERSION 3.16)
project(snowfall_vr CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Release)
endif()

set(OPENVR_INCLUDE_DIR ${CMAKE_CURRENT_SOURCE_DIR}/third_party/openvr)

add_library(driver_snowfall_vr SHARED
    src/driver_main.cpp
    src/provider.cpp
    src/hmd_driver.cpp
    src/controller_driver.cpp
    src/driver_settings.cpp
    src/control_channel.cpp
    src/frame_tap.cpp
    src/vk_tap.cpp
)
target_include_directories(driver_snowfall_vr PRIVATE ${OPENVR_INCLUDE_DIR} src)
target_link_libraries(driver_snowfall_vr PRIVATE pthread vulkan)
set_target_properties(driver_snowfall_vr PROPERTIES
    OUTPUT_NAME "driver_snowfall_vr"
    PREFIX ""
    LIBRARY_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/lib)

if(DEFINED STEAMVR_HOME AND EXISTS "${STEAMVR_HOME}/bin/linux64/libopenvr_api.so")
    add_executable(snowfall_vr_probe ${CMAKE_CURRENT_SOURCE_DIR}/../probe/probe.cpp)
    target_include_directories(snowfall_vr_probe PRIVATE ${OPENVR_INCLUDE_DIR})
    target_link_libraries(snowfall_vr_probe PRIVATE
        "${STEAMVR_HOME}/bin/linux64/libopenvr_api.so" pthread dl)
    set_target_properties(snowfall_vr_probe PROPERTIES
        RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/bin
        BUILD_RPATH "${STEAMVR_HOME}/bin/linux64"
        INSTALL_RPATH "${STEAMVR_HOME}/bin/linux64")
endif()

# SF-054 proof application: renders a known scene (see ../scene_app).
if(DEFINED STEAMVR_HOME AND EXISTS "${STEAMVR_HOME}/bin/linux64/libopenvr_api.so")
    add_executable(snowfall_vr_scene_app ${CMAKE_CURRENT_SOURCE_DIR}/../scene_app/scene_app.cpp)
    target_include_directories(snowfall_vr_scene_app PRIVATE ${OPENVR_INCLUDE_DIR})
    target_link_libraries(snowfall_vr_scene_app PRIVATE
        "${STEAMVR_HOME}/bin/linux64/libopenvr_api.so" vulkan pthread dl)
    set_target_properties(snowfall_vr_scene_app PROPERTIES
        RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/bin
        BUILD_RPATH "${STEAMVR_HOME}/bin/linux64"
        INSTALL_RPATH "${STEAMVR_HOME}/bin/linux64")
endif()

# SF-051 test application: submits known frames (see ../testapp).
if(DEFINED STEAMVR_HOME AND EXISTS "${STEAMVR_HOME}/bin/linux64/libopenvr_api.so")
    add_executable(snowfall_vr_testapp ${CMAKE_CURRENT_SOURCE_DIR}/../testapp/test_app.cpp)
    target_include_directories(snowfall_vr_testapp PRIVATE ${OPENVR_INCLUDE_DIR})
    target_link_libraries(snowfall_vr_testapp PRIVATE
        "${STEAMVR_HOME}/bin/linux64/libopenvr_api.so" vulkan pthread dl)
    set_target_properties(snowfall_vr_testapp PROPERTIES
        RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/bin
        BUILD_RPATH "${STEAMVR_HOME}/bin/linux64"
        INSTALL_RPATH "${STEAMVR_HOME}/bin/linux64")
endif()
