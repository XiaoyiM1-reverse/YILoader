if(NOT CMAKE_CROSSCOMPILING OR NOT CMAKE_C_COMPILER MATCHES "arm-none-eabi" OR
   NOT TARGET BetterM1::FatFs OR NOT TARGET BetterM1::ELF OR NOT BETTERM1_FATFS_READONLY)
  message(FATAL_ERROR "yl_sd requires GNU ARM, SDK ELF and read-only FatFs")
endif()
find_package(Python3 REQUIRED COMPONENTS Interpreter)
set(loader "${PROJECT_SOURCE_DIR}/loader")
set(trusted "${CMAKE_CURRENT_BINARY_DIR}/yi_trusted.h")
add_custom_command(OUTPUT "${trusted}"
  COMMAND "${Python3_EXECUTABLE}" "${loader}/gen_trusted.py" -o "${trusted}" ${YILOADER_TRUSTED_ELFS}
  DEPENDS "${loader}/gen_trusted.py" ${YILOADER_TRUSTED_ELFS}
  VERBATIM)

# Compile the small SD/ELF subset with the same section and size flags as the
# host, without changing options of SDK targets shared with other builds.
set(sd "${betterm1_sdk_SOURCE_DIR}/bsp/sd")
set(fat "${betterm1_sdk_SOURCE_DIR}/middleware/fatfs")
set(ff "${betterm1_sdk_SOURCE_DIR}/third_party/fatfs/source")
set(elf "${betterm1_sdk_SOURCE_DIR}/middleware/elf")
add_executable(yl_sd boot02_entry.S lab2d_storage.c lab2d_string.c
  ../../hosted/invoke.S ../../transport/sd/loader.c "${loader}/yi_image.c" "${trusted}"
  "${sd}/src/blockdev.c" "${sd}/src/sd_poll.c" "${fat}/diskio.c" "${ff}/ff.c" "${elf}/elf_loader.c")
target_include_directories(yl_sd PRIVATE "${loader}" "${CMAKE_CURRENT_BINARY_DIR}"
  "${betterm1_sdk_SOURCE_DIR}/bsp/include" "${sd}/include" "${fat}/include" "${ff}" "${elf}")
target_compile_definitions(yl_sd PRIVATE LC_RUN_TAG=0x50314101u BETTERM1_FATFS_READONLY=1)
set(cpu -mcpu=arm926ej-s -marm -mfloat-abi=soft)
target_compile_options(yl_sd PRIVATE ${cpu} -mno-unaligned-access -Os -Wall -Wextra -Werror
  -ffreestanding -fno-builtin -fno-common -fno-stack-protector -fno-pic -fno-pie
  -ffunction-sections -fdata-sections -fno-tree-loop-distribute-patterns -fstack-usage)
set(script "${CMAKE_CURRENT_SOURCE_DIR}/loader.ld")
set(pack "${CMAKE_CURRENT_SOURCE_DIR}/pack.py")
set(out "${CMAKE_CURRENT_BINARY_DIR}")
set_target_properties(yl_sd PROPERTIES OUTPUT_NAME YILoader SUFFIX .elf
  C_STANDARD 11 C_EXTENSIONS OFF LINK_DEPENDS "${script};${pack}")
target_link_options(yl_sd PRIVATE ${cpu} -nostdlib -static "-T${script}"
  -Wl,--gc-sections,--build-id=none,--no-undefined,--undefined=__aeabi_uidiv
  "-Wl,-Map,${out}/YILoader.map")
target_link_libraries(yl_sd PRIVATE gcc)
add_custom_command(TARGET yl_sd POST_BUILD
  COMMAND "${CMAKE_OBJCOPY}" -O binary "$<TARGET_FILE:yl_sd>" "${out}/YILoader.bin"
  COMMAND "${Python3_EXECUTABLE}" "${pack}" "$<TARGET_FILE:yl_sd>" "${CMAKE_NM}" "${CMAKE_OBJDUMP}"
  BYPRODUCTS YILoader.map YILoader.bin YILoader.lst M1PLUS.BIN
  WORKING_DIRECTORY "${out}" VERBATIM)
