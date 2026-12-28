cmake_minimum_required(VERSION 3.21)
project(YILoader LANGUAGES C ASM)

set(CMAKE_EXECUTABLE_SUFFIX ".elf")
set(YILOADER_EXPERIMENT "" CACHE STRING "Build one ARM experiment: lab1 or b619")
set_property(CACHE YILOADER_EXPERIMENT PROPERTY STRINGS "" lab1 b619)

if(NOT CMAKE_C_COMPILER MATCHES "arm-none-eabi")
  message(FATAL_ERROR "Use the ARM toolchain file: cmake -S . -B out/arm -DCMAKE_TOOLCHAIN_FILE=cmake/arm-none-eabi.cmake -DYILOADER_EXPERIMENT=lab1")
endif()

if(YILOADER_EXPERIMENT STREQUAL "")
  return()
endif()
find_package(Python3 3.10 REQUIRED COMPONENTS Interpreter)

set(YL_FLAGS -mcpu=arm926ej-s -marm -mfloat-abi=soft -mno-unaligned-access
    -Wall -Wextra -Werror -ffreestanding -fno-builtin -fno-stack-protector
    -fno-pic -fno-pie -fno-common)

function(yl_experiment experiment)
  set(name yl_${experiment})
  add_executable(${name} ${ARGN})
  set(out_dir ${CMAKE_BINARY_DIR}/experiments/${experiment})
  target_compile_options(${name} PRIVATE ${YL_FLAGS} -Os)
  target_link_options(${name} PRIVATE -nostdlib -Wl,--build-id=none
      -Wl,--no-warn-rwx-segments -T${CMAKE_SOURCE_DIR}/linker/boot02_r0.ld)
  set_target_properties(${name} PROPERTIES
      RUNTIME_OUTPUT_DIRECTORY ${out_dir}
      LINK_DEPENDS ${CMAKE_SOURCE_DIR}/linker/boot02_r0.ld)
  add_custom_command(TARGET ${name} POST_BUILD
      COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE:${name}> ${out_dir}/${name}.body.bin
      COMMAND ${Python3_EXECUTABLE} ${CMAKE_SOURCE_DIR}/tools/check_experiment_elf.py
              --experiment ${experiment} --elf $<TARGET_FILE:${name}>
              --body ${out_dir}/${name}.body.bin
      BYPRODUCTS ${out_dir}/${name}.body.bin
      VERBATIM)
endfunction()

if(YILOADER_EXPERIMENT STREQUAL "lab1")
  set(expected ${CMAKE_BINARY_DIR}/experiments/lab1/expected.inc)
  set(main_elf ${CMAKE_BINARY_DIR}/experiments/lab1/main.elf)
  set(main_bin ${CMAKE_BINARY_DIR}/experiments/lab1/main.bin)
  add_custom_command(OUTPUT ${expected}
      COMMAND ${CMAKE_COMMAND} -E make_directory ${CMAKE_BINARY_DIR}/experiments/lab1
      COMMAND ${CMAKE_C_COMPILER} -mcpu=arm926ej-s -marm -mfloat-abi=soft -Os
              -Wall -Wextra -Werror -ffreestanding -fno-builtin -nostdlib
              -Wl,-Ttext=0,-e,lab_main ${CMAKE_SOURCE_DIR}/src/lab_main.c -o ${main_elf}
      COMMAND ${CMAKE_OBJCOPY} -O binary ${main_elf} ${main_bin}
      COMMAND "${Python3_EXECUTABLE}" ${CMAKE_SOURCE_DIR}/tools/make_lab1_vector.py ${main_bin} ${expected}
      DEPENDS tools/make_lab1_vector.py src/lab_main.c
      BYPRODUCTS ${main_elf} ${main_bin}
      VERBATIM)
  set_source_files_properties(${expected} PROPERTIES GENERATED TRUE)
  yl_experiment(lab1 src/boot02_entry.S src/lab_loader.c ${expected})
  target_include_directories(yl_lab1 PRIVATE ${CMAKE_BINARY_DIR}/experiments/lab1)
elseif(YILOADER_EXPERIMENT STREQUAL "b619")
  if(NOT EXISTS ${CMAKE_SOURCE_DIR}/BetterM1-SDK/bsp/timer/m1_timer.c)
    message(FATAL_ERROR "Initialize the SDK: git submodule update --init --recursive")
  endif()
  yl_experiment(b619 src/boot02_entry.S src/b619_entry.S src/lab2_b619.c
                BetterM1-SDK/bsp/timer/m1_timer.c)
  target_include_directories(yl_b619 PRIVATE
      BetterM1-SDK/bsp/include BetterM1-SDK/bsp/sd/include BetterM1-SDK/core/include)
else()
  message(FATAL_ERROR "Unknown YILOADER_EXPERIMENT: ${YILOADER_EXPERIMENT}")
endif()
