cmake_minimum_required(VERSION 3.22)
project(housebot_native_room_graph LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 20)
find_package(hydra REQUIRED)
find_package(OpenCV REQUIRED COMPONENTS core imgproc)
add_executable(housebot_native_room_graph run.cpp)
target_link_libraries(housebot_native_room_graph PRIVATE hydra::hydra opencv_core)

add_executable(housebot_native_room_import_tsdf import_tsdf.cpp)
target_link_libraries(housebot_native_room_import_tsdf PRIVATE hydra::hydra opencv_core)

add_executable(housebot_native_depth_room depth_only.cpp)
target_link_libraries(housebot_native_depth_room PRIVATE hydra::hydra opencv_core opencv_imgproc)
