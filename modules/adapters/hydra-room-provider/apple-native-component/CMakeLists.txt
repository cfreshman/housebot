cmake_minimum_required(VERSION 3.22)
project(housebot_native_hydra_geometry LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_BUILD_TYPE Release)
set(base "" CACHE PATH "Root of the pinned native Hydra and dependency checkouts")
if(NOT IS_DIRECTORY "${base}/hydra")
 message(FATAL_ERROR "Set base to the existing pinned dependency root")
endif()
set(h "${base}/hydra")
find_package(Eigen3 REQUIRED)
find_package(glog REQUIRED)
find_package(OpenCV REQUIRED COMPONENTS core imgproc)
file(GLOB reconst "${h}/src/reconstruction/*.cpp")
file(GLOB places "${h}/src/places/*.cpp")
file(GLOB rooms "${h}/src/rooms/*.cpp")
add_executable(native_depth_room ../depth_only.cpp
  ${reconst} ${places} ${rooms}
  ${h}/src/frontend/gvd_place_extractor.cpp
  ${h}/src/backend/update_rooms_functor.cpp
  ${h}/src/active_window/active_window_output.cpp
  ${h}/src/active_window/volumetric_window.cpp
  ${h}/src/input/camera.cpp
  ${h}/src/input/sensor.cpp
  ${h}/src/input/sensor_extrinsics.cpp
  ${h}/src/input/sensor_utilities.cpp
  ${h}/src/common/global_info.cpp
  ${h}/src/common/config_utilities.cpp
  ${h}/src/common/robot_prefix_config.cpp
  ${h}/src/common/label_remapper.cpp
  ${h}/src/common/semantic_color_map.cpp
  ${h}/src/common/label_space_config.cpp
  ${h}/src/common/shared_dsg_info.cpp
  ${h}/src/utils/timing_utilities.cpp
  ${h}/src/utils/pgmo_glog_sink.cpp
  ${h}/src/utils/csv_reader.cpp
  ${h}/src/utils/display_utilities.cpp
  ${h}/src/utils/nearest_neighbor_utilities.cpp
  ${base}/kimera_pgmo/kimera_pgmo/src/utils/logging.cpp)
target_include_directories(native_depth_room PRIVATE
 ${h}/include ${base}/config_utilities/config_utilities/include ${base}/spatial_hash/include ${base}/spark_dsg/include
 ${base}/kimera_pgmo/kimera_pgmo/include ${base}/native-gtsam-headers/include ${base}/nanoflann/include)
target_compile_options(native_depth_room PRIVATE -ffunction-sections -fdata-sections)
target_link_options(native_depth_room PRIVATE -Wl,-dead_strip)
target_link_libraries(native_depth_room PRIVATE Eigen3::Eigen glog::glog opencv_core opencv_imgproc 
 "${base}/build/config_utilities/config_utilities/libconfig_utilities.dylib"
 "${base}/build/spatial_hash/libspatial_hash.dylib"
 "${base}/build/spark_dsg/libspark_dsg.dylib"
 "${base}/native-gtsam-headers/lib/libgtsam.dylib")

find_package(yaml-cpp REQUIRED)
target_link_libraries(native_depth_room PRIVATE yaml-cpp::yaml-cpp)
target_sources(native_depth_room PRIVATE ${h}/src/utils/disjoint_set.cpp ${h}/src/common/graph_update.cpp ${h}/src/backend/update_functions.cpp ${base}/kimera_pgmo/kimera_pgmo/src/mesh_offset_info.cpp)

