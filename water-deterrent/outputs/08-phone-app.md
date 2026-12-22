# Prompt 8: Phone control app

Status: draft v0.1. Code in `app/` (web app). Supporting changes in `fire/` (signed commands, test fire,
animal mode, settings) and `vision/` (live view feed). Tests: app 12, fire 30, all passing. Checked in a
browser at iPhone 13 size. Not yet run on the Pi or a real iPhone.

---

## Part A. Plain English

1. **What it is.** A web page served by the turret's own Pi. On your iPhone you open it from the home screen
   like an app. Nothing to install from the App Store except Tailscale (free).
2. **What you can do:**
   - **STOP.** Big red button, always at the bottom, one tap, no questions.
   - **Arm and disarm.** Arming asks for your password again, and still needs the key switch ON at the
     turret.
   - **Stream or pulse.** Pulse stays greyed out until the chopper is fitted (Phase 2).
   - **Animal mode on or off.** Off means the turret ignores animals entirely.
   - **Test fire.** Owner only. Password, then hold the button for 1.5 s. One short burst at a fixed patch
     of lawn.
   - **Live view.** The turret camera with boxes around what it sees and why each target is or isn't
     eligible.
   - **Event history** with the video clip of each event. Also "all activity", which covers who armed,
     what was refused and why.
   - **Clear fault**, which still needs the key turned OFF first.
3. **Who can do what.** Owner accounts can do everything. Family accounts can watch, see history, STOP and
   disarm, but can't arm, test or change settings.
4. **How it's reached safely.**
   - The app only listens on the Pi itself.
   - Your phone gets to it through **Tailscale**, a private encrypted network between your own devices. It
     gives a proper HTTPS address and works the same on home Wi-Fi and away.
   - No ports are opened on your router and nothing is exposed to the internet.
5. **The app can't override safety.** It only sends requests. The turret's state machine (Prompt 6) and the
   Pico's hard limits decide what happens. People still get the warning only, and the "approve water on
   people" button doesn't exist in this version.
6. **New safety layer: signed commands.** Arm, test fire, settings and clear fault must carry a signature
   only the app can make. Stop and disarm work without one, so anything (Home Assistant, a notification
   button) can always shut it down. A hacked smart plug on your network can't arm the turret.

---

## Part B. Parts and cost

| Item | Spec | Approx. CAD |
|---|---|---|
| Tailscale | Free personal plan; app for iPhone and the Pi | $0 (check current plan limits) |
| Nothing else | Runs on the existing Pi 5, Python standard library only | $0 |

---

## Part C. How it works (technical)

```
iPhone (Safari / home-screen app)
   │  HTTPS via Tailscale  (https://turret.<your-tailnet>.ts.net)
   ▼
tailscale serve ──► app/server.py  (127.0.0.1:8080, stdlib HTTP server)
                      │ reads: event log (read-only), clips (read-only), /dev/shm/turret/live.jpg (RAM)
                      │ MQTT: subscribes turret/state + turret/event, publishes turret/cmd
                      ▼
               fire/main.py  ── verifies signature, nonce, time ──► state machine ──► Pico (hard limits)
```

### C1. Security design

| Threat | Control |
|---|---|
| Someone on the internet | App binds to 127.0.0.1. Reachable only through your Tailscale network. No port forwarding |
| Guessed password | scrypt-hashed passwords (10+ characters). 5 wrong tries in 15 min locks that user and that address for 15 min |
| Stolen session cookie | HttpOnly, Secure, SameSite=Strict. Expires after 12 h, or 60 min idle. Random server-side tokens are dropped on restart |
| Unlocked phone grabbed by someone | Arm and test fire need the password typed again. Test also needs a 1.5 s hold. Family accounts can't arm |
| A malicious web page making your phone send commands (CSRF) | Every POST needs a custom `X-Turret` header plus a same-origin check. Strict cookie |
| Script injection | Strict Content-Security-Policy (no inline code). The UI writes text with `textContent` only |
| Other devices with MQTT access | Arm, test, set and clear must be HMAC-SHA256 signed (`fire/cmdsign.py`), within 30 s, with a nonce, so a replayed command is refused. Retained commands are ignored. The broker ACL gives the app login only `turret/cmd` write |
| App crashes or Pi overloaded | At most 6 live or status streams, auto-closed after 5 or 10 min. STOP is a tiny request |
| Path tricks on clip URLs | Clip names must match `[A-Za-z0-9_-]{1,64}.mp4`. No other file path is accepted |
| Audit | Every command lands in the tamper-evident event log with the user name and how it was authorised. Refused commands are logged too. Sign-ins and failures go to the system journal |

### C2. Test fire rules (in `fire/statemachine.py`, not the app)

1. Only while **DISARMED**. A test request while armed is refused and logged.
2. Key ON, E-stop released, camera reporting, **no person anywhere in the camera's view**, sprinklers off,
   and video recording for the test clip.
3. The turret turns to the fixed **test spot** (`test_pan_deg`, `test_tilt_deg`). Tilt is clamped to point
   down, at or below 0°. The Pico must report the servos within 1° of the spot.
4. One burst of `test_ms`, clamped to 100–800 ms, default 400. The Pico's 2 s cap and 10 s per 5 min budget
   still apply.
5. If it can't fire within 5 s, the test is cancelled and the reason is logged. STOP cancels it instantly.
6. Each test gets its own event id (`…-test`) and clip.

### C3. Settings rules

- Stream/pulse and animal mode change only while DISARMED or ARMED, never in the middle of an event.
- Pulse is refused unless `chopper_fitted: true`.
- Settings are saved to `/home/pi/turret-data/runtime.json` so they survive a restart, and every change is
  logged.

### C4. Live view

- `vision/main.py` writes an annotated frame 4 times a second to `/dev/shm/turret/live.jpg`. That's RAM
  only: it's overwritten constantly and gone at reboot.
- The app streams it as MJPEG, which iPhone Safari plays in a normal image tag.
- It pauses when the app is in the background, and stops by itself after 10 min.
- Expect about 1 s of delay over Tailscale (estimate).

### C5. Files

| File | Purpose |
|---|---|
| `app/server.py` | Web server, API, live stream, clip streaming (with Range, needed by iPhone) |
| `app/auth.py` | Passwords, sessions, lock-out |
| `app/manage.py` | Add, remove and change users; generate the command key |
| `app/static/` | Phone UI (HTML, CSS, JS, icon, web-app manifest) |
| `app/config.yaml`, `app/turret-app.service`, `app/install.sh` | Settings, service (sandboxed, read-only data), installer |
| `fire/cmdsign.py` | Command signing and checking, shared by app and turret |
| `app/tests/test_app.py` | 12 tests: sign-in, lock-out, roles, CSRF, signing, history, clips, headers |

---

## Part D. Install steps (about 30 minutes)

**D1. On the Pi**
1. `cd /home/pi/turret/app && ./install.sh`. This:
   - installs two Debian packages;
   - creates the users file (chmod 600);
   - adds a new `TURRET_CMD_KEY` to `/etc/turret/secrets.env`;
   - starts `turret-app`;
   - restarts `turret-fire` so it picks up the key.
2. Add the app's MQTT login. In the Mosquitto add-on, create user `turret_app` with a long random password,
   and add the `turret_app` block to the ACL (`outputs/07-integrations.md` C4). Put the password in
   `/etc/turret/secrets.env` as `TURRET_APP_MQTT_PASSWORD=...`, then
   `sudo systemctl restart turret-app`.
3. Create your account: `python3 manage.py adduser billy --role owner`. Add family members with
   `--role family`.
4. Set the test spot:
   - Pick a patch of open lawn 4–6 m out, away from paths, windows and the fence.
   - Run `python3 ../aim/calibrate.py` (Prompt 5) to read the pan angle that points at it.
   - Put it in `fire/config.yaml` as `test_pan_deg`, and keep `test_tilt_deg` negative.
   - `sudo systemctl restart turret-fire`.

**D2. Tailscale (secure access, home and away)**
1. Pi: `curl -fsSL https://tailscale.com/install.sh | sh` then `sudo tailscale up`. Sign in with the link
   it prints.
2. Tailscale admin console → DNS → turn on **MagicDNS** and **HTTPS certificates**.
3. Pi: `sudo tailscale set --hostname turret`, then `sudo tailscale serve --bg 8080`. It prints your address,
   like `https://turret.your-tailnet.ts.net`.
4. iPhone: install **Tailscale** from the App Store and sign in with the same account. Leave it on. It works
   on home Wi-Fi too.
5. iPhone Safari: open the address → sign in → Share → **Add to Home Screen**. It now opens full-screen like
   an app.
6. Family: invite them to your tailnet (admin console → Users) and give them a `family` account.
   **Verify at setup:** the Tailscale plan's user limit.

**D3. Check it works** (a 10-minute bench test, before the yard)
1. Signed out: the page shows only sign-in. `/api/state` returns 401.
2. Five wrong passwords: you get "locked, try again in 15 min".
3. Key OFF: Arm gets refused by the turret (shown in All activity).
4. Key ON, disarmed, nobody in view: Test fire gives one 400 ms burst at the test spot, and a clip appears
   in Events.
5. Stand in front of the camera and try Test fire: refused, "person in view".
6. Arm, then tap STOP: DISARMED within about 1 s and the valve is closed.
7. From another device on your network, publish `{"cmd":"arm"}` with `mosquitto_pub`: refused, logged as
   `unsigned`.
8. Turn off the Pi's Wi-Fi: within 5 s the app shows **TURRET OFFLINE**.

**Not supported on purpose:** opening the Pi's address directly (`http://192.168.x.x:8080`). The app only
listens on the Pi itself, and its cookie needs HTTPS. Always use the Tailscale address.

---

## Part E. Decisions made in this prompt (binding)

1. The phone app is a web app served by the Pi, stdlib only, and listens on localhost.
2. Remote access only through Tailscale (or another private overlay). Never port forwarding. Never a public
   tunnel without an identity gate in front.
3. Arm, test fire, settings and clear fault must be signed by the app. Stop and disarm stay unsigned so any
   source can shut it down. Home Assistant loses its arm script.
4. Arm and test fire need the password typed again. Test fire also needs a 1.5 s hold.
5. Test fire only while disarmed, only at a fixed downward test spot, never with a person in view, at most
   800 ms.
6. No "approve water on people" control exists in the app.
7. Live view frames are never stored. Only event clips (Prompt 6) are kept.

---

## Open questions

1. **Accounts.** Who gets owner and who gets family? Kathy? The girls? I suggest one owner (you) plus
   family accounts.
2. **Tailscale.** Are you OK with a free Tailscale account tied to your Apple or Google sign-in? The
   alternative is Cloudflare Tunnel plus Cloudflare Access, which takes more setup.
3. **Test spot.** Where in the yard? It must be open lawn, visible to the camera, and away from paths.
4. **Push alerts.** Keep them in Home Assistant (Prompt 7), or add web push to this app later? iOS web push
   needs the home-screen app and iOS 16.4 or later.
5. **Clip retention.** How many days on the Pi before deletion? 30 days is suggested. Backups are separate
   (Prompt 7).

## Risks

1. **Phone loss.** A stolen, unlocked phone with an open session can STOP and view, but can't arm or test
   without your password. Sign out remotely by removing the phone in Tailscale, or run
   `manage.py passwd` and restart.
2. **Tailscale or internet down.** You lose remote control. The turret keeps its own rules. The physical key
   and E-stop are the real kill switches. The app STOP is a convenience, not the safety system.
3. **Certificate names are public.** Tailscale HTTPS certificates appear in public certificate logs, which
   reveals the name `turret.<tailnet>.ts.net`. That isn't access, but don't put your address in the name.
4. **Test fire injury.** Low (400 ms, aimed down, person-blocked). The camera can miss someone outside its
   view, close to the nozzle. Always stand behind the turret.
5. **Privacy and law.** Live view and clips can show neighbours or the street. Keep the masks from Prompt 7.
   Don't share clips publicly without blurring faces. The app's log is evidence of what was done and by
   whom (Criminal Code s.35 context). Keep it intact.
6. **Untested on hardware.** Pi-side services, the Tailscale proxy headers and iPhone video playback are
   unverified until the D3 bench test.

## Next prompt to run

**Prompt 9: Test plan and scorecard.** Pass/fail targets for hit rate at 3, 6 and 10 m, range and impact,
false triggers, latency and the safety interlocks (including the D3 app checks above).
