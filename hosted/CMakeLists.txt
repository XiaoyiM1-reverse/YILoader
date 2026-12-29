if(NOT CMAKE_CROSSCOMPILING OR NOT CMAKE_C_COMPILER MATCHES "arm-none-eabi" OR
   NOT TARGET BetterM1::FatFs OR NOT TARGET yl_module)
  message(FATAL_ERROR "The HOSTED model needs the GNU ARM toolchain, SDK FatFs and yl_module")
endif()

add_executable(yl_hosted_model hosted.c invoke.S)
target_compile_features(yl_hosted_model PRIVATE c_std_11)
target_compile_options(yl_hosted_model PRIVATE -Wall -Wextra -Werror -Os
  -ffunction-sections -fdata-sections -fstack-usage)
target_link_libraries(yl_hosted_model PRIVATE yl_module BetterM1::FatFs BetterM1::Log c gcc)
set(linker_script "${CMAKE_CURRENT_SOURCE_DIR}/hosted_model.ld")
target_link_options(yl_hosted_model PRIVATE -nostdlib "-T${linker_script}"
  -Wl,--gc-sections,--build-id=none)
set_target_properties(yl_hosted_model PROPERTIES SUFFIX ".elf" LINK_DEPENDS "${linker_script}")
