cmake_minimum_required(VERSION 3.10)

project(grid_sample_3d_plugin LANGUAGES CXX CUDA)
set(CMAKE_CXX_STANDARD 17)
enable_language(CUDA)
find_package(CUDAToolkit REQUIRED)

if(TensorRT_ROOT)
    message(STATUS "TensorRT_ROOT: ${TensorRT_ROOT}")
    if(NOT TensorRT_INCLUDE_DIR)
        set(TensorRT_INCLUDE_DIR ${TensorRT_ROOT}/include)
    endif()
    if(NOT TensorRT_LIB_DIR)
        set(TensorRT_LIB_DIR ${TensorRT_ROOT}/lib)
    endif()
endif()

file(GLOB SOURCES "./src/*.cpp")
file(GLOB CU_SOURCE "./src/*.cu")

message(STATUS "CUDAToolkit_INCLUDE_DIRS: ${CUDAToolkit_INCLUDE_DIRS}")

add_library(${PROJECT_NAME} SHARED ${SOURCES} ${CU_SOURCE})

target_include_directories(${PROJECT_NAME} PRIVATE "./src" ${CUDAToolkit_INCLUDE_DIRS} ${TensorRT_INCLUDE_DIR})
if(WIN32 AND EXISTS "${TensorRT_LIB_DIR}/nvinfer_10.lib")
    target_link_libraries(${PROJECT_NAME} PRIVATE "${TensorRT_LIB_DIR}/nvinfer_10.lib")
elseif(WIN32 AND EXISTS "${TensorRT_LIB_DIR}/nvinfer.lib")
    target_link_libraries(${PROJECT_NAME} PRIVATE "${TensorRT_LIB_DIR}/nvinfer.lib")
else()
    target_link_libraries(${PROJECT_NAME} PRIVATE nvinfer)
endif()

if(WIN32)
    set_target_properties(${PROJECT_NAME} PROPERTIES CUDA_ARCHITECTURES "86;89;120" WINDOWS_EXPORT_ALL_SYMBOLS ON)
else()
    set_target_properties(${PROJECT_NAME} PROPERTIES CUDA_ARCHITECTURES "70;80;86;89")
endif()

add_subdirectory(test)
enable_testing()
