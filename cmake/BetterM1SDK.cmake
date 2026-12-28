include(FetchContent)

FetchContent_Declare(betterm1_sdk
  GIT_REPOSITORY https://github.com/XiaoyiM1-reverse/BetterM1-SDK.git
  GIT_TAG 68df1caac0ac01f357f135e8baceaa3ebc77164c)
FetchContent_MakeAvailable(betterm1_sdk)

if(NOT TARGET BetterM1::BSP)
  message(FATAL_ERROR "BetterM1 SDK at ${betterm1_sdk_SOURCE_DIR} does not export BetterM1::BSP")
endif()
file(REAL_PATH "${betterm1_sdk_SOURCE_DIR}" _yl_sdk_source)
file(WRITE "${CMAKE_BINARY_DIR}/sdk-source.txt" "${_yl_sdk_source}\n")
message(STATUS "BetterM1 SDK: ${_yl_sdk_source}")
unset(_yl_sdk_source)
