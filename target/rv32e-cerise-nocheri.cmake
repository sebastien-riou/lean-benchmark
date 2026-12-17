# Cerise built without CHERI, with code for 16 registers (x0-x15, -mabi=ilp32e), as crypto-benchmark's
# target/rv32e-cerise-nocheri.cmake: target/rv32-cerise-nocheri.cmake with CERISE_RV32E.
set(CERISE_RV32E ON)
include("${CMAKE_CURRENT_LIST_DIR}/rv32-cerise-nocheri.cmake")
