# Cerise, RV32Y (CHERI, pure capability) with code for 16 registers (x0-x15, -mabi=il32pc64e), as
# crypto-benchmark's target/rv32e-cerise.cmake: target/rv32y-cerise.cmake with CERISE_RV32E, which
# cerise-toolchain.cmake turns into il32pc64e and the run time of build-runtimes.sh --rv32e (cerise's
# branch rv32e).
set(CERISE_RV32E ON CACHE BOOL "Cerise: code for 16 registers (il32pc64e)")
include("${CMAKE_CURRENT_LIST_DIR}/rv32y-cerise.cmake")
