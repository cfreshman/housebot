cmake_minimum_required(VERSION 3.22)
project(housebot_khronos_native_component LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_INTERPROCEDURAL_OPTIMIZATION OFF CACHE BOOL "" FORCE)
set(BUILD_TESTING OFF CACHE BOOL "" FORCE)
set(CONFIG_UTILS_BUILD_DEMOS OFF CACHE BOOL "" FORCE)
set(SPARK_DSG_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(SPARK_DSG_BUILD_ZMQ OFF CACHE BOOL "" FORCE)
find_package(glog REQUIRED)
find_package(Eigen3 REQUIRED)
find_package(OpenCV REQUIRED COMPONENTS core)
find_package(GTSAM REQUIRED)
add_subdirectory(config_utilities/config_utilities)
add_subdirectory(spark_dsg)
add_subdirectory(spatial_hash)
# Only the actual upstream component translation units and their native supporting
# definitions are linked. This is a host build target, not an alternative algorithm.
add_executable(room_change room_change.cpp
 khronos/khronos/src/backend/change_detection/ray_verificator.cpp
 khronos/khronos/src/backend/change_detection/ray_change_detector.cpp
 khronos/khronos/src/backend/change_detection/background/ray_background_change_detector.cpp
 hydra/src/common/global_info.cpp
 hydra/src/common/config_utilities.cpp
 hydra/src/common/robot_prefix_config.cpp
 hydra/src/common/label_remapper.cpp
 hydra/src/common/semantic_color_map.cpp
 hydra/src/common/label_space_config.cpp
 hydra/src/common/shared_dsg_info.cpp
 hydra/src/utils/timing_utilities.cpp
 hydra/src/utils/pgmo_glog_sink.cpp
 hydra/src/utils/csv_reader.cpp
 hydra/src/utils/display_utilities.cpp
 hydra/src/active_window/volumetric_window.cpp
 hydra/src/reconstruction/volumetric_map.cpp
 kimera_pgmo/kimera_pgmo/src/utils/logging.cpp
)
target_include_directories(room_change PRIVATE
 khronos/khronos/include hydra/include kimera_pgmo/kimera_pgmo/include
 
)
target_compile_options(room_change PRIVATE -ffunction-sections -fdata-sections)
if(APPLE)
 target_link_options(room_change PRIVATE -Wl,-dead_strip)
endif()
target_link_libraries(room_change PRIVATE config_utilities spark_dsg spatial_hash glog::glog Eigen3::Eigen opencv_core gtsam)
set_target_properties(room_change PROPERTIES INTERPROCEDURAL_OPTIMIZATION OFF)
if(UNIX AND NOT APPLE)
 target_link_options(room_change PRIVATE -Wl,--gc-sections)
endif()
