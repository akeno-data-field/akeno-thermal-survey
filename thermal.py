"""Sensor-independent thermal frame handling, sensor reader, clock and PNG."""
import collections
import datetime as dt
import math
import struct
import threading
import time
import uuid
import zlib

WIDTH, HEIGHT = 32, 24
PIXELS = WIDTH * HEIGHT
LIMITS = (-40, 300)
PALETTE = [(37,19,93),(41,59,154),(37,99,178),(19,140,165),(37,180,138),
           (145,199,93),(225,216,75),(240,163,43),(236,84,34),(183,25,42)]
INVALID = (115,115,115)
PALETTE_ID = 'akeno-v1'


def normalize(values):
    if len(values) != PIXELS:
        raise ValueError('Expected 768 pixels')
    raw, mask = [], []
    for v in values:
        try:
            n = float(v)
            n = n if math.isfinite(n) else None
        except (ValueError, TypeError, OverflowError):
            n = None
        raw.append(n)
        mask.append(n is not None and LIMITS[0] <= n <= LIMITS[1])
    good = [v for v, ok in zip(raw, mask) if ok]
    center_ids = [(HEIGHT//2 + dy)*WIDTH + WIDTH//2 + dx
                  for dy in (-1,0) for dx in (-1,0)]
    center = [raw[i] for i in center_ids if mask[i]]
    stats = {'min_c': min(good) if good else None, 'max_c': max(good) if good else None,
             'mean_c': sum(good)/len(good) if good else None,
             'center_c': sum(center)/len(center) if center else None,
             'valid_pixels': len(good), 'invalid_pixels': PIXELS-len(good),
             'center_valid_pixels': len(center)}
    return raw, mask, stats


def color(v, ok, low, high):
    if not ok:
        return INVALID
    return PALETTE[min(9, max(0, math.floor((v-low)/(high-low)*10)))]


def make_png(raw, mask, low, high, flip_x=False, flip_y=False, scale=10):
    """Nearest-neighbor PNG, same palette/orientation as browser. Raw unchanged."""
    def chunk(kind, payload):
        return (struct.pack('>I', len(payload)) + kind + payload +
                struct.pack('>I', zlib.crc32(kind+payload) & 0xffffffff))
    scanlines = []
    for y in range(HEIGHT):
        row = bytearray([0])
        sy = HEIGHT-1-y if flip_y else y
        for x in range(WIDTH):
            sx = WIDTH-1-x if flip_x else x
            i = sy*WIDTH+sx
            row.extend(bytes(color(raw[i], mask[i], low, high))*scale)
        scanlines.extend([bytes(row)]*scale)
    return (b'\x89PNG\r\n\x1a\n' +
            chunk(b'IHDR', struct.pack('>IIBBBBB', WIDTH*scale, HEIGHT*scale, 8, 2, 0, 0, 0)) +
            chunk(b'IDAT', zlib.compress(b''.join(scanlines))) + chunk(b'IEND', b''))


class Clock:
    """Unprivileged browser clock, anchored to monotonic time. No OS clock changes."""
    def __init__(self):
        self.lock = threading.Lock()
        self.anchor = None

    def sync(self, epoch_ms, offset_min, timezone):
        if (not isinstance(epoch_ms, (int, float)) or isinstance(epoch_ms, bool)
                or not 946684800000 <= epoch_ms <= 4102444800000):
            raise ValueError('Invalid browser epoch')
        if type(offset_min) is not int or not -840 <= offset_min <= 840:
            raise ValueError('Invalid timezone offset')
        if not isinstance(timezone, str) or len(timezone) > 100:
            raise ValueError('Invalid timezone')
        with self.lock:
            self.anchor = {'epoch_ms': epoch_ms, 'monotonic_s': time.monotonic(),
                           'utc_offset_min': offset_min, 'timezone': timezone,
                           'source': 'browser_unverified', 'sync_id': uuid.uuid4().hex}
        return self.status()

    @staticmethod
    def stamp(anchor, monotonic_s):
        if anchor is None:
            return None
        epoch = anchor['epoch_ms']/1000 + monotonic_s-anchor['monotonic_s']
        tz = dt.timezone(dt.timedelta(minutes=anchor['utc_offset_min']))
        return dt.datetime.fromtimestamp(epoch, tz=tz).isoformat(timespec='milliseconds')

    def snapshot(self):
        with self.lock:
            return dict(self.anchor) if self.anchor else None

    def status(self):
        a = self.snapshot()
        return {'synced': bool(a), 'now': self.stamp(a, time.monotonic()), 'anchor': a}


class DemoSensor:
    def __init__(self):
        self.info = {'model': 'synthetic', 'serial_number': None, 'source': 'demo',
                     'refresh_setting_hz': None, 'width': WIDTH, 'height': HEIGHT}
        self.n = 0

    def read(self):
        self.n += 1
        time.sleep(0.40)
        values = []
        for y in range(HEIGHT):
            for x in range(WIDTH):
                hot = 8*math.exp(-((x-21)**2/60+(y-18)**2/25))
                cold = 6*math.exp(-((x-5)**2/18+(y-8)**2/60))
                values.append(18+hot-cold+0.5*math.sin(self.n/12+x/4)+0.5*math.sin(y/4))
        values[0] = -273.1  # explicit example invalid pixel
        return values

    def close(self):
        pass


def sensor_config(path=None):
    import json
    from pathlib import Path
    path = Path(path) if path is not None else Path(__file__).resolve().parent/'sensor.json'
    c = json.loads(path.read_text())
    if not isinstance(c, dict):
        raise ValueError('Sensor config must be a JSON object')
    for key in ('breakout_vendor', 'breakout_model'):
        value = c.get(key)
        if value is not None and (not isinstance(value, str) or not value.strip() or len(value) > 100):
            raise ValueError('Invalid '+key)
    fov = c.get('fov_deg_nominal')
    if fov is not None and (not isinstance(fov, list) or len(fov) != 2 or any(type(x) not in (int, float) or not 0 < x < 180 for x in fov)):
        raise ValueError('Invalid fov_deg_nominal')
    address = c.get('i2c_address', '0x33')
    if not isinstance(address, str) or not address.startswith('0x') or not 0x08 <= int(address, 16) <= 0x77:
        raise ValueError('Invalid I2C address')
    return {'breakout_vendor': c.get('breakout_vendor'), 'breakout_model': c.get('breakout_model'),
            'breakout': c.get('breakout_model'), 'fov_deg_nominal': fov, 'i2c_address': hex(int(address, 16))}


class MLXSensor:
    def __init__(self, refresh_hz, i2c_hz, config_path=None):
        from runtime_info import verify
        from pathlib import Path
        import sys
        runtime = verify()
        config = sensor_config(config_path)
        import board
        import busio
        import adafruit_mlx90640 as driver
        modules = [board, busio, driver]
        if any(name.lower() == 'gpiod' for name in runtime['packages']):
            import gpiod
            modules.append(gpiod)
        for module in modules:
            if not Path(module.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()):
                raise RuntimeError('External module loaded: '+module.__name__)
        self.i2c = busio.I2C(board.SCL, board.SDA, frequency=i2c_hz)
        try:
            self.device = driver.MLX90640(self.i2c, address=int(config['i2c_address'], 16))
            rates = {0.5: driver.RefreshRate.REFRESH_0_5_HZ, 1: driver.RefreshRate.REFRESH_1_HZ,
                     2: driver.RefreshRate.REFRESH_2_HZ, 4: driver.RefreshRate.REFRESH_4_HZ}
            self.device.refresh_rate = rates[refresh_hz]
            self.info = {'model': 'MLX90640', 'manufacturer': 'Melexis', **config,
                         'source': 'hardware',
                         'serial_number': [hex(x) for x in self.device.serial_number],
                         'width': WIDTH, 'height': HEIGHT,
                         'refresh_setting_hz': refresh_hz, 'i2c_requested_hz': i2c_hz,
                         'driver': 'adafruit-circuitpython-mlx90640',
                         'driver_version': getattr(driver, '__version__', 'unknown'),
                         'driver_emissivity_nominal': 0.95,
                         'temperature_note': 'driver-computed object temperature; no app emissivity correction',
                         'runtime': runtime}
            self.buffer = [0.0]*PIXELS
        except Exception:
            self.i2c.deinit()
            raise

    def read(self):
        # Fresh array state each time: never expose partially updated data after errors.
        self.buffer[:] = [float('nan')]*PIXELS
        self.device.getFrame(self.buffer)
        return self.buffer

    def close(self):
        self.i2c.deinit()


class FrameGate:
    """Discard first successfully read frame after initialization/recovery.

    Require two subsequent sufficiently complete frames with similar means before
    publishing. Stability is only a startup/recovery heuristic, not calibration.
    No temperature cap specific to houses is applied during normal operation.
    """
    MIN_VALID = 760
    MAX_STARTUP_MEAN_STEP = 5.0

    def __init__(self):
        self.reset()

    def reset(self):
        self.first = True
        self.previous_mean = None
        self.ready = False

    def evaluate(self, stats):
        if self.first:
            self.first = False
            return 'discard_first'
        if stats['valid_pixels'] < self.MIN_VALID:
            self.reset()
            raise ValueError('Incomplete frame: fewer than 760 valid pixels')
        if self.ready:
            return 'accept'
        mean = stats['mean_c']
        previous = self.previous_mean
        self.previous_mean = mean
        if previous is None or abs(mean - previous) > self.MAX_STARTUP_MEAN_STEP:
            return 'warming_up'
        self.ready = True
        return 'accept'


class Reader:
    def __init__(self, factory, mode, max_age=20):
        self.factory, self.mode, self.max_age = factory, mode, max_age
        self.lock = threading.Lock()
        self.frames = collections.deque(maxlen=80)
        self.stop = threading.Event()
        self.boot_id = uuid.uuid4().hex
        self.seq = 0
        self.started_monotonic = time.monotonic()
        self.state = 'starting'
        self.error = None
        self.total_errors = 0
        self.discarded_first = 0
        self.warmup_frames = 0
        self.runtime = None
        self.thread = None

    def start(self):
        self.thread = threading.Thread(target=self.run, daemon=True, name='thermal-reader')
        self.thread.start()

    def set_error(self, exc):
        with self.lock:
            self.frames.clear()
            self.state = 'error'
            self.error = '{}: {}'.format(type(exc).__name__, str(exc))[:300]
            self.total_errors += 1

    def run(self):
        while not self.stop.is_set():
            sensor = None
            try:
                sensor = self.factory()
                gate = FrameGate() if self.mode == 'hardware' else None
                with self.lock:
                    self.frames.clear()
                    self.state, self.error = 'starting', None
                    self.started_monotonic = time.monotonic()
                    self.runtime = sensor.info.get('runtime')
                failures = 0
                while not self.stop.is_set():
                    start = time.monotonic()
                    try:
                        raw, mask, stats = normalize(sensor.read())
                        end = time.monotonic()
                        if gate is not None:
                            verdict = gate.evaluate(stats)
                            if verdict != 'accept':
                                with self.lock:
                                    if verdict == 'discard_first':
                                        self.discarded_first += 1
                                    else:
                                        self.warmup_frames += 1
                                    self.state, self.error = 'starting', None
                                continue
                        if not stats['valid_pixels']:
                            raise ValueError('All pixels invalid')
                        if raw.count(None) > 64:
                            raise ValueError('Incomplete frame: more than 64 non-finite pixels')
                        with self.lock:
                            self.seq += 1
                            self.frames.append({'frame_id': '{}-{}'.format(self.boot_id, self.seq),
                                                'sample_started_monotonic_s': start,
                                                'sample_ended_monotonic_s': end,
                                                'sensor': dict(sensor.info), 'temperature_c': raw,
                                                'valid_mask': mask, 'stats': stats})
                            self.state, self.error = 'live', None
                        failures = 0
                    except Exception as exc:
                        if gate is not None:
                            gate.reset()
                        self.set_error(exc)
                        failures += 1
                        if failures >= 5:
                            break
                        self.stop.wait(0.3)
            except Exception as exc:
                self.set_error(exc)
            finally:
                if sensor is not None:
                    try:
                        sensor.close()
                    except Exception:
                        pass
            self.stop.wait(2)

    def live(self):
        with self.lock:
            frame = self.frames[-1] if self.frames else None
            age = time.monotonic()-frame['sample_ended_monotonic_s'] if frame else None
            state = self.state
            if age is not None and age > self.max_age:
                state = 'stale'
            error = self.error
            if frame is None and state == 'starting' and time.monotonic()-self.started_monotonic > 30:
                state, error = 'error', 'No frame in 30 seconds; stop the server and run the sensor probe'
            return {'mode': self.mode, 'state': state, 'error': error,
                    'total_errors': self.total_errors, 'frame_age_s': age, 'frame': frame,
                    'discarded_first': self.discarded_first, 'warmup_frames': self.warmup_frames,
                    'accepted_frames': self.seq, 'runtime': self.runtime}

    def get(self, frame_id):
        with self.lock:
            if self.state != 'live':
                raise ValueError('Sensor is not ready; wait for a new frame')
            for f in reversed(self.frames):
                if f['frame_id'] == frame_id:
                    if time.monotonic()-f['sample_ended_monotonic_s'] > self.max_age:
                        break
                    return f
        raise ValueError('Frame expired or missing; resume live view and retry')
