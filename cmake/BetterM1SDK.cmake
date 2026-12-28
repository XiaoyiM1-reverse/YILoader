include(FetchContent)

FetchContent_Declare(betterm1_sdk
  GIT_REPOSITORY https://github.com/XiaoyiM1-reverse/BetterM1-SDK.git
  GIT_TAG a073f5209d2d273f85fec649be5f595809429285)
FetchContent_MakeAvailable(betterm1_sdk)

if(NOT TARGET BetterM1::BSP)
  message(FATAL_ERROR "BetterM1 SDK at ${betterm1_sdk_SOURCE_DIR} does not export BetterM1::BSP")
endif()
file(REAL_PATH "${betterm1_sdk_SOURCE_DIR}" _yl_sdk_source)
file(WRITE "${CMAKE_BINARY_DIR}/sdk-source.txt" "${_yl_sdk_source}\n")
message(STATUS "BetterM1 SDK: ${_yl_sdk_source}")
unset(_yl_sdk_source)
