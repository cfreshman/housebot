cmake_minimum_required(VERSION 3.16)
project(housebot_native_octomap LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 14)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(S "${CMAKE_CURRENT_SOURCE_DIR}/../octomap-official/octomap")
# Exact official static library source lists, no source modifications or geometry implementations.
add_library(octomap_native STATIC
 "${S}/src/AbstractOcTree.cpp" "${S}/src/AbstractOccupancyOcTree.cpp" "${S}/src/Pointcloud.cpp"
 "${S}/src/ScanGraph.cpp" "${S}/src/CountingOcTree.cpp" "${S}/src/OcTree.cpp"
 "${S}/src/OcTreeNode.cpp" "${S}/src/OcTreeStamped.cpp" "${S}/src/ColorOcTree.cpp"
 "${S}/src/math/Vector3.cpp" "${S}/src/math/Quaternion.cpp" "${S}/src/math/Pose6D.cpp")
target_include_directories(octomap_native PUBLIC "${S}/include")
if(MSVC)
 target_compile_definitions(octomap_native PUBLIC NOMINMAX _USE_MATH_DEFINES)
endif()
foreach(target IN ITEMS native_octomap native_octomap_export native_octomap_query)
 add_executable(${target} "${target}.cpp")
 target_link_libraries(${target} PRIVATE octomap_native)
endforeach()
