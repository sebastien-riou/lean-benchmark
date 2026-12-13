# A copy of crypto-benchmark's target/rv32-cerise-nocheri.cmake: the Cerise LLVM toolchain for the core built
# without CHERI, with the integer run time in $CERISE_LLVM/cerise-sysroot-nocheri.
set(CMAKE_SYSTEM_NAME Generic)
set(CMAKE_SYSTEM_PROCESSOR riscv32)

if(NOT CERISE_LLVM)
  if(NOT DEFINED ENV{CERISE_LLVM})
    message(FATAL_ERROR "rv32-cerise-nocheri: set CERISE_LLVM to the Cerise toolchain (its install prefix)")
  endif()
  set(CERISE_LLVM "$ENV{CERISE_LLVM}")
endif()
set(CERISE_LLVM "${CERISE_LLVM}" CACHE PATH "Cerise LLVM toolchain prefix")
set(CERISE_CODE_SIZE 131072 CACHE STRING "Cerise code RAM size in bytes")
set(CERISE_DATA_SIZE 262144 CACHE STRING "Cerise data RAM size in bytes")
set(CERISE_STACK_SIZE 131072 CACHE STRING "Cerise stack size in bytes, a power of 2")
set(CERISE_MARCH rv32imc_zba_zbb_zbkb_zkne_zknd_zknh CACHE STRING "Cerise ISA (-march), the core without CHERI")
list(APPEND CMAKE_TRY_COMPILE_PLATFORM_VARIABLES CERISE_LLVM CERISE_CODE_SIZE CERISE_DATA_SIZE CERISE_MARCH
     CERISE_STACK_SIZE)

set(CERISE_SYSROOT "${CERISE_LLVM}/cerise-sysroot-nocheri")
if(NOT EXISTS "${CERISE_SYSROOT}/lib/libcerise.a")
  message(FATAL_ERROR "rv32-cerise-nocheri: no run time in ${CERISE_SYSROOT} (cerise: tools/llvm/build-runtimes.sh --no-cheri)")
endif()

set(CMAKE_C_COMPILER "${CERISE_LLVM}/bin/clang")
set(CMAKE_CXX_COMPILER "${CERISE_LLVM}/bin/clang++")
set(CMAKE_ASM_COMPILER "${CERISE_LLVM}/bin/clang")
set(CMAKE_AR "${CERISE_LLVM}/bin/llvm-ar" CACHE FILEPATH "")
set(CMAKE_RANLIB "${CERISE_LLVM}/bin/llvm-ranlib" CACHE FILEPATH "")
set(CMAKE_NM "${CERISE_LLVM}/bin/llvm-nm" CACHE FILEPATH "")
set(CMAKE_OBJCOPY "${CERISE_LLVM}/bin/llvm-objcopy" CACHE FILEPATH "")
set(CMAKE_OBJDUMP "${CERISE_LLVM}/bin/llvm-objdump" CACHE FILEPATH "")
set(CMAKE_SIZE "${CERISE_LLVM}/bin/llvm-size" CACHE FILEPATH "")
set(CMAKE_C_COMPILER_TARGET riscv32-unknown-elf)
set(CMAKE_CXX_COMPILER_TARGET riscv32-unknown-elf)
set(CMAKE_ASM_COMPILER_TARGET riscv32-unknown-elf)
set(CMAKE_SYSROOT "${CERISE_SYSROOT}")
set(CMAKE_EXECUTABLE_SUFFIX_C ".elf")
set(CMAKE_EXECUTABLE_SUFFIX_CXX ".elf")
set(CMAKE_EXECUTABLE_SUFFIX_ASM ".elf")
set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)

set(_cerise_flags "-march=${CERISE_MARCH} -mabi=ilp32 -mno-relax -ffunction-sections -fdata-sections")
set(CMAKE_C_FLAGS_INIT "${_cerise_flags}")
set(CMAKE_CXX_FLAGS_INIT "${_cerise_flags}")
set(CMAKE_ASM_FLAGS_INIT "${_cerise_flags}")

# Link: ld.lld through the clang driver, no default start files or libraries; cerise.ld from the sysroot, with a
# cerise-memory.ld of the RAM sizes above from the build tree (searched first). The stack size goes before cerise.ld,
# which only provides a default.
set(_cerise_lddir "${CMAKE_BINARY_DIR}/cerise-ld")
file(READ "${CERISE_SYSROOT}/lib/cerise-memory.ld" _cerise_mem)
string(REPLACE "ORIGIN = 0x00000000, LENGTH = 64K" "ORIGIN = 0x00000000, LENGTH = ${CERISE_CODE_SIZE}"
       _cerise_mem "${_cerise_mem}")
string(REPLACE "ORIGIN = 0x20000000, LENGTH = 64K" "ORIGIN = 0x20000000, LENGTH = ${CERISE_DATA_SIZE}"
       _cerise_mem "${_cerise_mem}")
file(WRITE "${_cerise_lddir}/cerise-memory.ld" "${_cerise_mem}")
set(CMAKE_EXE_LINKER_FLAGS_INIT
    "-Wl,--defsym=__stack_size=${CERISE_STACK_SIZE} -nostdlib -fuse-ld=lld -L${_cerise_lddir} -L${CERISE_SYSROOT}/lib -Wl,-T,cerise.ld")
set(CMAKE_C_STANDARD_LIBRARIES "-Wl,--start-group -lc -lcerise -lclang_rt.builtins -Wl,--end-group")
set(CMAKE_CXX_STANDARD_LIBRARIES "${CMAKE_C_STANDARD_LIBRARIES}")
set(CMAKE_ASM_STANDARD_LIBRARIES "${CMAKE_C_STANDARD_LIBRARIES}")

set(CMAKE_FIND_ROOT_PATH "${CERISE_SYSROOT}")
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_PACKAGE ONLY)
# the extension of the objects in archives, as the GCC toolchain files have it (the libraries' CMakeLists.txt
# combine archives by it)
set(CMAKE_AR_O_EXT "obj")
