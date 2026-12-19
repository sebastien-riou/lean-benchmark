# Cerise's core with 64-bit integers and RV32Y capabilities (RV64-32Y, cerise_core RV64 = 1), as
# crypto-benchmark's target/rv64y-cerise.cmake: target/rv32y-cerise.cmake with CERISE_RV64, which
# cerise-toolchain.cmake turns into riscv64 with xcerise32y, il32pc64 (the 32-bit core's C types) and
# the run time of build-runtimes.sh --rv64 (cerise's branch rv64-compiler).
set(CERISE_RV64 ON CACHE BOOL "Cerise: the core with 64-bit integers (RV64-32Y)")
include("${CMAKE_CURRENT_LIST_DIR}/rv32y-cerise.cmake")
