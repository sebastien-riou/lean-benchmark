# Cerise, RV32Y (CHERI, pure capability), with the Cerise toolchain: its CMake toolchain file,
# $CERISE_LLVM/cerise-toolchain.cmake, sets the compiler and the flags of the core.
if(NOT CERISE_LLVM)
  if(NOT DEFINED ENV{CERISE_LLVM})
    message(FATAL_ERROR "rv32y-cerise: set CERISE_LLVM to the Cerise toolchain (its install prefix or the root of its package)")
  endif()
  set(CERISE_LLVM "$ENV{CERISE_LLVM}")
endif()
include("${CERISE_LLVM}/cerise-toolchain.cmake")
# integer arithmetic that loses a pointer's capability
set(cpu_PARAMS ${cpu_PARAMS} -Wcheri-provenance -Werror=cheri-provenance)
# the extension of the objects in the archive, as the GCC toolchain files have it (the disassembly
# of liblean-benchmark/CMakeLists.txt)
set(CMAKE_AR_O_EXT "obj")
