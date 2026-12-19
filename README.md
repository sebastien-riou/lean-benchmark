# lean-benchmark
Simple yet flexible benchmarking framework for embedded devices.

## Introduction
lean-benchmark is a library meant to be executed on the target to benchmark. It comes with a python script which parse the output of the library.
The python code and the library leverage [lean-com](https://github.com/sebastien-riou/lean-com) to ensure that they start communicating correctly no matter which side is ready first. 

The library measure the execution time and the stack size actually consumed in one run.
The user specify how to get the current time on the target platform, so the reported number can be either time or clock cycles.
Durations are 64-bit since v0.0.16. By default the counter is taken for a 32-bit one (such as Arm's DWT CYCCNT) and durations are computed modulo 2^32, which is right for a call shorter than 2^32 cycles, even if the counter passes through zero during it; a platform with a full 64-bit counter overrides `LBMK_cpu_timestamp_bits()` to return 64, and can then time calls longer than 2^32 cycles. Firmwares from v0.0.16 announce their 64-bit records on the start line; `lean_benchmark.py` still reads older ones.

Since v0.0.17 the device also sends the counter's width and rate (`LBMK_cpu_timestamp_hz()`, 0 when unknown) after the start line, and `lean_benchmark.py` checks each reading against its own timing. The device sends a trial's record right after the trial, so the time the host sees pass bounds the call's duration: a reading that lost k periods of 2^bits cycles gives k = round((host seconds × rate − reading) / 2^bits), and since its low bits are right, the corrected value is exact. The host keeps the reading in `cycles`, adds `cycles corrected` and `counter wraps` to the trial, and logs a warning; when the trials of one record disagree by half a period or more, it corrects nothing and marks them (`counter wraps` set to None). The check needs a device read live, a counter narrower than 64 bits and its rate; it assumes what the device does besides the call between two records takes less than half a period. UART logs, such as Renode's, are not checked.

Since v0.0.19 the device may also send name/value pairs once the last record is sent (`LBMK_end_info()`, none by default): what is only known at the end of a run, such as a clock rate measured again to see whether it moved during the run. `lean_benchmark.py` stores them in the pickle as `end info`, a list like `info`. The start line announces them (`lean-benchmark start, 64-bit cycles, counter, end info`); the script still reads older firmwares.

The library allows to add associated data to each trial. For example, if benchmarking ML-DSA sign operation, it is useful to report the number of repetitions that occured.

The user specify how many trials must be done in a 'record'.
In a single run the target can generate several records of the same type or of different types: 
- same function, same arguments
- same function, different arguments
- different functions
- ...

See [main.c](test/source/main.c) for an example of integration.

## How to build
Use the `buildit` script to build for a single target and a single build type.
- All targets are represented by a file in the `on` folder.
- Build type is either `debug` or `minSizeRel`

Example:
````
./buildit on/linux debug
````

The script `build-all-targets` builds all targets for a single build type, default is `minSizeRel`.

Example:
````
./build-all-targets
````

### Trouble shooting
VSCode tends to interfere with cmake files and force it to use Ninja. If that happens, use the `clean` script.

## How to use
This example runs on Linux but the principle is the same with an embedded target.

1. Run the target: `./build/linux/lean-benchmark-test-fw`
2. In a second terminal, run the python script: `pipenv run python lean_benchmark.py --device /dev/pts/?` (replace '?' with the number reported by the target)

The result are displayed in the second terminal and are also captured in a python pickle file for easy export.
The pickle file can be read back using:
````
pipenv run python lean_benchmark.py --describe file.pickle
````

For embedded targets, it is also possible to just capture the UART output and then parse this output with the python script:
````
pipenv run python lean_benchmark.py --uart-log uart-rv64imc.log
```` 

## How to use raw protocol
By default lean-benchmark use [lean-com](https://github.com/sebastien-riou/lean-com). If you prefer to avoid that dependency, you can switch to raw protocol.
The downsides are the following:
- you need to start the target device first and wait for it to be ready before starting the python code
- you cannot insert debug messages in the target code without modifying the python code

to test this on linux:
````
./testit on/linux debug -DRAW_COM=1
````

In another terminal:
````
pipenv run python lean_benchmark.py --device /dev/pts/? --leancom=0 --send=00 
````

## How to make a release package
The script `build-release` builds all targets for both build types and zip everything.
By default it build for Linux and launch the test. This requires user interaction currently
so it is recommend to disable it by providing '0' as argument. 

Example:
````
./build-release 0
````
