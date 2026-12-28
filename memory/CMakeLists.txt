find_package(Python3 3.8 REQUIRED COMPONENTS Interpreter)
add_test(NAME offline_layout COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/test_layout.py")
