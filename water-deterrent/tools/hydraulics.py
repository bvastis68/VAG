"""Hydraulics estimator for the water deterrent bench prototype (Prompt 2).

Estimates flow, jet speed, reach and water-hammer surge for smooth-bore nozzles on
house pressure. These are ESTIMATES. The backyard test in outputs/02-hydraulics.md
is the ground truth; feed measured values back in via the CONFIG block.

Run:        python3 hydraulics.py
Calibrate:  python3 hydraulics.py calibrate <static psi> <gauge B psi while flowing> <flow L/min>
"""
import math

# ---------------- CONFIG (edit with measured values) ----------------
RHO_W = 1000.0          # kg/m^3
RHO_A = 1.2             # kg/m^3
G = 9.81
PSI = 6894.76           # Pa per psi
GPM = 6.309e-5          # m^3/s per US gpm
CD_NOZZLE = 0.96        # discharge coefficient, smooth-bore tip
K_SUPPLY = 0.15         # psi per gpm^2: service line + hose + regulator droop + valve (est.)
MOUNT_H = 1.2           # m, nozzle height above ground
CD_DROP = 0.5           # drag coefficient of broken-up jet "slugs"
SHIELD = 0.7            # fraction of drag felt (est.; 0.45-1.0 band gives roughly +-15% at flat angles)
NOZZLES_IN = [1/8, 3/16, 1/4, 5/16, 3/8]
PRESSURES = [40, 50, 60, 80]  # psi static at the hose bib
# ---------------------------------------------------------------------


def nozzle_operating_point(p_static_psi, d_in):
    """Solve P_nozzle = P_static - K*Q^2 with Q = Cd*A*sqrt(2P/rho)."""
    a = math.pi * (d_in * 0.0254) ** 2 / 4
    p = p_static_psi
    for _ in range(100):
        q = CD_NOZZLE * a * math.sqrt(2 * p * PSI / RHO_W)
        p_new = p_static_psi - K_SUPPLY * (q / GPM) ** 2
        p = 0.5 * p + 0.5 * max(p_new, 1.0)
    q = CD_NOZZLE * a * math.sqrt(2 * p * PSI / RHO_W)
    v = q / a / CD_NOZZLE * 0.98  # jet velocity (velocity coefficient ~0.98)
    return p, q / GPM, q * 60000, v


def reach(v, d_in, angle_deg, h0=MOUNT_H, dt=0.001):
    """Horizontal distance where the stream lands (y=0). Droplet model, D = 1.89 d."""
    d_drop = 1.89 * d_in * 0.0254
    k = SHIELD * 0.75 * (RHO_A / RHO_W) * CD_DROP / d_drop  # 1/m
    th = math.radians(angle_deg)
    x, y, vx, vy = 0.0, h0, v * math.cos(th), v * math.sin(th)
    while y > 0:
        sp = math.hypot(vx, vy)
        vx -= k * sp * vx * dt
        vy -= (G + k * sp * vy) * dt
        x += vx * dt
        y += vy * dt
    return x


def max_reach(v, d_in):
    return max((reach(v, d_in, a), a) for a in range(0, 46, 1))


def hammer(q_lps, pipe_id_m=0.0209, wave_speed=1200.0):
    """Joukowsky surge for instant closure: dP = rho * a * dv."""
    vel = q_lps / 1000 / (math.pi * pipe_id_m ** 2 / 4)
    return vel, RHO_W * wave_speed * vel / PSI


def calibrate_k(p_static_psi, p_nozzle_flowing_psi, flow_lpm):
    """Supply loss coefficient from a backyard test: gauge B reading while flowing + bucket flow."""
    gpm = flow_lpm / 3.785
    return (p_static_psi - p_nozzle_flowing_psi) / gpm ** 2


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 5 and sys.argv[1] == "calibrate":
        k = calibrate_k(*map(float, sys.argv[2:]))
        print(f"K_SUPPLY = {k:.3f}  (edit the CONFIG block, then rerun)")
        raise SystemExit
    print("Reach in metres from a 1.2 m mount. 'surge psi' = worst case, instant close, rigid copper.")
    print(f"{'noz':>6} {'Pstat':>5} {'Pnoz':>5} {'gpm':>5} {'L/min':>6} {'v m/s':>6} "
          f"{'0deg':>5} {'+5deg':>6} {'+10':>5} {'max(angle)':>11} {'pipe v':>6} {'surge psi':>9}")
    for d in NOZZLES_IN:
        for p in PRESSURES:
            pn, gpm, lpm, v = nozzle_operating_point(p, d)
            r0, r5, r10 = reach(v, d, 0), reach(v, d, 5), reach(v, d, 10)
            rm, am = max_reach(v, d)
            pv, surge = hammer(lpm / 60)
            print(f"{d:6.4f} {p:5d} {pn:5.1f} {gpm:5.1f} {lpm:6.1f} {v:6.1f} "
                  f"{r0:5.1f} {r5:6.1f} {r10:5.1f} {rm:6.1f}({am:2d}) {pv:6.2f} {surge:9.0f}")
        print()
