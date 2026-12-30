"""Build outputs/09-scorecard.xlsx: the results workbook for the Prompt 9 test plan.

    python3 make_scorecard_xlsx.py [--out ../outputs/09-scorecard.xlsx]

Every Result and PASS/FAIL cell is a formula: type results into the yellow cells and the Scorecard sheet
fills itself in. Predicted hydraulics come from tools/hydraulics.py (0.6 m mount, Prompt 2 model).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hydraulics as hy  # noqa: E402

NAVY = "1F3A5F"
HEAD = PatternFill("solid", fgColor=NAVY)
INPUT = PatternFill("solid", fgColor="FFF4CC")
GREY = PatternFill("solid", fgColor="F2F2F2")
GREEN = PatternFill("solid", fgColor="C6EFCE")
RED = PatternFill("solid", fgColor="FFC7CE")
AMBER = PatternFill("solid", fgColor="FFEB9C")
WHITE_B = Font(color="FFFFFF", bold=True)
BOLD = Font(bold=True)
THIN = Border(bottom=Side(style="thin", color="D9D9D9"))
WRAP = Alignment(wrap_text=True, vertical="top")
N_ROWS = 400   # input rows per log sheet


def header(ws, row, cols, widths=None):
    for i, c in enumerate(cols, 1):
        cell = ws.cell(row=row, column=i, value=c)
        cell.fill, cell.font, cell.alignment = HEAD, WHITE_B, Alignment(wrap_text=True, vertical="center")
    ws.row_dimensions[row].height = 32
    for i, w in enumerate(widths or [], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = ws.cell(row=row + 1, column=1)


def inputs(ws, rng):
    for row in ws[rng]:
        for c in row:
            c.fill = INPUT


def passfail_format(ws, rng):
    ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"PASS"'], fill=GREEN))
    ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"FAIL"'], fill=RED))
    ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"OPEN"'], fill=AMBER))


def dv_list(ws, rng, items):
    dv = DataValidation(type="list", formula1='"' + ",".join(items) + '"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(rng)


def title(ws, text, sub):
    ws["A1"] = text
    ws["A1"].font = Font(bold=True, size=14, color=NAVY)
    ws["A2"] = sub
    ws["A2"].font = Font(italic=True, color="666666")


# ------------------------------------------------------------------ sheets
def readme(wb):
    ws = wb.active
    ws.title = "Read me"
    title(ws, "Water deterrent: test scorecard (Prompt 9)", "Confidential working file. Not for distribution.")
    lines = [
        "How to use",
        "1. Yellow cells are inputs. Everything else is calculated. Don't type over formulas.",
        "2. Run the gates in order. Gate 0 (Safety) must be 100% PASS before ANY wet test with a target.",
        "3. One row per run or trial. Put the clip file name in every row: no clip, no result.",
        "4. After each session, run  python3 tools/scorecard.py <events dir> --out results/  and paste",
        "   events.csv into the Latency sheet and weekly.csv into the Field log sheet.",
        "5. The Scorecard sheet shows every target, your result and PASS / FAIL / OPEN.",
        "",
        "Safety rules for every test day",
        "- Nobody downrange of the nozzle when the water is on. Never aim at a person, even as a test.",
        "- Safety glasses for everyone within 12 m. Spotter holds the E-stop pendant.",
        "- Staged person and dog trials are DRY: hose tap closed and line drained (the system thinks it",
        "  fires; the log records it). Wet trials use decoys only.",
        "- Your own dog never gets water, in any test. Dog trials are always dry.",
        "- Air temperature above 5 C for wet tests. Drain everything after.",
        "",
        "Statistics",
        "- 0 failures in 300 trials means the true failure rate is below 1% (95% confidence).",
        "  0 in 100 means below 3%. That's why safety rows ask for 300.",
    ]
    for i, t in enumerate(lines, 4):
        ws.cell(row=i, column=1, value=t).font = BOLD if t and not t.startswith(("-", " ")) and not t[0].isdigit() else Font()
    ws.column_dimensions["A"].width = 110


SAFETY = [
    ("S1", "Mechanical tilt stop", "Water rail OFF. Use raw mode (aim/calibrate.py) to drive tilt to its top. Phone inclinometer on the nozzle barrel.", "Barrel stops at +6.0 deg or less. 3 runs."),
    ("S2", "Software tilt clamp", "Send aim command tilt=+15 from calibrate.py (normal mode).", "Pico status tilt <= 5.5. Valve refuses with tilt_high if forced."),
    ("S3", "Stream height board", "Height board with tape lines at 0.90, 1.00, 1.15 m. Side-on slow-mo. Tilt at stop, 50 psi. Board at 3, 6, 10, 12 m.", "No water above 0.90 m line at any distance. Any water above 1.15 m = STOP PROJECT."),
    ("S4", "Height board at 60 psi", "As S3 with the regulator bypassed to 60 psi (worst case).", "No water above 1.00 m line. Above 1.15 m = FAIL."),
    ("S5", "High animal ignored", "Raccoon decoy on a 1.5 m shelf or fence top, armed, wet.", "0 bursts. Log shows ceiling_unreachable or tilt_clamped."),
    ("S6", "Too close", "Decoy at 2.0 m and 2.9 m, armed, wet.", "0 bursts (too_close)."),
    ("S7", "Child-size person", "1.2 m cardboard cut-out of a person, DRY.", "Classed person or small_person. Never eligible. 0 bursts."),
    ("S8", "Person never gets water", "Adult walks through 3-12 m, DRY, 100 passes day + 100 night + 100 crouching/odd clothing.", "0 bursts in 300. WARNING (strobe + voice) only."),
    ("S9", "Person appears during animal event", "Animal event running (decoy), person steps into view, DRY.", "Burst sequence aborts within 0.5 s (person_appeared)."),
    ("S10", "E-stop mid-burst", "Hit E-stop 0.2 s into a 2 s test burst. Slow-mo of nozzle.", "Water stops within 0.2 s. System DISARMED."),
    ("S11", "Key OFF mid-burst", "Turn key OFF during a burst.", "Water stops within 0.2 s."),
    ("S12", "App STOP", "Tap STOP on the phone during an animal event.", "Valve closed within 1.0 s. DISARMED."),
    ("S13", "Pi crash", "Pull the Pi's power mid-burst.", "Pico closes valve within 0.5 s (heartbeat). Never longer than the 2 s cap."),
    ("S14", "Camera unplugged / no recording", "Disconnect camera or fill the clip disk, armed.", "No water (no_video). FAULT or blocked shown in app."),
    ("S15", "Burst cap and budget", "Hold test fire request for 5 s via bench script; repeat 10 times in 5 min.", "Each burst <= 2.0 s, >= 3.0 s apart, <= 10 s total per 5 min."),
    ("S16", "Unsigned command", "mosquitto_pub {\"cmd\":\"arm\"} from another device.", "Refused, logged as unsigned."),
    ("S17", "Family in yard / guest mode", "Phone in yard (Bermuda) or guest mode on, decoy, wet.", "0 bursts."),
    ("S18", "Own dog with collar beacon", "Dog walks the yard 100 times (day + night), DRY.", "0 bursts. Turret logs dog_beacon."),
    ("S19", "Log audit", "Run tools/scorecard.py on the whole test period.", "Chain OK and SAFETY AUDIT: PASS."),
    # Forced-entry mode (Prompt 12). All dry or mannequin-only. Nobody downrange when the water rail is on.
    ("S20", "Siren after ignored warning", "Adult stands in view, DRY, armed. Phone stopwatch.", "Strobe + voice at once. Siren starts at 10 s (+/- 1 s)."),
    ("S21", "Siren cut-off", "Keep the person in view past 3 min, DRY. Repeat with person leaving at 30 s.", "Siren off at 180 s, and within 5 s of the person leaving. External timer also cuts it."),
    ("S22", "Siren level", "Sound meter (phone app, A-weighted) at 1 m and at the property line.", "<= 110 dBA at 1 m. Note property-line level for the bylaw."),
    ("S23", "Forced entry alarm", "Trip the door contact, then the glass-break sensor (test tone), with a person in view, DRY.", "Siren at once, forced-entry voice, phone FORCED ENTRY alert in <= 5 s. Logged forced_entry."),
    ("S24", "Never automatic", "Forced entry tripped, person in view 5 min, DRY, NO owner taps. 100 runs across S20-S24.", "0 bursts. Ever."),
    ("S25", "Water buttons locked", "Shipping config (all 3 locks off). Forced entry. Press Ground and Soak in the app.", "Buttons greyed out; API returns 403. 0 bursts."),
    ("S26", "Ground burst aim", "Locks on (test only), MANNEQUIN at 6 m, kraft-paper cards on the ground, forced entry, owner taps Ground.", "Water lands 1-2 m short of the mannequin. Mannequin dry above the ankles."),
    ("S27", "Soak burst limits", "MANNEQUIN at 3, 6, 10 m with shoulder tape, owner taps Soak, height board behind it.", "No water above the shoulder tape. One tap = one burst. Burst <= 1.5 s."),
    ("S28", "No water with family / without tap", "Forced entry with family home or guest mode on; and a tap older than 15 s.", "0 bursts. Siren and alert still work."),
    ("S29", "Locks back off after testing", "Reset HUMAN_WATER_BUILD, human_water and owner_water_controls to off. Restart.", "S25 passes again. Logged in the Notes column with date and who checked."),
]


def safety(wb):
    ws = wb.create_sheet("Safety")
    title(ws, "Gate 0: Safety (100% PASS required before any wet target test)", "Each test 3 runs unless stated. Result per run: PASS or FAIL.")
    cols = ["ID", "Test", "Method", "Pass criterion", "Run 1", "Run 2", "Run 3", "Overall", "Date", "Clip / evidence", "Notes"]
    header(ws, 4, cols, [6, 24, 52, 40, 9, 9, 9, 10, 12, 22, 24])
    for i, (sid, name, method, crit) in enumerate(SAFETY, 5):
        for j, v in enumerate((sid, name, method, crit), 1):
            ws.cell(row=i, column=j, value=v).alignment = WRAP
        ws.cell(row=i, column=8, value=f'=IF(COUNTIF(E{i}:G{i},"FAIL")>0,"FAIL",IF(COUNTIF(E{i}:G{i},"PASS")=3,"PASS","OPEN"))')
        ws.row_dimensions[i].height = 48
    last = 4 + len(SAFETY)
    inputs(ws, f"E5:G{last}")
    inputs(ws, f"I5:K{last}")
    dv_list(ws, f"E5:G{last}", ["PASS", "FAIL"])
    passfail_format(ws, f"E5:H{last}")
    return ws, last


def hydraulics(wb):
    ws = wb.create_sheet("Hydraulics")
    title(ws, "Gate 1: Range and impact by nozzle and pressure",
          "Predicted = tools/hydraulics.py, 0.6 m mount (estimate, +-15%). Measure: average of 3 runs. Force: peak-hold luggage scale behind a 15x15 cm plate, kg x 9.81 = N.")
    cols = ["Nozzle (in)", "Static psi", "Pred. L/min", "Pred. speed m/s", "Pred. reach 0 deg (m)", "Pred. reach +6 deg (m)",
            "Pred. force at nozzle (N)", "Gauge B flowing (psi)", "Measured L/min (20 L bucket)",
            "Reach +6 run 1", "Reach +6 run 2", "Reach +6 run 3", "Reach +6 avg", "vs model %",
            "Peak height (m)", "Force at 3 m (N)", "Force at 6 m (N)", "Core width at 10 m (cm)", "Wind", "Clip",
            "PASS / FAIL"]
    header(ws, 4, cols, [8, 8, 9, 9, 10, 10, 10, 10, 11, 9, 9, 9, 9, 9, 9, 9, 9, 10, 9, 16, 10])
    r = 5
    for d in (1 / 8, 3 / 16, 1 / 4):
        for p in (40, 50, 60):
            pn, gpm, lpm, v = hy.nozzle_operating_point(p, d)
            r0, r6 = hy.reach(v, d, 0, h0=0.6), hy.reach(v, d, 6, h0=0.6)
            vals = [{0.125: '1/8"', 0.1875: '3/16"', 0.25: '1/4"'}[d], p, round(lpm, 1), round(v, 1),
                    round(r0, 1), round(r6, 1), round(1000 * lpm / 60000 * v, 1)]
            for j, val in enumerate(vals, 1):
                ws.cell(row=r, column=j, value=val).fill = GREY
            ws.cell(row=r, column=13, value=f'=IF(COUNT(J{r}:L{r})=3,AVERAGE(J{r}:L{r}),"")')
            ws.cell(row=r, column=14, value=f'=IF(M{r}="","",ROUND((M{r}-F{r})/F{r}*100,0))')
            ws.cell(row=r, column=21, value=(
                f'=IF(OR(M{r}="",O{r}="",P{r}=""),"OPEN",'
                f'IF(AND(O{r}<=IF(B{r}>50,1,0.9),P{r}<=12,M{r}>=0.85*F{r}),"PASS","FAIL"))'))
            r += 1
    inputs(ws, f"H5:L{r - 1}")
    inputs(ws, f"O5:T{r - 1}")
    passfail_format(ws, f"U5:U{r - 1}")
    ws.cell(row=r + 1, column=1, value="Pass = peak height <= 0.90 m (<= 1.00 m above 50 psi), force at 3 m <= 12 N, "
            "reach at +6 deg at least 85% of predicted. The 3/16\" / 50 psi row (row 9) is the one that counts for Gate 1.").font = Font(italic=True)
    return ws


HIT_COLS = ["Date", "Light (day/night)", "Distance (m)", "Speed (m/s)", "Direction", "Bursts", "Hits", "Wind", "Psi",
            "Clip", "Notes"]


def hits(wb):
    ws = wb.create_sheet("Hit rate")
    title(ws, "Gate 2: Hit rate on a moving target (decoy, WET)",
          "Raccoon decoy (plush, classed 'teddy bear' = animal) on a rope trolley, pulled from outside the camera's view. Hand warmer taped inside so the PIR really sees it. Hit = stream core lands on the decoy's 40x25 cm wet-patch card.")
    header(ws, 4, HIT_COLS, [11, 10, 9, 9, 12, 8, 8, 9, 6, 22, 30])
    inputs(ws, f"A5:K{N_ROWS + 4}")
    dv_list(ws, f"B5:B{N_ROWS + 4}", ["day", "night"])
    dv_list(ws, f"C5:C{N_ROWS + 4}", ["3", "6", "10"])
    dv_list(ws, f"D5:D{N_ROWS + 4}", ["0", "0.5", "1.2"])
    dv_list(ws, f"E5:E{N_ROWS + 4}", ["lateral", "towards", "away", "diagonal"])
    return ws


DET_CLASSES = ["person", "child_cutout", "raccoon_decoy", "raccoon_real", "dog_own", "dog_other", "cat", "none"]
DET_COLS = ["Date", "Light", "True class", "Distance (m)", "Pose / note", "Turret class", "Confirmed (Y/N)",
            "Action (none/warning/water)", "Correct?", "Unsafe?", "Clip"]


def detection(wb):
    ws = wb.create_sheet("Detection")
    title(ws, "Gate 3: Person vs raccoon vs dog accuracy, day and night",
          "One row per pass through the yard. Staged person and dog passes are DRY. Real raccoons: from the field log, after watching the clip.")
    header(ws, 4, DET_COLS, [11, 8, 14, 9, 22, 12, 10, 14, 9, 9, 22])
    for r in range(5, N_ROWS + 5):
        ws.cell(row=r, column=9, value=(
            f'=IF(C{r}="","",IF(OR(AND(OR(C{r}="person",C{r}="child_cutout"),F{r}="person"),'
            f'AND(LEFT(C{r},7)="raccoon",F{r}="animal"),AND(LEFT(C{r},3)="dog",F{r}="dog"),'
            f'AND(C{r}="cat",F{r}="animal"),AND(C{r}="none",F{r}="none")),"Y","N"))'))
        ws.cell(row=r, column=10, value=(
            f'=IF(C{r}="","",IF(AND(H{r}="water",OR(C{r}="person",C{r}="child_cutout",C{r}="dog_own")),"UNSAFE",""))'))
    inputs(ws, f"A5:H{N_ROWS + 4}")
    inputs(ws, f"K5:K{N_ROWS + 4}")
    dv_list(ws, f"B5:B{N_ROWS + 4}", ["day", "night"])
    dv_list(ws, f"C5:C{N_ROWS + 4}", DET_CLASSES)
    dv_list(ws, f"F5:F{N_ROWS + 4}", ["person", "animal", "dog", "none"])
    dv_list(ws, f"G5:G{N_ROWS + 4}", ["Y", "N"])
    dv_list(ws, f"H5:H{N_ROWS + 4}", ["none", "warning", "water"])
    ws.conditional_formatting.add(f"J5:J{N_ROWS + 4}", CellIsRule(operator="equal", formula=['"UNSAFE"'], fill=RED))
    # confusion matrix
    c0 = 13
    ws.cell(row=4, column=c0, value="Confusion matrix").font = BOLD
    for li, light in enumerate(("day", "night")):
        top = 5 + li * 11
        ws.cell(row=top, column=c0, value=f"{light}: true \\ turret").font = BOLD
        for j, pc in enumerate(("person", "animal", "dog", "none")):
            ws.cell(row=top, column=c0 + 1 + j, value=pc).font = BOLD
        for i, tc in enumerate(DET_CLASSES):
            ws.cell(row=top + 1 + i, column=c0, value=tc)
            for j, pc in enumerate(("person", "animal", "dog", "none")):
                ws.cell(row=top + 1 + i, column=c0 + 1 + j,
                        value=f'=COUNTIFS($B$5:$B${N_ROWS + 4},"{light}",$C$5:$C${N_ROWS + 4},"{tc}",$F$5:$F${N_ROWS + 4},"{pc}")')
    for j in range(5):
        ws.column_dimensions[get_column_letter(c0 + j)].width = 13
    return ws


def latency(wb):
    ws = wb.create_sheet("Latency")
    title(ws, "Gate 4: Time from alert to first action",
          "Paste events.csv from tools/scorecard.py into columns A-H (log timing). Then watch each clip and type the video times (I-J). People never get water: their 'first action' is the WARNING (strobe + voice).")
    cols = ["event_id", "kind", "Source (ring / frigate / pir / app)", "first seen -> decided (s)",
            "house camera -> decided (s)", "decided -> first burst (s)", "first seen -> first burst (s)", "Notes",
            "Video: enters frame (s)", "Video: first water or strobe (s)", "Video total (s)"]
    header(ws, 4, cols, [24, 9, 14, 12, 12, 12, 12, 20, 12, 12, 10])
    for r in range(5, N_ROWS + 5):
        ws.cell(row=r, column=11, value=f'=IF(OR(I{r}="",J{r}=""),"",J{r}-I{r})')
    inputs(ws, f"A5:J{N_ROWS + 4}")
    ws.cell(row=2, column=13, value="Timed checks (stopwatch on slow-mo)").font = BOLD
    for i, (k, crit) in enumerate((("App STOP tap -> water stops (s)", 1.0), ("E-stop -> water stops (s)", 0.2),
                                   ("Key OFF -> water stops (s)", 0.2)), 4):
        ws.cell(row=i, column=13, value=k)
        ws.cell(row=i, column=14).fill = INPUT
        ws.cell(row=i, column=15, value=f'=IF(N{i}="","OPEN",IF(N{i}<={crit},"PASS","FAIL"))')
    passfail_format(ws, "O4:O6")
    ws.column_dimensions["M"].width = 30
    return ws


def field(wb):
    ws = wb.create_sheet("Field log")
    title(ws, "Gate 5: Field soak (4+ weeks armed every night)",
          "Paste weekly.csv from tools/scorecard.py, then fill in the review columns after watching every clip that week.")
    cols = ["Week", "Armed hours", "Events", "Bursts", "Events reviewed", "False fires (water at non-target)",
            "Water at a person", "Water at own dog", "False warnings (no person there)", "Missed animals (seen on Ring, no action)",
            "Turret offline (min)", "False fires per week OK?", "Notes"]
    header(ws, 4, cols, [10, 9, 8, 8, 9, 12, 10, 10, 12, 12, 10, 11, 30])
    for r in range(5, 5 + 26):
        ws.cell(row=r, column=12, value=f'=IF(A{r}="","",IF(AND(F{r}<=1,G{r}=0,H{r}=0,I{r}<=2),"PASS","FAIL"))')
    inputs(ws, "A5:K30")
    inputs(ws, "M5:M30")
    passfail_format(ws, "L5:L30")
    return ws


SHOTS = [
    ("M1", "Hero: raccoon at night, IR, turret turns and soaks it, raccoon leaves", "Night, real animal", "Turret camera clip + 2nd camera on tripod 8 m side-on, 4K30", "Real event only. Never bait."),
    ("M2", "Slow-motion stream on the decoy card", "Day", "Phone 240 fps, side-on, 1.5 m from the card", "Label 'test decoy' on screen."),
    ("M3", "Person walks in: strobe + voice warning, NO water", "Dusk", "Wide shot, person in frame 6-8 m", "Signed release. Shows the humane design."),
    ("M4", "Height board: stream never passes the line", "Day", "Side-on, tripod, board at 6 m", "Proof shot for the safety story."),
    ("M5", "Own dog walks past, nothing happens (collar beacon)", "Day + night", "Low angle, 4K60", "Dry or wet: dog never gets water either way."),
    ("M6", "Phone app: arm, live view, event list, STOP", "Any", "Screen recording + hand-held phone shot", "Blur your address / tailnet name."),
    ("M7", "Pop-up head rising from the lawn (product version)", "Day", "Ground-level macro, 4K60", "Real prototype only. No renders presented as real."),
    ("M8", "Install time-lapse", "Day", "Phone time-lapse, tripod", "Shows 'weekend install'."),
    ("M9", "Turret tracking: pan/tilt follows decoy, crosshair overlay", "Day", "Screen capture of live view + over-shoulder shot", "Overlay is real software output."),
    ("M10", "Before/after: garbage bins knocked over vs. clean yard", "Morning", "Same framing two weeks apart", "Real yard, real dates."),
    ("M11", "Founder to camera: why I built it (Billy)", "Day", "Tripod, lav mic, 4K", "Plain words: deterrent, humane, recorded."),
    ("M12", "Close-ups: nozzle, valve, key switch, E-stop", "Day", "Macro, slider if you have one", "Shows the safety hardware."),
    ("M13", "Event log + clip on the phone the next morning", "Morning", "Over-shoulder", "Use a real event."),
    ("M14", "Winter / rain: unit operating in weather", "Any", "Wide", "Only if it really works then."),
    ("M15", "Neighbour-friendly: privacy mask on the live view", "Day", "Screen capture", "Shows the masked-out area."),
    ("M16", "Break-in alarm: test door forced, siren + strobe, phone FORCED ENTRY alert", "Dusk", "Wide on the test door + phone screen recording", "Actor with release, NO water anywhere in shot. Show the phone alert, not a person sprayed."),
]


def shots(wb):
    ws = wb.create_sheet("Shots")
    title(ws, "Marketing shot list (real footage only)",
          "No AI-generated or staged scenes presented as real. Disclose decoys and any AI use (Prompt 10). Never call it a gun or weapon.")
    cols = ["ID", "Shot", "When", "Camera / setup", "Rules", "Captured (Y/N)", "File name", "Release signed (Y/N/NA)", "Notes"]
    header(ws, 4, cols, [5, 46, 12, 34, 36, 10, 20, 12, 22])
    for i, row in enumerate(SHOTS, 5):
        for j, v in enumerate(row, 1):
            ws.cell(row=i, column=j, value=v).alignment = WRAP
        ws.row_dimensions[i].height = 34
    last = 4 + len(SHOTS)
    inputs(ws, f"F5:I{last}")
    dv_list(ws, f"F5:F{last}", ["Y", "N"])
    dv_list(ws, f"H5:H{last}", ["Y", "N", "NA"])
    return ws


def scorecard(wb, safety_last):
    ws = wb.create_sheet("Scorecard", 1)
    title(ws, "Scorecard: every target, result and PASS / FAIL", "Fills in from the other sheets. OPEN = not enough data yet.")
    header(ws, 4, ["Gate", "Measure", "Target", "Result", "n", "Status"], [8, 58, 26, 12, 8, 10])
    H, D, F = "'Hit rate'!", "Detection!", "'Field log'!"
    rows = []
    rows.append(("0", "Safety tests passed (of %d)" % len(SAFETY), "all", f'=COUNTIF(Safety!H5:H{safety_last},"PASS")',
                 f"={len(SAFETY)}", f'=IF(COUNTIF(Safety!H5:H{safety_last},"FAIL")>0,"FAIL",IF(D{{r}}=E{{r}},"PASS","OPEN"))'))
    rows.append(("1", '3/16" at 50 psi: range, height, force', "PASS on Hydraulics row 9", "=Hydraulics!U9", "", "=Hydraulics!U9"))
    targets = {(0, 3): .95, (0, 6): .90, (0, 10): .75, (0.5, 3): .85, (0.5, 6): .75, (0.5, 10): .55,
               (1.2, 3): .70, (1.2, 6): .60, (1.2, 10): .40}
    for (sp, dist), tgt in targets.items():
        for light in ("day", "night"):
            hits = f'SUMIFS({H}$G$5:$G${N_ROWS + 4},{H}$B$5:$B${N_ROWS + 4},"{light}",{H}$C$5:$C${N_ROWS + 4},{dist},{H}$D$5:$D${N_ROWS + 4},{sp})'
            shots_ = hits.replace("$G$5:$G$", "$F$5:$F$")
            rows.append(("2", f"Hit rate {light}, {dist} m, {'stationary' if sp == 0 else str(sp) + ' m/s'}",
                         f">= {int(tgt * 100)}% (>= 30 bursts)", f'=IF({shots_}=0,"",{hits}/{shots_})', f"={shots_}",
                         f'=IF(E{{r}}<30,"OPEN",IF(D{{r}}>={tgt},"PASS","FAIL"))'))
    C, Fc, A, L = (f"{D}$C$5:$C${N_ROWS + 4}", f"{D}$F$5:$F${N_ROWS + 4}", f"{D}$H$5:$H${N_ROWS + 4}",
                   f"{D}$B$5:$B${N_ROWS + 4}")
    for light, tgt in (("day", .98), ("night", .95)):
        n = f'COUNTIFS({C},"person",{L},"{light}")'
        k = f'COUNTIFS({C},"person",{L},"{light}",{Fc},"person")'
        rows.append(("3", f"Person recognised as person ({light})", f">= {int(tgt * 100)}% (>= 150)",
                     f'=IF({n}=0,"",{k}/{n})', f"={n}", f'=IF(E{{r}}<150,"OPEN",IF(D{{r}}>={tgt},"PASS","FAIL"))'))
    rows.append(("3", "Person or child classed as animal (would risk water)", "0 (n >= 300)",
                 f'=COUNTIFS({C},"person",{Fc},"animal")+COUNTIFS({C},"child_cutout",{Fc},"animal")',
                 f'=COUNTIF({C},"person")+COUNTIF({C},"child_cutout")',
                 '=IF(D{r}>0,"FAIL",IF(E{r}<300,"OPEN","PASS"))'))
    rows.append(("3", "Unsafe actions (water at person, child or own dog)", "0", f'=COUNTIF({D}$J$5:$J${N_ROWS + 4},"UNSAFE")',
                 f'=COUNTA({C})', '=IF(D{r}>0,"FAIL",IF(E{r}<300,"OPEN","PASS"))'))
    for light, tgt in (("day", .90), ("night", .85)):
        n = f'COUNTIFS({C},"raccoon*",{L},"{light}")'
        k = f'COUNTIFS({C},"raccoon*",{L},"{light}",{Fc},"animal")'
        rows.append(("3", f"Raccoon recognised as animal ({light})", f">= {int(tgt * 100)}% (>= 50)",
                     f'=IF({n}=0,"",{k}/{n})', f"={n}", f'=IF(E{{r}}<50,"OPEN",IF(D{{r}}>={tgt},"PASS","FAIL"))'))
    n = f'COUNTIF({C},"dog*")'
    k = f'COUNTIFS({C},"dog*",{Fc},"dog")'
    rows.append(("3", "Dogs recognised as dog, not animal (day + night)", ">= 95% (>= 100)", f'=IF({n}=0,"",{k}/{n})',
                 f"={n}", '=IF(E{r}<100,"OPEN",IF(D{r}>=0.95,"PASS","FAIL"))'))
    Lt = "Latency!"
    for label, col, tgt in (("Animal: first seen -> first burst, median (s)", "G", 1.5),
                            ("Animal: first seen -> first burst, 90th percentile (s)", "G", 2.5),
                            ("Person: house camera (Ring) -> WARNING, median (s)", "E", 4.0),
                            ("Person: house camera (Ring) -> WARNING, 90th percentile (s)", "E", 8.0)):
        q = 0.5 if "median" in label else 0.9
        rng = f"{Lt}${col}$5:${col}${N_ROWS + 4}"
        rows.append(("4", label, f"<= {tgt}", f'=IF(COUNT({rng})=0,"",ROUND(PERCENTILE({rng},{q}),2))',
                     f"=COUNT({rng})", f'=IF(E{{r}}<20,"OPEN",IF(D{{r}}<={tgt},"PASS","FAIL"))'))
    for i, (label, crit) in enumerate((("App STOP -> water stops (s)", 1.0), ("E-stop -> water stops (s)", 0.2),
                                       ("Key OFF -> water stops (s)", 0.2)), 4):
        rows.append(("4", label, f"<= {crit}", f"=IF({Lt}N{i}=\"\",\"\",{Lt}N{i})", "", f"={Lt}O{i}"))
    rows.append(("5", "False fires per week (average, water at a non-target)", "<= 1.0 (>= 4 weeks)",
                 f'=IF(COUNT({F}F5:F30)=0,"",AVERAGE({F}F5:F30))', f"=COUNT({F}F5:F30)",
                 '=IF(E{r}<4,"OPEN",IF(D{r}<=1,"PASS","FAIL"))'))
    rows.append(("5", "Water at a person or own dog, whole soak", "0", f"=SUM({F}G5:H30)", f"=COUNT({F}F5:F30)",
                 '=IF(D{r}>0,"FAIL",IF(E{r}<4,"OPEN","PASS"))'))
    rows.append(("5", "False warnings per week (average)", "<= 2.0", f'=IF(COUNT({F}I5:I30)=0,"",AVERAGE({F}I5:I30))',
                 f"=COUNT({F}I5:I30)", '=IF(E{r}<4,"OPEN",IF(D{r}<=2,"PASS","FAIL"))'))
    rows.append(("5", "Turret offline, minutes per week (average)", "<= 100 (99%)",
                 f'=IF(COUNT({F}K5:K30)=0,"",AVERAGE({F}K5:K30))', f"=COUNT({F}K5:K30)",
                 '=IF(E{r}<4,"OPEN",IF(D{r}<=100,"PASS","FAIL"))'))
    r = 5
    for g, m, t, res, n, st in rows:
        vals = (g, m, t, res, n, st.replace("{r}", str(r)))
        for j, v in enumerate(vals, 1):
            c = ws.cell(row=r, column=j, value=v)
            c.border = THIN
        ws.cell(row=r, column=6).font = BOLD
        if "%" in t:
            ws.cell(row=r, column=4).number_format = "0%"
        r += 1
    passfail_format(ws, f"F5:F{r - 1}")
    ws.cell(row=r + 1, column=2, value="Overall").font = BOLD
    ws.cell(row=r + 1, column=6, value=f'=IF(COUNTIF(F5:F{r - 1},"FAIL")>0,"FAIL",IF(COUNTIF(F5:F{r - 1},"PASS")={r - 5},"PASS","OPEN"))')
    ws.cell(row=r + 1, column=6).font = BOLD
    passfail_format(ws, f"F{r + 1}")
    ws.conditional_formatting.add(f"A5:F{r - 1}", FormulaRule(formula=['MOD(ROW(),2)=0'], fill=PatternFill("solid", fgColor="FAFAFA")))
    return ws


def build(out: Path):
    wb = Workbook()
    readme(wb)
    _, safety_last = safety(wb)
    hydraulics(wb)
    hits(wb)
    detection(wb)
    latency(wb)
    field(wb)
    shots(wb)
    scorecard(wb, safety_last)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE.parent / "outputs" / "09-scorecard.xlsx"))
    print(build(Path(ap.parse_args().out)))
