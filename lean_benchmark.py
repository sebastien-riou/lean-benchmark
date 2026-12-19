import datetime
import time
import serial 
import sys,os,argparse
from pysatl import Utils
import logging
import io
import pickle
import math
import humanfriendly
import leancom

def get_timestamp(ts=None) -> str:
    if ts:
        dt = datetime.datetime.fromtimestamp(ts)
    else:
        dt = datetime.datetime.now()
    return dt.strftime('%Y%m%d-%H-%M-%S')

def format_number(num: int, *,precision=1,exact_in_brackets=False) -> str:
    units={'K':10**3,'M':10**6,'G':10**9}
    for u in ['G','M','K']:
        divider = units[u]
        if num > divider:
            r = num/divider
            out = f'{r:.{precision}f}{u}'
            if exact_in_brackets:
                out += f' ({num})'
            return out
    return f'{num}'

def format_timestamp(seconds: float,*,precision=1) -> str:
    units={'s':1,'ms':10**3,'us':10**6,'ns':10**9}
    for u in ['ms','us','ns']:
        divider = units[u]
        r = round(seconds*divider)
        if r > 0:
            out = f'{seconds*divider:.{precision}f}{u}'
            return out
    return f'{seconds} s'

def format_size(size) -> str:
    out = f'{humanfriendly.format_size(size,binary=True)}'
    if size > 0:
        out += f' ({size} bytes)'
    return out

def correct_counter_wraps(record, bits, hz):
    """Check the trials of one record against the host's timing, and correct the readings of a counter that wrapped.

    A counter narrower than 64 bits gives durations modulo 2^bits: a call of 2^bits cycles or more reads too little, by
    a multiple of 2^bits, and nothing on the device shows it. The device sends each trial's record right after the
    trial, so the host's time between two records ('host seconds' of each trial) bounds the call's duration, which
    gives the periods lost: k = round((host seconds * hz - cycles) / 2^bits). The low bits are exact, so the corrected
    reading, cycles + k * 2^bits, is exact when k is.
    - k >= 1: the trial gets 'cycles corrected' and 'counter wraps' = k ('cycles' keeps the reading).
    - The trials of a record time the same call: when their corrected values differ by half a period or more, the
      host's timing is not trusted (a delay on the link or in the host), nothing is corrected, and every trial gets
      'counter wraps' = None.
    Assumes what the device does between two readings besides the call (preparing the arguments, checking the
    result, sending the record) takes less than half a period. Returns the largest k, or None when ambiguous."""
    period = 1 << bits
    data = record['data']
    ks = [max(0, round((t['host seconds'] * hz - t['cycles']) / period)) for t in data]
    if not ks or max(ks) == 0:
        return 0
    corrected = [t['cycles'] + k * period for t, k in zip(data, ks)]
    if max(corrected) - min(corrected) >= period / 2:
        for t in data:
            t['counter wraps'] = None
        return None
    for t, k, c in zip(data, ks, corrected):
        if k:
            t['counter wraps'] = k
            t['cycles corrected'] = c
    return max(ks)

def trial_cycles(trial):
    """The cycles of a trial: corrected for counter wraps when the host found some (correct_counter_wraps)."""
    return trial.get('cycles corrected', trial['cycles'])

def describe_results(data,*,details=True) -> str:
    out = io.StringIO()
    def p(s):
        print(s,file=out)
    info = data['info']
    results = data['results']
    for i in range(0,len(info),2) :
        p(f'{info[i]}: {info[i+1]}')
    end_info = data.get('end info', [])
    for i in range(0,len(end_info),2) :
        p(f'{end_info[i]} (end): {end_info[i+1]}')

    keys = data['info'][::2] #items at even index
    values = data['info'][1::2] #items at odd index
    info = dict(zip(keys,values))

    logging.debug(info)
    frequency = None
    if 'frequency_mhz' in info.keys():
        frequency = float(info['frequency_mhz']) * 1000 * 1000

    nresults = len(results)
    p(f'{nresults} records')
    consolidated = {}
    heap_reported = True
    for r in results:
        info=r['setup info']
        case_index=r.get('case_index',0)
        cycles = [trial_cycles(t) for t in r['data']]
        corrected = any('cycles corrected' in t for t in r['data'])
        ambiguous = any('counter wraps' in t and t['counter wraps'] is None for t in r['data'])
        min_cycles = min(cycles)
        max_cycles = max(cycles)
        ave_cycles = math.ceil(sum(cycles)/len(cycles))
        stack_sizes = get_field(r['data'],'stack size')
        max_stack = max(stack_sizes)
        try:
            heap_sizes = get_field(r['data'],'heap size')
            max_heap = max(heap_sizes)
        except:
            max_heap = 0
            heap_reported = False
        key = f'{info['dut name']}-{info['args setup name']}'
        if key not in consolidated:
            consolidated[key]=[]
        consolidated[key].append({'min_cycles':min_cycles,'max_cycles':max_cycles,'ave_cycles':ave_cycles,'max_stack':max_stack,'max_heap':max_heap,
                                  'corrected':corrected,'ambiguous':ambiguous})
        
        if details:
            p(f'{r['timestamp']}: {info['dut name']} with {info['args setup name']}, {info['ntrials']} trials, case {case_index}')
            p(f'\tMin cycles: {min_cycles}')
            p(f'\tAve cycles: {ave_cycles}')
            p(f'\tMax cycles: {max_cycles}')
            p(f'\tMax-Min: {max_cycles-min_cycles}')
            for t in r['data']:
                stack = ''
                if t['stack size'] == info['max stack size']:
                    stack = 'more than '
                stack_size = format_size(t['stack size'])
                stack += stack_size
                msg = f'\t{format_number(trial_cycles(t),exact_in_brackets=True)} cycles, {stack} of stack'
                if 'cycles corrected' in t:
                    msg += f' (corrected: the counter wrapped {t['counter wraps']} time(s), {t['cycles']} read)'
                elif 'counter wraps' in t:
                    msg += ' (possible counter wrap, not corrected: the host\'s timing disagrees across the trials)'
                if heap_reported:
                    heap = format_size(t['heap size'])
                    msg+=f', {heap} of heap'
                p(msg)
                extra_data = t['extra data']
                for d in extra_data:
                    p(f'\t\t{d[0]}:{Utils.hexstr(d[1])}')
    
    for key,val in consolidated.items():
        min_cycles = min([v['min_cycles'] for v in val])
        max_cycles = max([v['max_cycles'] for v in val])
        ave_cycles = math.ceil(sum([v['ave_cycles'] for v in val])/len(val))
        max_stack = max([v['max_stack'] for v in val])
        max_heap = max([v['max_heap'] for v in val])
        t_min_str = ''
        t_ave_str = ''
        t_max_str = ''
        if frequency:
            t_min = min_cycles/frequency
            t_ave = ave_cycles/frequency
            t_max = max_cycles/frequency
            #t_min_str = f' ({humanfriendly.format_timespan(t_min)})' #not good for sub seconds :-(
            #t_ave_str = f' ({humanfriendly.format_timespan(t_ave)})'
            #t_max_str = f' ({humanfriendly.format_timespan(t_max)})'
            t_min_str = f' ({format_timestamp(t_min)})'
            t_ave_str = f' ({format_timestamp(t_ave)})'
            t_max_str = f' ({format_timestamp(t_max)})'
        p(f'Consolidated stats for {key}:')
        p(f'\tMin cycles: {format_number(min_cycles)}{t_min_str}')
        p(f'\tAve cycles: {format_number(ave_cycles)}{t_ave_str}')
        p(f'\tMax cycles: {format_number(max_cycles)}{t_max_str}')
        p(f'\tMax stack:  {format_size(max_stack)}')
        if heap_reported:
            p(f'\tMax heap:   {format_size(max_heap)}')
        else:
            p(f'\tHeap not reported')
        ncorrected = sum(v['corrected'] for v in val)
        nambiguous = sum(v['ambiguous'] for v in val)
        if ncorrected:
            p(f'\tCorrected for counter wraps (from the host\'s timing): {ncorrected} of {len(val)} records')
        if nambiguous:
            p(f'\tPossible counter wraps, not corrected: {nambiguous} of {len(val)} records')
        
    return out.getvalue()

def get_field(data, field, *, sort=False):
    out = []
    for t in data:
        out.append(t[field])
    if sort:
        out.sort()
    return out

def build_pickle_file_name(ts,info):
    description = 'lean-benchmark'
    values = info[1::2] # keep only elements at odd indexes (we expect constant labels at even indexes)
    last = len(values)
    if last > 0:
        while True:
            description = '-'.join(values[:last])
            if len(description) < 256:
                break
            last -= 1
        description = "".join(x if (x.isalnum() or x in "._- ") else '-' for x in description )
    return f'{ts}-{description}.pickle'

class DeviceRuntimeError(RuntimeError):
    pass

class SyncTimeout(RuntimeError):
    pass

class _Wait():
    """Bookkeeping for a wait made of many short polls.

    The deadline is held by the port and covers the whole handshake, not this
    one wait: bytes flowing without the handshake completing is itself a
    failure (a board mid-benchmark, or two state machines skewed by line
    noise), so a per-wait or inactivity-based bound would never fire on it.
    Warnings are per-wait and do reset on progress, which is what makes them
    readable during a long measurement.
    """
    def __init__(self, port, what_for):
        self.port = port
        self.what_for = what_for
        self.last = time.monotonic()
        self.warned = 0
        # Every wait checks on entry as well as on each poll: a livelocked
        # handshake never runs out of bytes, so it would never reach a poll.
        self._check(self.last)

    def _check(self, now):
        if self.port.expires_at is not None and now >= self.port.expires_at:
            raise SyncTimeout(f'{self.port.what}: the lean-com handshake did not complete '
                              f'within {self.port.deadline}s (waiting for {self.what_for})')

    def tick(self, progressed=False):
        """Account for one poll. Raises once the port deadline, if any, is past."""
        now = time.monotonic()
        self._check(now)
        if progressed:
            self.last = now
            self.warned = 0
            return
        waited = now - self.last
        n = int(waited // self.port.WARN_EVERY)
        if n > self.warned:
            self.warned = n
            logging.warning(f'{self.port.what}: still no {self.what_for} after {int(waited)}s')

class PollingPort():
    """Wrap a pyserial port so that waiting happens here, not inside a blocking read.

    The port is kept on a short poll timeout and every wait is a loop over those
    polls. That makes "wait forever" and "give up after n seconds" the same code
    path, differing only by the deadline, and it leaves room between polls to
    report that nothing is coming back.

    A deadline is only ever armed for the lean-com handshake: a target computes
    for many seconds between packets during a benchmark, so no bound is safe
    once measurements start. Without a deadline the loop warns and keeps waiting,
    which is what the port did before, only no longer silently.
    """
    POLL = 1.0        # seconds spent in one port read before we look up
    DRAIN_POLL = 0.05 # seconds between checks that the output queue moved
    WARN_EVERY = 5.0  # seconds between "still nothing" warnings

    def __init__(self, impl, what='device'):
        self.impl = impl
        self.what = what
        self.deadline = None
        self.expires_at = None
        self.impl.timeout = self.POLL

    def __getattr__(self, name):
        return getattr(self.impl, name)

    def set_deadline(self, timeout):
        """Arm a deadline `timeout` seconds from now, or None to wait forever."""
        self.deadline = timeout
        self.expires_at = None if timeout is None else time.monotonic() + timeout
        # Bounding a write is only safe while writes are single bytes, so it is
        # armed with the handshake deadline and never during measurements.
        self.impl.write_timeout = self.POLL if timeout is not None else None

    def read(self, size=1):
        if size <= 0:
            return b'' # a zero-length lean-com packet is legitimate
        out = bytearray()
        w = _Wait(self, 'answer')
        while len(out) < size:
            c = self.impl.read(size - len(out))
            out += c
            if len(out) < size:
                w.tick(progressed=bool(c)) # keep partial reads, a poll ending is not an error
        return bytes(out)

    def readline(self):
        out = bytearray()
        w = _Wait(self, 'answer')
        while True:
            c = self.impl.read(1)
            out += c
            if c == b'\n':
                return bytes(out)
            w.tick(progressed=bool(c))

    def _drain(self, what_for):
        w = _Wait(self, what_for)
        while True:
            try:
                pending = self.impl.out_waiting
            except (OSError, NotImplementedError, serial.SerialException):
                return # nothing to gate on, let the caller proceed
            if not pending:
                return
            time.sleep(self.DRAIN_POLL)
            w.tick()

    def write(self, data):
        # Gate on the output queue instead of bounding the write: pyserial
        # reports no partial count on a write timeout, so retrying could
        # duplicate protocol bytes. Once the queue is empty a lean-com write is
        # small enough to always fit, so it cannot block.
        self._drain('room to send')
        try:
            self.impl.write(data)
        except serial.SerialTimeoutException as e:
            raise SyncTimeout(f'{self.what}: cannot send, the device is not reading') from e

    def flush(self):
        self._drain('room to send')

class SerialWithException():
    EXCEPTION = "EXCEPTION".encode()
    def __init__(self, impl):
        self.impl = impl
        self.threshold = len(self.EXCEPTION)
        self.level=0
        self.all = bytearray()

    def read1(self):
        c = self.impl.read(1)
        self.all += c
        e = self.EXCEPTION[self.level]
        i = c[0]
        if i == e:
            self.level+=1
            if self.level == self.threshold:
                self.level = 0
                raise DeviceRuntimeError()
        else:
            self.level = 0
        return c
    
    def read(self, n):
        out = bytearray()
        for i in range(0,n):
            out += self.read1()
        return bytes(out)

    def readline(self):
        out = bytearray()
        while(True):
            c = self.read1()
            out += c
            if c == b'\n':
                return bytes(out)
    
    def write(self, data):
        self.impl.write(data)

class LeancomDevice(leancom.Device):
    """leancom.Device whose printed text also goes through the exception detection. Over lean-com, the device's
    exception report is printed (PRINT packets), which leancom.Device only echoes to stdout: SerialWithException,
    which sees the data packets, never saw it. Here the first printed line containing EXCEPTION raises
    DeviceRuntimeError, and report_line() then gives the report's lines, that one first.
    Printed text is echoed to stdout as it comes, as leancom.Device does, up to the end of that line only: the report
    is logged line by line instead, and echoing the rest of its packet would cut into the first log line."""
    def __init__(self, device):
        super().__init__(device)
        self.text = bytearray() # printed text not yet ended by a newline
        self.echoed = 0 # how much of self.text is echoed already
        self.report = None # once the exception is seen: its report's lines not yet given

    def _printed(self, data):
        self.text += data
        self._take_lines()

    def _echo(self, end):
        """Echo self.text up to end, from where the last echo stopped."""
        if end > self.echoed:
            print(self.text[self.echoed:end].decode(errors='replace'), end='', flush=True)
            self.echoed = end

    def _take_lines(self):
        while b'\n' in self.text:
            end = self.text.index(b'\n') + 1
            line = bytes(self.text[:end])
            if self.report is None:
                self._echo(end)
            del self.text[:end]
            self.echoed = 0
            if self.report is not None:
                self.report.append(line)
            elif SerialWithException.EXCEPTION in line:
                self.report = [line]
                raise DeviceRuntimeError() # the lines after it stay in self.text, for report_line
        if self.report is None:
            self._echo(len(self.text)) # the start of a line, at once: the device may print progress

    def rx_core(self):
        while True:
            packet_type, data = self.rx_packet()
            if packet_type == self.TX_REQ:
                raise RuntimeError('Device is waiting for a packet')
            if packet_type == self.PRINT:
                self._printed(data)
            if packet_type == self.RX_DATA:
                return data

    def report_line(self):
        """The exception report's next line, ending with a newline; what the device sends besides text is dropped."""
        self._take_lines()
        while not self.report:
            packet_type, data = self.rx_packet()
            if packet_type == self.PRINT:
                self._printed(data)
        return self.report.pop(0)

if __name__ == '__main__':
    scriptname = os.path.basename(__file__)
    parser = argparse.ArgumentParser(scriptname)
    levels = ('DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL')
    parser.add_argument('--log-level', default='INFO', choices=levels)
    parser.add_argument(
        '--device', help='Path to the serial device', type=str
    )
    parser.add_argument(
        '--baud', default=115200, help='Baudrate', type=int
    )
    parser.add_argument(
        '--exclusive', help='Exclusive access', action='store_true'
    )
    parser.add_argument(
        '--describe', default=None, help='Path to pickle file', type=str
    )
    parser.add_argument(
        '--uart-log', default=None, help='Path to raw UART output', type=str
    )
    parser.add_argument(
        '--details', help='Show all details', default=1, type=int
    )
    parser.add_argument(
        '--write-pickle', help='Write pickle file', default=1, type=int
    )
    parser.add_argument(
        '--leancom', help='0: use raw protocol, 1: use lean-com protocol', default=1, type=int
    )
    parser.add_argument(
        '--send', help='send a string after opening com in raw protocol', default=None, type=str
    )
    parser.add_argument(
        '--device-timeout', help="timeout in seconds to wait in case the device does not exist, 0 don't wait, -1 block undefintely", default=0, type=int
    )    
    parser.add_argument(
        '--sync-timeout', help="maximum seconds for the lean-com handshake to complete, -1 block indefinitely", default=-1, type=float
    )
    parser.add_argument(
        '--exception-wait', help="after the device reports an exception: maximum seconds to wait for its error code "
        "line before exiting with an error, -1 block indefinitely", default=10, type=float
    )

    args = parser.parse_args()

    if args.sync_timeout <= 0 and args.sync_timeout != -1:
        parser.error('--sync-timeout must be a positive number of seconds, or -1 to block indefinitely')
    if args.exception_wait < 0 and args.exception_wait != -1:
        parser.error('--exception-wait must be a number of seconds, or -1 to block indefinitely')

    logformat = '%(asctime)s.%(msecs)03d %(levelname)s:\t%(message)s'
    logdatefmt = '%Y-%m-%d %H:%M:%S'
    logging.basicConfig(level=args.log_level, format=logformat, datefmt=logdatefmt)
    
    if args.describe:
        with open(args.describe,'rb') as f:
            results = pickle.load(f)
            print(describe_results(results,details=args.details))
        sys.exit()

    if args.device is None and args.uart_log is None:
        parser.print_help()
        exit(-1)
    
    polling_port = None # the PollingPort under a lean-com link, which can bound a wait
    if args.device:
        exist1 = os.path.exists(args.device)
        time.sleep(.2)
        exist2 = os.path.exists(args.device)
        if not exist1 or not exist2:
            logging.info(f'{args.device} not found')
            if args.device_timeout == -1:
                logging.info('waiting until it is detected')
            if args.device_timeout > 0:
                logging.info(f'waiting up to {args.device_timeout} seconds for it')
            start = datetime.datetime.now()
            while args.device_timeout == -1 or (datetime.datetime.now()-start).total_seconds() < args.device_timeout:
                time.sleep(.5)
                if os.path.exists(args.device):
                    can_read = os.access(args.device, os.R_OK) # Check for read access
                    can_write = os.access(args.device, os.W_OK) # Check for write access
                    logging.info(f'{args.device} detected (can read:{can_read}, can write:{can_write})')
                    if can_read and can_write:
                        break
                        
        if args.leancom:
            port = PollingPort(serial.Serial(args.device, exclusive=args.exclusive,baudrate=args.baud), what=args.device)
            polling_port = port
            port.set_deadline(None if args.sync_timeout < 0 else args.sync_timeout)
            ser = LeancomDevice(port)
            logging.info(f'{args.device}: waiting for the lean-com handshake')
            try:
                ser.synchronize()
            except SyncTimeout as e:
                sys.exit(f'{e}; likely a halted core, a crash before the handshake, stale '
                         'firmware, no reset since the last run, or line noise')
            logging.info(f'{args.device}: lean-com handshake done')
            port.set_deadline(None) # a benchmark can compute for a long time between packets
        else:
            ser = serial.Serial(args.device, exclusive=args.exclusive,baudrate=args.baud)
            if args.send:
                ser.write(Utils.ba(args.send))
                ser.flush()
        source = SerialWithException(ser)
        timestamp = None #we will generate timestamps during the processing
    else:
        # we use the timestamp from OS (last modification timestamp)
        timestamp = os.path.getmtime(args.uart_log)
        source = SerialWithException(open(args.uart_log,'rb')) 

    def read_lines_until(expected,log_level=logging.DEBUG) -> bytes:
        out = bytearray()
        while True:
            line = source.readline()
            out += line
            line = line.strip()
            try:
                logging.log(level=log_level,msg=line.decode())
            except:
                logging.log(level=log_level,msg=Utils.hexstr(line))
            if(line.endswith(expected)):
                break
        return bytes(out)

    def read_u32() -> int:
        b = source.read(4)
        out = int.from_bytes(b,byteorder='little')
        logging.debug(f'read_u32: {out}')
        return out
    
    def read_u64() -> int:
        b = source.read(8)
        out = int.from_bytes(b,byteorder='little')
        logging.debug(f'read_u64: {out}')
        return out

    def read_string() -> str:
        size = read_u32()  
        out = source.read(size)
        try:
            out_str = out.decode('utf-8')
            logging.debug(f'read_string: "{out}"')
        except UnicodeDecodeError as e:
            logging.error(Utils.hexstr(out))
            raise e
        return out_str

    try:
        # the start line gives the format: 32-bit cycle counts (before v0.0.16), 64-bit ones (v0.0.16), followed by
        # the counter's width and rate (since v0.0.17), the records then followed by the end info (since v0.0.19)
        start = b'lean-benchmark start'
        start64 = start + b', 64-bit cycles'
        start_counter = start64 + b', counter'
        start_end_info = start_counter + b', end info'
        banner = read_lines_until((start, start64, start_counter, start_end_info)).rstrip()
        read_cycles = read_u32 if banner.endswith(start) else read_u64
        counter = None
        if banner.endswith((start_counter, start_end_info)):
            counter = {'bits': read_u32(), 'hz': read_u64()}
        end_info = None
        # the readings are checked against the host's timing (correct_counter_wraps) when read live (a UART log has no
        # timing, and a simulator's time is not the host's), from a counter narrower than 64 bits whose rate is known
        live = args.uart_log is None
        check_wraps = live and counter is not None and counter['bits'] < 64 and counter['hz'] > 0
        
        info = []
        ninfo = read_u32()
        for i in range(0,ninfo):
            info.append(read_string())
        results = list()
        while True:
            setup_info = dict()
            setup_info['dut name'] = read_string()
            if 0 == len(setup_info['dut name']):
                if banner.endswith(start_end_info):
                    end_info = [read_string() for i in range(read_u32())]
                break #end of benchmark
            setup_info['args setup name'] = read_string()
            setup_info['nargs'] = read_u32()
            setup_info['ntrials'] = read_u32()
            setup_info['max stack size'] = read_u32()
            nextra_data = read_u32()
            case_index = read_u32()
            last_arrival = time.monotonic() # the record's header: the first trial runs after it
            result = dict()
            if timestamp:
                result['timestamp'] = timestamp
            else:
                result['timestamp'] = get_timestamp()
            result['setup info'] = setup_info
            result['case_index'] = case_index
            results_data = list()
            for i in range(0,setup_info['ntrials']):
                cycles = read_cycles()
                arrival = time.monotonic() # the device sends each trial's record right after the trial
                host_seconds = arrival - last_arrival
                last_arrival = arrival
                stack  = read_u32()
                heap   = read_u64()
                extra_data = list()
                for j in range(0,nextra_data):
                    #get extra data
                    name = read_string()
                    length = read_u32()
                    v = source.read(length)
                    extra_data.append([name,v])
                trial = {'cycles':cycles, 'stack size':stack, 'heap size': heap, 'extra data':extra_data}
                if live:
                    trial['host seconds'] = host_seconds
                results_data.append(trial)
            result['data'] = results_data
            if check_wraps:
                k = correct_counter_wraps(result, counter['bits'], counter['hz'])
                what = f'{setup_info['dut name']} with {setup_info['args setup name']}, case {case_index}'
                if k is None:
                    logging.warning(f'{what}: possible {counter['bits']}-bit counter wrap, not corrected: the host\'s '
                                    f'timing disagrees across the trials '
                                    f'({", ".join(f"{t['host seconds']:.2f}" for t in results_data)} s)')
                elif k:
                    t = next(t for t in results_data if 'cycles corrected' in t)
                    logging.warning(f'{what}: the {counter['bits']}-bit counter wrapped {k} time(s): '
                                    f'{format_number(t['cycles'])} cycles read, {format_number(t['cycles corrected'])} '
                                    f'corrected (the host timed {t['host seconds']:.2f} s)')
            results.append(result)
    except DeviceRuntimeError:
        # The device stops after reporting an exception: log what it prints next (crypto-benchmark prints an
        # "Error code: 0x..." line), then fail instead of waiting for results that will not come. No pickle.
        # Over lean-com the report is printed text, which LeancomDevice gives line by line.
        logging.error("Device raised an exception")
        wait = args.exception_wait
        if wait >= 0:
            if polling_port is not None:
                polling_port.set_deadline(wait)
            elif isinstance(source.impl, serial.Serial):
                source.impl.timeout = wait
        read_line = source.impl.report_line if isinstance(source.impl, LeancomDevice) else source.impl.readline
        while True:
            try:
                raw = read_line()
            except SyncTimeout:
                logging.error(f'no error code from the device within {wait:g}s')
                break
            if not raw:
                break # end of the UART log, or a raw serial port past --exception-wait
            s = raw.decode(errors='replace').strip()
            logging.error(s)
            if s.startswith('Error code'):
                break
        sys.exit('the device raised an exception: no results')

    out = {'info':info,'results':results}
    if counter is not None:
        out['counter'] = counter # since v0.0.17: the width and rate of the device's cycle counter
    if end_info is not None:
        out['end info'] = end_info # since v0.0.19: name/value pairs sent after the records, as 'info'
    if args.write_pickle != 0:
        name = build_pickle_file_name(get_timestamp(timestamp),info)
        if timestamp is None:#avoid overwriting results (unless timestamp was comming from uart-log file)
            while os.path.exists(name):
                name = build_pickle_file_name(get_timestamp(),info) 
        with open(name,'wb') as f:
            pickle.dump(out,f)
    print(describe_results(out,details=args.details))
        
