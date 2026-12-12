#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdio.h>
#include <stdarg.h>
#include "util.h"
#include "leancom.h"
#define LBMK_NO_PRINT_DECL
#include "lean-benchmark.h"



//dummy implementation as it is needed only if using leancom, that can be override by user
__attribute__((weak)) void LBMK_com_rx(void*data, unsigned int size){
  while(1);
}

//dummy implementation that can be override by user
__attribute__((weak)) void _leancom_error_handler(uint32_t err_code){
  while(1);
}

//default: no cache to clear, can be overridden by the user
//noipa: with LTO, arm-none-eabi GCC 14 inlines a weak definition into LBMK_timeit even when the link takes the
//user's (non-LTO) one, so the user's was never called
__attribute__((weak,noipa)) void LBMK_clear_caches(){
}

//default: a 32-bit counter (durations modulo 2^32, as before 64-bit durations), can be overridden by the user;
//noipa for the same reason as LBMK_clear_caches
__attribute__((weak,noipa)) unsigned int LBMK_cpu_timestamp_bits(){
  return 32;
}

//default: the counter's rate is unknown (0), so the host cannot check the readings against its own timing; can be
//overridden by the user; noipa for the same reason as LBMK_clear_caches
__attribute__((weak,noipa)) uint64_t LBMK_cpu_timestamp_hz(){
  return 0;
}

//a duration modulo 2^bits, the width of the counter: right whenever the call lasts less than 2^bits cycles, even if
//the counter passes through zero during it
static uint64_t counter_delta(uint64_t end, uint64_t start){
  const unsigned int bits = LBMK_cpu_timestamp_bits();
  const uint64_t delta = end - start;
  return bits >= 64 ? delta : delta & ((UINT64_C(1) << bits) - 1);
}

void _leancom_rx(void*data, unsigned int size){
  LBMK_com_rx(data,size);
}

void _leancom_tx(const void*data, unsigned int size){
  LBMK_com_tx(data,size);
}

int LBMK_putchar(int c){
  return leancom_putchar(c);
}

static bool use_leancom=0;
void LBMK_init_leancom(){
  leancom_synchronize();
  use_leancom = 1;
}

static void generic_com_tx(const void*data, unsigned int size){
  if(use_leancom){
    leancom_tx_data(data,size);
  }else{
    LBMK_com_tx(data,size);
  }
}

static void write_u32(uint32_t u){
  generic_com_tx(&u,sizeof(u));
}

static void write_u64(uint64_t u){
  generic_com_tx(&u,sizeof(u));
}

static void write_string(const char*s){
  uint32_t size = strlen(s);
  write_u32(size);
  generic_com_tx(s,size);
}

#define PRINT_PREFIX LBMK_
void LBMK_print_impl(const char*msg){
  if(use_leancom){
    leancom_print(msg);
  }else{
    unsigned int len = strlen(msg);
    LBMK_com_tx(msg,len);
  }
}
#define PRINT_FUNC_DECL
#include "print.h"

const char*LBMK_version = xstr(GIT_VERSION);

volatile uint64_t io_sink;
//'touch' pointers to avoid optimization on the caller site (assuming it is called outside of this lib)
//noipa: the caller must not see the body, otherwise LTO can prove the pointers unused
//The body is empty on purpose: noipa alone makes the pointers escape. Writing them to io_sink would
//pull io_sink into stub builds only, skewing RAM sizes computed as "real library - stub" by 8 bytes.
void __attribute__((noinline,noipa)) LBMK_touch_pointers(int n, ...){
  (void)n;
}

uint64_t __attribute__((noinline,noipa)) donothing(uintptr_t*a){return (uint32_t)(uintptr_t)a;}

void LBMK_write_io(uint64_t data){
  io_sink ^= data;
}
volatile uint8_t io_source=0;
volatile uint64_t io_source64=0;
void LBMK_memcpy_io(void*dst, const void*src, unsigned int size){
  uint8_t*dst8 = (uint8_t*)dst;
  const uint8_t*src8 = (const uint8_t*)src;
  for(unsigned int i=0;i<size;i++){
    dst8[i] = src8[i] ^ io_source;
  }
}
void LBMK_memset_io(void*dst, uint8_t val, unsigned int size){
  uint8_t*dst8 = (uint8_t*)dst;
  for(unsigned int i=0;i<size;i++){
    dst8[i] = val ^ io_source;
  }
}
uint32_t __attribute__((noinline)) ret0(void*a){return 0;}
#define STACK_MEASUREMENT_VAL 0x66

void __attribute__((noinline,noipa)) LBMK_init_stack(uint32_t max_size){
  uint8_t stack[max_size];
  LBMK_memset_io(stack,STACK_MEASUREMENT_VAL,max_size);
#ifdef __clang__
  //clang has no noipa: it inlines LBMK_memset_io here and, the array being dead, drops its stores. The stack is then
  //never painted and LBMK_measure_stack_size reports the whole window. The assembly statement may read the array.
#ifdef __CHERI_PURE_CAPABILITY__
  __asm__ volatile("" : : "C"(stack) : "memory"); //a capability register
#else
  __asm__ volatile("" : : "r"(stack) : "memory");
#endif
#endif
}

uintptr_t __attribute__((noinline,noipa)) LBMK_measure_stack_size(uint32_t max_size){
  uint8_t stack_top;
#ifdef __CHERI_PURE_CAPABILITY__
  //CHERI: &stack_top is bounded to its one byte. The stack capability, moved to the same address, reaches
  //the bytes below it.
  uint8_t*stack = (uint8_t*)__builtin_cheri_address_set(__builtin_cheri_stack_get(),
                                                         __builtin_cheri_address_get(&stack_top) + 1);
#else
  uint8_t*stack = &stack_top+1;
#endif
  stack -= max_size;
  while(STACK_MEASUREMENT_VAL==*stack){
    stack++;
  }
  uintptr_t size = &stack_top - stack + 1;
  return size;
}

static volatile bool within_benchmarked_func = 0;
bool __attribute__((noinline)) LBMK_is_within_benchmarked_func(){
  return within_benchmarked_func;
}

//noipa: with LTO, cloning this for a known dut would let the dut be inlined between the
//timestamp reads, where its computations can move across them
uint64_t __attribute__((noinline,noipa)) LBMK_timeit(uint64_t (*dut)(uintptr_t*), void*args, uint64_t*cycles){
  LBMK_init_heap_usage();
  LBMK_clear_caches();
  within_benchmarked_func = 1;
  const uint64_t start = LBMK_get_cpu_timestamp();
  const uint64_t out = dut(args);
  const uint64_t end = LBMK_get_cpu_timestamp();
  within_benchmarked_func = 0;
  *cycles = counter_delta(end, start);
  return out;
}

uint64_t LBMK_benchmarkit_core(uint64_t (*dut)(uintptr_t*), uintptr_t*args,  unsigned int size, unsigned int max_stack_size, benchmark_result_t*result){
  uintptr_t safe_args[size / sizeof(uintptr_t)];
  uint64_t (*funcs[2])(uintptr_t*) = {donothing, dut};
  uint64_t cycles[2];
  uint64_t out = 0;
#ifdef __CHERI_PURE_CAPABILITY__
  //CHERI: the arguments are capabilities, which a copy byte by byte would leave without their tags. Copied
  //whole, through volatile loads: the compiler cannot know their values either.
  for(unsigned int i=0;i<size / sizeof(uintptr_t);i++){
    safe_args[i] = ((volatile uintptr_t*)args)[i];
  }
#else
  LBMK_memcpy_io(safe_args, args, size); // prevent build time optimizations
#endif
  LBMK_init_stack(max_stack_size);
  for(unsigned int i=0;i<2;i++){
    out = LBMK_timeit(funcs[i],safe_args,cycles+i);
  }
  const uint32_t stack_size = LBMK_measure_stack_size(max_stack_size);
  uint64_t safe_out;
  LBMK_memcpy_io(&safe_out, &out, sizeof(safe_out)); // prevent build time optimizations
  result->cycles = counter_delta(cycles[1], cycles[0]); // the call, less the timing of an empty one
  result->stack_size = stack_size;
  return safe_out;
}

void LBMK_announce_start(unsigned int ninfo, const char*info[]){
  // the host reads the format from this line (lean_benchmark.py): the records carry 64-bit cycle counts (since
  // v0.0.16), and the line is followed by the counter's width and rate (since v0.0.17)
  write_string("\nlean-benchmark start, 64-bit cycles, counter\n");
  write_u32(LBMK_cpu_timestamp_bits());
  write_u64(LBMK_cpu_timestamp_hz());
  write_u32(ninfo);
  for(unsigned int i=0;i<ninfo;i++){
    write_string(info[i]);
  }
}
void LBMK_announce_end(){
  write_u32(0);
}
void LBMK_benchmarkit(benchmark_setup_t*setup, unsigned int case_index){
  write_string(setup->dut_name);
  write_string(setup->args_setup_name);
  write_u32(setup->nargs);
  write_u32(setup->ntrials);
  write_u32(setup->max_stack_size);
  write_u32(setup->nextra_data);
  write_u32(case_index);
  for(unsigned int i=0;i<setup->ntrials;i++){
    benchmark_result_t result;
    uintptr_t args[setup->nargs];
    tlv_t extra_data_info[setup->nextra_data+1];
    if(setup->args_setup) setup->args_setup(args);
    uint64_t output = LBMK_benchmarkit_core(setup->dut,args,sizeof(args),setup->max_stack_size,&result);
    if(setup->post_exec) setup->post_exec(extra_data_info, args, output);
    write_u64(result.cycles);
    write_u32(result.stack_size);
    const uint64_t heap_usage = LBMK_get_heap_usage();
    write_u64(heap_usage);
    for(unsigned int j=0;j<setup->nextra_data;j++){
      write_string(extra_data_info[j].tag);
      write_u32(extra_data_info[j].length);
      generic_com_tx(extra_data_info[j].value, extra_data_info[j].length);
    }
  }
}

static uint64_t rng64;

void __attribute__((weak)) LBMK_rng_init(){
  rng64 = 0xFFFFFFFFFFFFFFFF;
}

void __attribute__((weak)) LBMK_rng_inject_entropy(uint32_t rnd){
  rng64 ^= rnd;
  if(0==rng64) rng64 = 0xFFFFFFFFFFFFFFFF;
  LBMK_rng_get64();
}

unsigned int __attribute__((weak)) LBMK_rng_get_state_size(){
  return sizeof(rng64) ;
}

void __attribute__((weak)) LBMK_rng_get_state(void*dst){
  memcpy(dst,&rng64,sizeof(rng64));
}

void __attribute__((weak)) LBMK_rng_set_state(const void*src){
  memcpy(&rng64,src,sizeof(rng64));
}


__attribute__((weak)) uint64_t LBMK_rng_get64(){
  // Algorithm "xor" from p. 4 of Marsaglia, "Xorshift RNGs"
  uint64_t x = rng64;
  x ^= x << 13; 
  x ^= x >> 7; 
  x ^= x << 17;
  return rng64 = x;
}

__attribute__((weak)) void LBMK_rng_fill64(uint64_t*dst, unsigned int n_words){
  for(unsigned int i=0;i<n_words;i++){
    dst[i] = LBMK_rng_get64();
  }
}

__attribute__((weak)) void LBMK_rng_fill(uint8_t*dst, unsigned int size){
  for(unsigned int i=0;i<size;i++){
    dst[i] = LBMK_rng_get64();
  }
}

