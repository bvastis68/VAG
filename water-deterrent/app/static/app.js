// Yard Deterrent phone app (Prompt 8). Plain JS, no libraries, no inline code (strict CSP).
"use strict";
const $ = (id) => document.getElementById(id);
let me = null;            // {user, role}
let st = null;            // last /api/state view
let es = null;            // EventSource
let liveOn = false;

// ------------------------------------------------------------ API
async function api(path, body) {
  const opt = body === undefined ? { credentials: "same-origin" } : {
    method: "POST", credentials: "same-origin",
    headers: { "Content-Type": "application/json", "X-Turret": "1" }, body: JSON.stringify(body),
  };
  const r = await fetch(path, opt);
  let data = {};
  try { data = await r.json(); } catch (e) { /* empty body */ }
  if (r.status === 401 && path !== "/api/login") { showLogin(); throw new Error("signed out"); }
  if (!r.ok) throw new Error(data.error || ("HTTP " + r.status));
  return data;
}
const cmd = (c, extra) => api("/api/cmd", Object.assign({ cmd: c }, extra || {}));

function toast(msg) { $("state-sub").textContent = msg; }

// ------------------------------------------------------------ sign in
function showLogin() {
  stopLive(); if (es) { es.close(); es = null; }
  $("main").hidden = true; $("login").hidden = false; $("login-pw").value = "";
}
async function showMain() {
  $("login").hidden = true; $("main").hidden = false;
  $("who").textContent = me.user + " (" + me.role + ")";
  document.querySelectorAll("[data-owner]").forEach((el) => { el.hidden = me.role !== "owner"; });
  connect(); loadEvents();
}
$("login-form").addEventListener("submit", async (e) => {
  e.preventDefault(); $("login-err").textContent = "";
  try {
    me = await api("/api/login", { user: $("login-user").value.trim(), password: $("login-pw").value });
    showMain();
  } catch (err) { $("login-err").textContent = err.message; }
});
$("logout").addEventListener("click", async () => { try { await api("/api/logout", {}); } catch (e) {} showLogin(); });

// ------------------------------------------------------------ live status (Server-Sent Events)
function connect() {
  if (es) es.close();
  es = new EventSource("/api/stream");
  es.addEventListener("state", (e) => render(JSON.parse(e.data)));
  es.addEventListener("log", () => { clearTimeout(connect.t); connect.t = setTimeout(loadEvents, 800); });
  es.onerror = async () => {          // network blip or signed out: check, then let EventSource retry
    try { await api("/api/me"); } catch (e) { /* showLogin already called on 401 */ }
  };
}

const NICE = {
  key_off: "key switch OFF", no_video: "no video recording", target_lost: "target lost",
  aim_not_on_target: "not aimed yet", aim_settling: "aim settling", family_in_yard: "family in yard",
  guest_mode: "guest mode", irrigation_running: "sprinklers running", person_in_frame: "person in view",
  gap: "pause between bursts", estop: "E-stop pressed", app_armed: "armed (disarm to test)",
  no_vision: "camera not reporting", aiming: "moving to test spot",
};
const nice = (r) => NICE[r] || r.replace(/^(vision|aim):/, "").replace(/_/g, " ");

function render(v) {
  st = v;
  const t = v.turret || {};
  const s = t.settings || {};
  $("offline").hidden = v.online; $("offline-age").textContent = v.age_s == null ? "?" : v.age_s;
  $("nokey").hidden = v.cmd_key || !me || me.role !== "owner";
  const state = v.online ? (t.state || "?") : "OFFLINE";
  const pill = $("state"); pill.textContent = t.test_active ? "TEST" : state; pill.className = "pill " + state;
  const sub = {
    DISARMED: "Not watching.", ARMED: "Watching the yard.", WARNING: "Person: strobe + voice warning (no water).",
    ANIMAL: "Animal: short bursts.", ENGAGE: "Engaging.", COOLDOWN: "Cooling down, then watching again.",
    FAULT: "Fault: valve held shut. Turn key OFF, then Clear fault.", OFFLINE: "",
  };
  if (!pill.dataset.msg) $("state-sub").textContent = sub[state] || "";
  fact("f-key", t.key_on ? "Key ON" : "Key OFF", t.key_on ? "ok" : "");
  fact("f-estop", t.estop ? "E-stop PRESSED" : "E-stop OK", t.estop ? "bad" : "ok");
  const vid = t.video || {};
  fact("f-video", vid.ok ? (vid.recording ? "Recording" : "Video ready") : "Video DOWN", vid.ok ? "ok" : "bad");
  fact("f-mode", s.engage_mode === "pulse" ? "Pulse" : "Stream", "");
  fact("f-animal", s.animal_mode === false ? "Animals OFF" : "Animals ON", "");
  const why = (t.water_blocked_by || []).filter((r) => r !== "target_lost");
  $("blocked-wrap").hidden = !why.length;
  $("blocked").replaceChildren(...why.map((r) => { const c = document.createElement("span"); c.className = "chip"; c.textContent = nice(r); return c; }));
  const house = [];
  if (t.family_home) house.push("family home"); if (t.family_in_yard) house.push("family in yard");
  if (t.guest_mode) house.push("guest mode"); if (t.irrigation_running) house.push("sprinklers on");
  $("house").textContent = house.length ? "House: " + house.join(" · ") : "";

  const owner = me && me.role === "owner", can = owner && v.online && v.cmd_key;
  $("btn-arm").disabled = !can || t.armed;
  $("btn-disarm").disabled = !v.online || (!t.armed && state === "DISARMED");
  $("btn-test").disabled = !can || state !== "DISARMED" || t.test_active;
  $("btn-clear").hidden = state !== "FAULT";
  const forced = !!t.forced_entry && (state === "WARNING" || state === "ENGAGE");
  $("forced-card").hidden = !forced;
  $("forced-status").textContent = (t.siren ? "Siren on. " : "") + "Recording. Police alert sent.";
  $("btn-ground").disabled = $("btn-soak").disabled = !can || !forced || !v.owner_water;
  $("water-off-note").hidden = !!v.owner_water;
  const idle = state === "DISARMED" || state === "ARMED";
  $("mode-stream").classList.toggle("on", s.engage_mode !== "pulse");
  $("mode-pulse").classList.toggle("on", s.engage_mode === "pulse");
  $("mode-stream").disabled = !can || !idle;
  $("mode-pulse").disabled = !can || !idle || !s.chopper_fitted;
  $("pulse-note").hidden = !!s.chopper_fitted;
  $("animal-toggle").setAttribute("aria-checked", s.animal_mode === false ? "false" : "true");
  $("animal-toggle").disabled = !can || !idle;
}
function fact(id, text, cls) { const el = $(id); el.textContent = text; el.className = "fact " + cls; }

function flash(msg) {
  const pill = $("state"); pill.dataset.msg = "1"; $("state-sub").textContent = msg;
  clearTimeout(flash.t); flash.t = setTimeout(() => { delete pill.dataset.msg; }, 4000);
}
async function run(c, extra, okMsg) {
  try { await cmd(c, extra); flash(okMsg); } catch (e) { flash("Not sent: " + e.message); }
}

// ------------------------------------------------------------ STOP (one tap, no questions)
$("stop").addEventListener("click", async () => {
  $("stop").disabled = true;
  try { await cmd("stop"); flash("STOP sent: disarmed, valve closing."); }
  catch (e) { flash("STOP FAILED: " + e.message + ". Use the E-stop or key switch."); }
  setTimeout(() => { $("stop").disabled = false; }, 600);
});
$("btn-disarm").addEventListener("click", () => run("disarm", null, "Disarm sent."));
$("btn-clear").addEventListener("click", () => run("clear", null, "Clear sent (key must be OFF)."));
document.querySelectorAll(".seg button").forEach((b) =>
  b.addEventListener("click", () => run("set", { engage_mode: b.dataset.mode }, "Mode: " + b.dataset.mode)));
$("animal-toggle").addEventListener("click", () => {
  const on = $("animal-toggle").getAttribute("aria-checked") !== "true";
  run("set", { animal_mode: on }, "Animal mode " + (on ? "ON" : "OFF"));
});

// ------------------------------------------------------------ confirm dialogs (arm, test fire)
const dlg = $("dlg");
function li(items) { const ul = document.createElement("ul"); items.forEach((t) => { const l = document.createElement("li"); l.textContent = t; ul.appendChild(l); }); return ul; }
function openDlg(title, items, hold) {
  $("dlg-title").textContent = title; $("dlg-body").replaceChildren(li(items));
  $("dlg-pw").value = ""; $("dlg-err").textContent = "";
  $("dlg-pw").parentElement.hidden = false; $("dlg-ok").hidden = false; $("dlg-hold").hidden = true;
  dlg.dataset.hold = hold ? "1" : ""; dlg.showModal(); $("dlg-pw").focus();
}
$("btn-arm").addEventListener("click", () => {
  dlg.dataset.cmd = "arm";
  openDlg("Arm the deterrent?", [
    "Key switch at the turret must be ON.", "30 s exit delay, then it watches the yard.",
    "People get a warning only. Animals get short bursts.", "Everything is recorded and logged."], false);
});
$("btn-test").addEventListener("click", () => {
  dlg.dataset.cmd = "test";
  openDlg("Test fire", [
    "Stand BEHIND the turret. Test is refused if anyone is in its view.",
    "It turns to the test spot (aimed down at the lawn) and fires one " + (((st || {}).turret || {}).settings || {}).test_ms + " ms burst.",
    "Key ON, deterrent disarmed, video recording. The clip is saved."], true);
});
function waterDlg(mode) {
  dlg.dataset.cmd = "approve"; dlg.dataset.mode = mode;
  openDlg(mode === "soak" ? "Soak burst at the intruder?" : "Ground warning burst?", [
    mode === "soak" ? "One short burst aimed below shoulder height." : "One short burst at the ground in front of the person.",
    "Only if you can see on the live view that this is a stranger forcing entry.",
    "Never at family, guests, police, firefighters or anyone you don't clearly see.",
    "Your choice is recorded with your name. One hold = one burst."], true);
}
$("btn-ground").addEventListener("click", () => waterDlg("ground"));
$("btn-soak").addEventListener("click", () => waterDlg("soak"));
$("dlg-cancel").addEventListener("click", () => dlg.close());
$("dlg-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const pw = $("dlg-pw").value;
  if (!pw) return;
  if (dlg.dataset.hold) {             // test fire: password first, then hold-to-fire
    $("dlg-pw").parentElement.hidden = true; $("dlg-ok").hidden = true; $("dlg-hold").hidden = false;
    dlg.dataset.pw = pw; return;
  }
  try { await cmd(dlg.dataset.cmd, { password: pw }); dlg.close(); flash("Arm sent: 30 s to walk away."); }
  catch (err) { $("dlg-err").textContent = err.message; }
});
// Hold 1.5 s to fire: a slip of the thumb can't start a test.
(function hold() {
  const btn = $("dlg-hold"), bar = btn.querySelector(".bar"); let t0 = 0, raf = 0;
  const HOLD = 1500;
  const reset = () => { cancelAnimationFrame(raf); t0 = 0; bar.style.width = "0"; };
  const tick = async () => {
    const p = Math.min(1, (performance.now() - t0) / HOLD); bar.style.width = (p * 100) + "%";
    if (p < 1) { raf = requestAnimationFrame(tick); return; }
    reset();
    try {
      if (dlg.dataset.cmd === "approve") {
        await cmd("approve", { password: dlg.dataset.pw, mode: dlg.dataset.mode }); dlg.close();
        flash((dlg.dataset.mode === "soak" ? "Soak" : "Ground") + " burst approved. Watch the live view.");
      } else { await cmd("test", { password: dlg.dataset.pw }); dlg.close(); flash("Test fire sent. Watch the live view."); }
    }
    catch (err) {
      $("dlg-err").textContent = err.message; btn.hidden = true;
      $("dlg-pw").parentElement.hidden = false; $("dlg-ok").hidden = false;
    }
    dlg.dataset.pw = "";
  };
  btn.addEventListener("pointerdown", (e) => { e.preventDefault(); t0 = performance.now(); raf = requestAnimationFrame(tick); });
  ["pointerup", "pointerleave", "pointercancel"].forEach((ev) => btn.addEventListener(ev, reset));
  dlg.addEventListener("close", () => { reset(); dlg.dataset.pw = ""; });
})();

// ------------------------------------------------------------ live view (MJPEG; paused when hidden)
function startLive() {
  liveOn = true; const img = $("live");
  img.src = "/live.mjpg?t=" + Date.now(); img.hidden = false; $("live-toggle").hidden = true;
}
function stopLive() {
  liveOn = false; const img = $("live"); img.removeAttribute("src"); img.hidden = true;
  $("live-toggle").hidden = false; $("live-toggle").textContent = "Tap for live view";
}
$("live-toggle").addEventListener("click", startLive);
$("live").addEventListener("click", stopLive);
$("live").addEventListener("error", () => { if (liveOn) { stopLive(); $("live-toggle").textContent = "Live view unavailable. Tap to retry."; } });
document.addEventListener("visibilitychange", () => {
  if (document.hidden) { stopLive(); if (es) { es.close(); es = null; } }
  else if (me && !$("main").hidden) { connect(); loadEvents(); }
});

// ------------------------------------------------------------ history
const when = (t) => new Date(t * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit", second: "2-digit" });
async function loadEvents() {
  let d;
  try { d = await api("/api/events?limit=30"); } catch (e) { return; }
  $("incidents").replaceChildren(...(d.incidents.length ? d.incidents.map(incident) : [empty("No events yet.")]));
  $("activity").replaceChildren(...d.activity.map((a) => {
    const l = document.createElement("li"); l.textContent = when(a.t) + "  " + a.summary; return l;
  }));
}
function empty(t) { const l = document.createElement("li"); l.className = "muted"; l.textContent = t; return l; }
function incident(inc) {
  const l = document.createElement("li");
  const head = document.createElement("div"); head.className = "inc-head";
  const k = document.createElement("span"); k.className = "inc-kind"; k.textContent = inc.kind === "test" ? "Test fire" : inc.kind;
  const w = document.createElement("span"); w.className = "muted small"; w.textContent = when(inc.t);
  head.append(k, w);
  const body = document.createElement("div"); body.className = "muted small";
  body.textContent = (inc.bursts ? inc.bursts + " burst(s) · " : "No water · ") + (inc.outcome || "").replace(/_/g, " ");
  l.append(head, body);
  if (inc.clip) {
    const b = document.createElement("button"); b.className = "link"; b.textContent = "Play clip";
    b.addEventListener("click", () => {
      const v = document.createElement("video"); v.controls = true; v.playsInline = true; v.preload = "metadata";
      v.src = inc.clip; b.replaceWith(v); v.play().catch(() => {});
    });
    l.appendChild(b);
  } else {
    const n = document.createElement("div"); n.className = "muted small"; n.textContent = "Clip not ready or not recorded.";
    l.appendChild(n);
  }
  return l;
}
$("refresh").addEventListener("click", loadEvents);

// ------------------------------------------------------------ start
(async () => {
  try { me = await api("/api/me"); showMain(); } catch (e) { showLogin(); }
})();
