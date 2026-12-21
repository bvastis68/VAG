# Pico 2 safety controller firmware, MicroPython. Prompt 5 version: servo control + limits + heartbeat.
# Prompt 6 extends this file with the valve, chopper and the burst/cooldown rules.
#
# Flash from a LAPTOP (never from the turret Pi): install MicroPython for Pico 2, then copy this file as
# main.py with Thonny or `mpremote cp main.py :main.py`. In service the Pico's USB port stays unplugged.
#
# The numbers in this block are the SAFETY LIMITS. They live only here, edited by hand.
from machine import ADC, PWM, UART, WDT, Pin
import time

# ---- hand-edited calibration + limits (from `calibrate.py servo`) ----
PAN_CENTER_US = 1500
PAN_US_PER_DEG = 11.11
TILT_CENTER_US = 1500
TILT_US_PER_DEG = 11.11
PAN_MIN, PAN_MAX = -60.0, 60.0
TILT_MIN, TILT_MAX = -12.0, 5.5          # mechanical stop is +6.0 deg
SLEW_DEG_S = 150.0
HEARTBEAT_MS = 500
RAIL_LIVE_V = 9.0                        # a rail above this voltage counts as live
DIVIDER = (22.0 + 6.8) / 6.8
# ----------------------------------------------------------------------

uart = UART(0, baudrate=115200, tx=Pin(0), rx=Pin(1))
pan_pwm = PWM(Pin(2))
tilt_pwm = PWM(Pin(3))
pan_pwm.freq(50)
tilt_pwm.freq(50)
valve = Pin(6, Pin.OUT, value=0)         # Prompt 6 drives this. Always 0 in this version.
chopper = PWM(Pin(7))
chopper.freq(20000)
chopper.duty_u16(0)
tilt_stop = Pin(11, Pin.IN, Pin.PULL_UP)  # microswitch closes (reads 0) at the +6 deg stop
led = Pin(15, Pin.OUT, value=0)
adc_motion = ADC(26)
adc_water = ADC(27)
wdt = WDT(timeout=2000)                   # firmware hang -> reset -> outputs default OFF

pan_cmd = 0.0
tilt_cmd = 0.0
pan_goal = 0.0
tilt_goal = 0.0
last_rx = time.ticks_ms()
faults = set()
buf = b""
mode = "NOLINK"


def clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


def rail_v(adc):
    return adc.read_u16() * 3.3 / 65535 * DIVIDER


def write_servo(pwm, us):
    pwm.duty_ns(int(clamp(us, 500, 2500)) * 1000)


def handle(line):
    global pan_goal, tilt_goal, last_rx, mode
    p = line.split(",")
    water_live = rail_v(adc_water) > RAIL_LIVE_V
    if p[0] == "A" and len(p) >= 3:
        pan_goal = clamp(float(p[1]), PAN_MIN, PAN_MAX)
        tilt_goal = clamp(float(p[2]), TILT_MIN, TILT_MAX)
        last_rx = time.ticks_ms()
    elif p[0] == "R" and len(p) >= 3:
        if water_live:
            faults.add("raw_refused_water_live")
        else:
            mode = "RAW"
            write_servo(pan_pwm, int(p[1]))
            write_servo(tilt_pwm, int(p[2]))
            last_rx = time.ticks_ms()
    elif p[0] == "C":
        if not water_live:
            faults.clear()


last_status = time.ticks_ms()
last_loop = time.ticks_ms()
while True:
    wdt.feed()
    now = time.ticks_ms()
    dt = time.ticks_diff(now, last_loop) / 1000.0
    last_loop = now

    if uart.any():
        buf += uart.read()
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            try:
                handle(line.decode().strip())
            except Exception:
                faults.add("bad_msg")
        if len(buf) > 256:
            buf = b""

    link_ok = time.ticks_diff(now, last_rx) < HEARTBEAT_MS
    motion_live = rail_v(adc_motion) > RAIL_LIVE_V
    water_live = rail_v(adc_water) > RAIL_LIVE_V
    if water_live and not motion_live:
        faults.add("water_rail_without_motion")    # impossible unless K2 is welded or miswired
    if tilt_stop.value() == 0 and tilt_cmd < TILT_MAX - 1.0:
        faults.add("tilt_stop_hit")                # the nozzle is at the stop but we didn't command it

    if mode != "RAW":
        if faults:
            mode = "FAULT"
            tilt_goal = clamp(min(tilt_goal, 0.0), TILT_MIN, TILT_MAX)
        elif not link_ok:
            mode = "NOLINK"                        # hold position; valve stays off
            pan_goal, tilt_goal = pan_cmd, tilt_cmd
        else:
            mode = "OK"
        step = SLEW_DEG_S * dt
        pan_cmd += clamp(pan_goal - pan_cmd, -step, step)
        tilt_cmd += clamp(tilt_goal - tilt_cmd, -step, step)
        tilt_cmd = clamp(tilt_cmd, TILT_MIN, TILT_MAX)
        pan_cmd = clamp(pan_cmd, PAN_MIN, PAN_MAX)
        if motion_live:
            write_servo(pan_pwm, PAN_CENTER_US + pan_cmd * PAN_US_PER_DEG)
            write_servo(tilt_pwm, TILT_CENTER_US + tilt_cmd * TILT_US_PER_DEG)
    elif not link_ok:
        mode = "NOLINK"

    valve.value(0)
    led.value(1 if water_live else 0)

    if time.ticks_diff(now, last_status) >= 100:
        last_status = now
        uart.write("S,%s,%.2f,%.2f,%.1f,%.1f,%d,%s\n" % (
            mode, pan_cmd, tilt_cmd, rail_v(adc_motion), rail_v(adc_water),
            1 if tilt_stop.value() == 0 else 0, "|".join(sorted(faults)) or "-"))
    time.sleep_ms(5)
