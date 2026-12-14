cmake_minimum_required(VERSION 3.22)
project(circuitbuddy_display LANGUAGES C)

get_filename_component(REPO_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../../../../.." ABSOLUTE)
set(DISPLAY_SOURCE "${REPO_ROOT}/ios/CircuitBuddyDisplay")
add_library(circuitbuddy_display SHARED
    display-jni.c
    "${DISPLAY_SOURCE}/LogicalState.c"
    "${DISPLAY_SOURCE}/LogicalScene.c"
)
target_include_directories(circuitbuddy_display PRIVATE "${DISPLAY_SOURCE}")
target_compile_features(circuitbuddy_display PRIVATE c_std_11)
target_compile_options(circuitbuddy_display PRIVATE -Wall -Wextra)
target_link_libraries(circuitbuddy_display PRIVATE m)
