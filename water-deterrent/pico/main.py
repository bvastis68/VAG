# Pico 2 safety controller firmware, MicroPython. Prompt 6 version: servos + valve + chopper + hard water rules.
#
# Flash from a LAPTOP (never from the turret Pi): install MicroPython for Pico 2, then copy this file as
# main.py with Thonny or `mpremote cp main.py :main.py`. In service the Pico's USB port stays unplugged.
#
# The Pi ASKS for water. This chip DECIDES. Every rule in the block below is enforced here even if the Pi's
# software is wrong, hacked or crashed. The numbers are edited only by hand, here.
import time

try:
    from machine import ADC, PWM, UART, WDT, Pin
except ImportError:          # host-side tests inject a stub `machine` module
    ADC = PWM = UART = WDT = Pin = None

# ---- hand-edited calibration + SAFETY LIMITS --------------------------------------------------
PAN_CENTER_US = 1500
PAN_US_PER_DEG = 11.11
TILT_CENTER_US = 1500
TILT_US_PER_DEG = 11.11
PAN_MIN, PAN_MAX = -60.0, 60.0
TILT_MIN, TILT_MAX = -12.0, 5.5          # mechanical stop is +6.0 deg
SLEW_DEG_S = 150.0
HEARTBEAT_MS = 500                       # no aim message for this long -> valve shut, NOLINK
RAIL_LIVE_V = 9.0
DIVIDER = (22.0 + 6.8) / 6.8

BURST_MAX_MS = 2000                      # longest single opening of the valve
MIN_OFF_MS = 3000                        # valve must stay shut this long between bursts
BUDGET_MS = 10000                        # total water allowed ...
BUDGET_WINDOW_MS = 300000                # ... in any rolling 5 minutes
ARRIVE_DEG = 1.0                         # servos must be within this of their goal before water
CHOPPER_STALL_MS = 1000                  # chopper on but no Hall pulse for this long -> valve shut + fault
# ------------------------------------------------------------------------------------------------


def clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


class Turret:
    def __init__(self, hw=True):
        self.pan_cmd = self.tilt_cmd = 0.0
        self.pan_goal = self.tilt_goal = 0.0
        self.last_rx = time.ticks_ms()
        self.faults = set()
        self.buf = b""
        self.mode = "NOLINK"
        self.raw = False
        self.valve_open = False
        self.valve_until = 0
        self.valve_opened_at = 0
        self.last_close = time.ticks_add(time.ticks_ms(), -MIN_OFF_MS)
        self.bursts = []                 # [start_ms, duration_ms] for the rolling budget
        self.chop_duty = 0
        self.hall_count = 0
        self.last_hall = time.ticks_ms()
        self.chop_hz = 0.0
        self._hall_t = time.ticks_ms()
        self._hall_n = 0
        self.refusal = "-"
        self.last_status = time.ticks_ms()
        self.last_loop = time.ticks_ms()
        if hw:
            self._init_hw()

    # ---------------------------------------------------------------- hardware
    def _init_hw(self):
        self.uart = UART(0, baudrate=115200, tx=Pin(0), rx=Pin(1))
        self.pan_pwm = PWM(Pin(2))
        self.tilt_pwm = PWM(Pin(3))
        self.pan_pwm.freq(50)
        self.tilt_pwm.freq(50)
        self.valve = Pin(6, Pin.OUT, value=0)
        self.chopper = PWM(Pin(7))
        self.chopper.freq(20000)
        self.chopper.duty_u16(0)
        self.hall = Pin(10, Pin.IN)            # external 10k pull-up to 3V3
        self.hall.irq(trigger=Pin.IRQ_FALLING, handler=self._on_hall)
        self.tilt_stop = Pin(11, Pin.IN, Pin.PULL_UP)
        self.led = Pin(15, Pin.OUT, value=0)
        self.adc_motion = ADC(26)
        self.adc_water = ADC(27)
        self.wdt = WDT(timeout=2000)

    def _on_hall(self, _pin):
        self.hall_count += 1
        self.last_hall = time.ticks_ms()

    def rail_v(self, adc):
        return adc.read_u16() * 3.3 / 65535 * DIVIDER

    def write_servo(self, pwm, us):
        pwm.duty_ns(int(clamp(us, 500, 2500)) * 1000)

    # ---------------------------------------------------------------- water rules
    def budget_used(self, now):
        used = 0
        for s, d in self.bursts:
            if time.ticks_diff(now, s) < BUDGET_WINDOW_MS:
                used += d
        if self.valve_open:
            used += time.ticks_diff(now, self.valve_opened_at)
        return used

    def fire_refusal(self, now, motion_live, water_live, link_ok):
        """Reason the valve may NOT open right now, or None if it may."""
        if self.faults:
            return "fault"
        if self.raw:
            return "raw_mode"
        if not link_ok:
            return "no_link"
        if not motion_live:
            return "estop"
        if not water_live:
            return "key_off"
        if self.tilt_cmd > TILT_MAX + 0.05:
            return "tilt_high"
        if abs(self.tilt_cmd - self.tilt_goal) > ARRIVE_DEG or abs(self.pan_cmd - self.pan_goal) > ARRIVE_DEG:
            return "moving"
        if time.ticks_diff(now, self.last_close) < MIN_OFF_MS:
            return "cooldown"
        if BUDGET_MS - self.budget_used(now) < 200:
            return "budget"
        return None

    def open_valve(self, now, ms, motion_live, water_live, link_ok):
        if self.valve_open:
            return
        why = self.fire_refusal(now, motion_live, water_live, link_ok)
        if why:
            self.refusal = why
            return
        ms = min(int(ms), BURST_MAX_MS, BUDGET_MS - self.budget_used(now))
        self.valve_open = True
        self.valve_opened_at = now
        self.valve_until = time.ticks_add(now, ms)
        self.refusal = "-"

    def close_valve(self, now):
        if self.valve_open:
            self.bursts.append([self.valve_opened_at, time.ticks_diff(now, self.valve_opened_at)])
            self.last_close = now
        self.valve_open = False
        # forget bursts that have left the budget window
        self.bursts = [b for b in self.bursts if time.ticks_diff(now, b[0]) < BUDGET_WINDOW_MS]

    # ---------------------------------------------------------------- messages from the Pi
    def handle(self, line, now, motion_live, water_live):
        p = line.split(",")
        cmd = p[0]
        if cmd == "A" and len(p) >= 3:
            self.pan_goal = clamp(float(p[1]), PAN_MIN, PAN_MAX)
            self.tilt_goal = clamp(float(p[2]), TILT_MIN, TILT_MAX)
            self.last_rx = now
            self.raw = False
        elif cmd == "R" and len(p) >= 3:
            if water_live:
                self.faults.add("raw_refused_water_live")
            else:
                self.raw = True
                self.last_rx = now
                self.close_valve(now)
                self.write_servo(self.pan_pwm, int(p[1]))
                self.write_servo(self.tilt_pwm, int(p[2]))
        elif cmd == "F" and len(p) >= 2:
            link_ok = time.ticks_diff(now, self.last_rx) < HEARTBEAT_MS
            self.open_valve(now, float(p[1]), motion_live, water_live, link_ok)
        elif cmd == "X":
            self.close_valve(now)
        elif cmd == "P" and len(p) >= 2:
            self.chop_duty = int(clamp(float(p[1]), 0, 100))
        elif cmd == "C":
            if not water_live:
                self.faults.clear()

    # ---------------------------------------------------------------- one control-loop pass
    def tick(self, now, motion_live, water_live, tilt_stop_closed, rx_lines=()):
        dt = time.ticks_diff(now, self.last_loop) / 1000.0
        self.last_loop = now
        for line in rx_lines:
            try:
                self.handle(line, now, motion_live, water_live)
            except Exception:
                self.faults.add("bad_msg")

        link_ok = time.ticks_diff(now, self.last_rx) < HEARTBEAT_MS
        if water_live and not motion_live:
            self.faults.add("water_rail_without_motion")
        if tilt_stop_closed and self.tilt_cmd < TILT_MAX - 1.0:
            self.faults.add("tilt_stop_hit")
        if self.valve_open and self.chop_duty > 0 and \
                time.ticks_diff(now, self.last_hall) > CHOPPER_STALL_MS and \
                time.ticks_diff(now, self.valve_opened_at) > CHOPPER_STALL_MS:
            self.faults.add("chopper_stall")

        if self.raw:
            self.mode = "RAW" if link_ok else "NOLINK"
        else:
            if self.faults:
                self.mode = "FAULT"
                self.tilt_goal = clamp(min(self.tilt_goal, 0.0), TILT_MIN, TILT_MAX)
            elif not link_ok:
                self.mode = "NOLINK"
                self.pan_goal, self.tilt_goal = self.pan_cmd, self.tilt_cmd
            else:
                self.mode = "OK"
            step = SLEW_DEG_S * dt
            self.pan_cmd = clamp(self.pan_cmd + clamp(self.pan_goal - self.pan_cmd, -step, step), PAN_MIN, PAN_MAX)
            self.tilt_cmd = clamp(self.tilt_cmd + clamp(self.tilt_goal - self.tilt_cmd, -step, step),
                                  TILT_MIN, TILT_MAX)

        # The valve stays open only while EVERY condition still holds.
        if self.valve_open:
            still = (not self.faults and not self.raw and link_ok and motion_live and water_live
                     and self.tilt_cmd <= TILT_MAX + 0.05)
            if not still or time.ticks_diff(now, self.valve_until) >= 0:
                self.close_valve(now)

        if time.ticks_diff(now, self._hall_t) >= 250:
            self.chop_hz = (self.hall_count - self._hall_n) * 1000.0 / time.ticks_diff(now, self._hall_t)
            self._hall_n, self._hall_t = self.hall_count, now
        return link_ok

    def status_line(self, now, vm, vw, tilt_stop_closed):
        cool = max(0, MIN_OFF_MS - time.ticks_diff(now, self.last_close))
        return "S,%s,%.2f,%.2f,%.1f,%.1f,%d,%s,%d,%d,%d,%.1f,%s\n" % (
            self.mode, self.pan_cmd, self.tilt_cmd, vm, vw, 1 if tilt_stop_closed else 0,
            "|".join(sorted(self.faults)) or "-", 1 if self.valve_open else 0,
            max(0, BUDGET_MS - self.budget_used(now)), cool, self.chop_hz, self.refusal)

    # ---------------------------------------------------------------- real hardware loop
    def run(self):
        while True:
            self.wdt.feed()
            now = time.ticks_ms()
            lines = []
            if self.uart.any():
                self.buf += self.uart.read()
                while b"\n" in self.buf:
                    line, self.buf = self.buf.split(b"\n", 1)
                    lines.append(line.decode().strip())
                if len(self.buf) > 256:
                    self.buf = b""
            vm, vw = self.rail_v(self.adc_motion), self.rail_v(self.adc_water)
            motion_live, water_live = vm > RAIL_LIVE_V, vw > RAIL_LIVE_V
            stop_closed = self.tilt_stop.value() == 0
            self.tick(now, motion_live, water_live, stop_closed, lines)

            if motion_live and not self.raw:
                self.write_servo(self.pan_pwm, PAN_CENTER_US + self.pan_cmd * PAN_US_PER_DEG)
                self.write_servo(self.tilt_pwm, TILT_CENTER_US + self.tilt_cmd * TILT_US_PER_DEG)
            self.valve.value(1 if self.valve_open else 0)
            chop_on = self.valve_open and self.chop_duty > 0 and water_live
            self.chopper.duty_u16(int(self.chop_duty * 655.35) if chop_on else 0)
            self.led.value(1 if water_live else 0)

            if time.ticks_diff(now, self.last_status) >= 100:
                self.last_status = now
                self.uart.write(self.status_line(now, vm, vw, stop_closed))
            time.sleep_ms(5)


if __name__ == "__main__":
    Turret().run()
