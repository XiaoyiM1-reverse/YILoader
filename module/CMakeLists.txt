add_library(yl_module STATIC module_loader.c)
target_include_directories(yl_module PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(yl_module PUBLIC BetterM1::ELF yl_capacity)
target_link_libraries(yl_monitor PUBLIC yl_module)
