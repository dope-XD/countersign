# Countersign: the complete context

One file with everything about this project: what Countersign is, why it exists, how it is built, what was done
from the first commit to now, where things stand, and what's left. If you are a person or an AI agent picking up this
repository cold, read this first, then `CLAUDE.md` and `docs/agents/`.

Last updated: after the AI-voice laptop check was added (work since commit `c9759fb` is **not committed yet**; see
"Where we are right now").

---

## 1. What Countersign is, in one paragraph

Countersign is an Android app (plus a small server) that **catches scam calls while they are happening, on the
victim's own phone, and gets their family to help**. When someone calls Mummy pretending to be the police, her bank,
or "Rahul's friend, Rahul had an accident", the app:
1. checks whether the caller really is the family member they claim to be, by asking that person's phone;
2. listens to the call on the phone itself and shows a yellow or red card that explains, in plain words, why it
   looks like a scam;
3. alerts the family on red: their phone rings loudly, or they get an SMS;
4. puts a "Stop, don't send money" screen over GPay or PhonePe.

The listening happens on the phone. Nothing the person says is uploaded. The family only gets "scam call, type:
digital arrest".

The name: to **countersign** is to add a second signature that confirms the first. Your family is the second
signature on any call that asks you for money.

---

## 2. The hackathon and the team

| | |
|---|---|
| Event | **RAKSHAM 2026** finale. Track 1: *Voice cloning fraud detection* |
| Team | "losers": Pushkar Joshi (lead), Sarah Mittal, Reshaan Nadar |
| Repository | https://github.com/dope-XD/countersign (`main`) |
| Check-in baseline | tag `check-in` = commit `6997328` (22 Oct 2026). Everything before it is declared pre-existing in `docs/DISCLOSURE.md` |
| Round 1 | A three-page architecture for a **bank-side** voice-trust engine (calls into the bank's contact centre). See `docs/PLAN_VS_BUILT.md` for every promise and what became of it |
| How the team works | Three Claude Code sessions on three laptops, as agents A (backend, only one who merges), B (Android UI), C (Android platform and QA). See `CLAUDE.md`, `docs/agents/PROTOCOL.md`, `backend.md`, `ui.md`, `platform.md`, `START.md`. **Right now one session (on the Windows laptop) does all three roles**, by the owner's choice |

---

## 3. The problem

In India, scam calls reach people on their personal numbers. The common types:
- **Digital arrest:** "This is CBI / cyber police, a parcel in your name had drugs, stay on video, tell no one."
- **KYC / bank:** "Your KYC expired, the account closes today, tell me the OTP."
- **Fake relative:** "Mummy, I've had an accident, send money, don't tell papa." Increasingly done with an
  **AI-cloned voice**.
- **Courier / customs, TRAI SIM block, job tasks, investment, lottery, boss payment (CEO fraud), remote-access apps.**

Victims are often older, the callers sound real, and the money is gone within the hour. India's helpline 1930 and
cybercrime.gov.in can freeze money only if the report comes quickly.

---

## 4. What the product does today (feature by feature)

### On the phone (the Android app, `android/`)
| Feature | What it does | Where |
|---|---|---|
| **Family circle** | Family members link phones with a QR code or a 6-digit code; either side can remove the other. A **work circle** covers a boss or colleague | `ui/FamilyScreens.kt`, `ui/components/FamilyOrbit.kt` |
| **Caller check** | When a family number rings, or the caller **names** a family member ("main Rahul bol raha hoon"), the app asks that member's phone "are you on this call?". It shows "Really Rahul" ✓, "Not Rahul's phone" ✗, or "Couldn't check" ?. It can **ring** the member to confirm | `CallScreener.kt`, `data/listen/FamilyNames.kt`, `RealRepository.heard()` |
| **Call listener** | With the call on speaker, an accessibility service hears the call. On-phone speech-to-text (Omnilingual ASR 300M) feeds the scam check | `ListenService.kt`, `CallListener.kt`, `Speech.kt` |
| **Scam check (hybrid, two judges)** | 1. The **conversation model** (multilingual-e5-small fine-tuned on ICFD-31k and our sets), judging the whole call so far. 2. **Cue rules** (`scam_patterns.json`, `fusion.json`) that recognise the caller's moves. Red needs two sources. A "playbook" rule (a direct ask plus credentials/money/remote access plus secrecy/threat) also makes red. Warnings ("never share your OTP") are understood as **protective**, not scammy | `data/listen/Conversation.kt`, `Hybrid.kt`, `Fusion.kt`, `ScamScorer.kt` (Kotlin = Python in `engine/listener/`, checked on shared vectors) |
| **Context signals** | Unknown number, international number, a bank claim **not** from a 1600-series number, digits read out, long call, remote app opened, caller check failed, and others | `CallContext.kt`, `CallRisk.kt` |
| **Voice-clone check (phone)** | First 6 layers of AntiDeepfake W2V-Large plus our head, int8 ONNX (127 MB). Weak on today's realistic voices, so it can only add context | `VoiceCheck.kt`, `ml/voice_clone.py`, `ml/voice_head.py` |
| **The call card** | An overlay over the dialler: "Listening for scams", then **amber** (scam type plus one line of advice) or **red** ("This is likely a scam. Hang up."). It shows **the scam's four steps** (who they claim to be, the trouble, the pressure, what they want). Red also offers "Call Rahul", "After you hang up: report it on 1930" and "It's not a scam" | `ui/overlay/CallCheckCard.kt`, `Overlay.kt` |
| **Family alarm** | On red, the family is alerted **automatically** (Settings toggle; red only by default, amber optional): a full-screen ring through Do Not Disturb, or an **SMS** if their app is offline | `ScamAlert.kt`, `FamilyAlarmActivity.kt`, `ui/FamilyAlarm.kt` |
| **Repeated vibration** | At red: 8 long pulses over about 12 s at alarm strength, for a phone held to the ear with the screen off | `ScamAlert.buzz()` |
| **Pay guard** | If GPay, PhonePe or Paytm opens during a flagged call: a red "Stop. Don't send money or share an OTP" screen | `ui/overlay/PayGuardScreen.kt` |
| **Report it** | After a red call ends: a notification with **Call 1930**, **Report number (Chakshu / Sanchar Saathi)**, **Complaint (cybercrime.gov.in)** | `Notify.reportScam()` |
| **"Not a scam" / "I know this caller"** | One tap clears it. The family is told it's fine, and one ids-only feedback record is kept | `Repository.notAScam` |
| **Check a recording or message** | Paste an SMS or WhatsApp text, or pick a call recording. It is checked on the phone, nothing uploaded | `ui/CheckScreen.kt` |
| **Smarter check (optional)** | An on-phone LLM (Gemma, ~2.6 GB, Wi-Fi download) writes a plain-words reason at amber | `data/listen/Llm.kt` |
| **Laptop check (new)** | Pair with a GPU laptop on the same Wi-Fi. Every call is streamed to it from the first second for a much stronger **AI-voice / clone** check (DF-Arena 1B). See section 9 | `Lab.kt`, `ListenStream.kt`, `ui/Settings.kt` |
| **English and Hindi** | Every screen, card and alert. Large text throughout (body 18 sp or more) for older users | `res/values*/strings.xml` |

### Off the phone
| Part | What it does | Where |
|---|---|---|
| **Relay** (cloud, no AI) | Sign-up, family links, caller checks, scam alerts, family alarm, "Not a scam", model-pack list. Ids only, never audio or words | `engine/relay.py`, Render + Supabase |
| **Detection engine** (laptop) | The full Round 1 bank-side engine (S1–S4 signals, policy, agent console, fraud desk, cases) and `/ws/listen` | `engine/app.py`, `web/` |
| **Laptop check** (new) | DF-Arena 1B plus our head, and speech-to-text, for phones on the same Wi-Fi | `engine/lab.py`, `engine/voiceguard.py` |
| **Model pack v2** | 798 MB download, once: ASR, VAD, voice, conversation model. GitHub release, sha256-checked | `ml/pack_models.py`, `models/pack.json` |

---

## 5. Architecture

```
            ┌──────────────── the victim's phone (does the deciding) ─────────────────┐
 caller ──► │ dialler ─► ListenService (mic, speaker on) ─► VAD ─► ASR (Omnilingual)   │
            │      │                                         │                          │
            │      │                      conversation model + cue rules + context ─► level
            │      │                      voice check (small) ───────────────────────┘   │
            │      └─► call card overlay · pay guard · vibration · report notification   │
            └─────────┬───────────────────────────────┬───────────────────────────────┘
                      │ ids only                      │ audio, only when paired (same Wi-Fi)
                      ▼                               ▼
     Relay (Render, Supabase Postgres)        Laptop check (RTX laptop)
     family links, caller checks,             DF-Arena 1B + our head (AI voice),
     scam alert ─► family phones ring / SMS   Omnilingual 1B ASR + conversation check
```

- **Hybrid by design.** The phone checks every call itself. The server can raise the level, never lower it.
  Without a paired laptop, audio leaves the phone only when its own check is already amber (the engine's
  `/ws/listen`). With the laptop check paired, every call goes to the laptop from the start, on the local Wi-Fi only.
- **Levels:** `none → watch → warn (amber) → scam (red)`. They never go down during a call, except on "Not a scam".
- **Contract:** `docs/agents/CONTRACT.md`, `data/Models.kt`, `data/Repository.kt` (only agent A edits them).

---

## 6. Hosting and devices

| Thing | Where |
|---|---|
| Relay | https://countersign-relay.onrender.com (Render free plan, Docker, Singapore) |
| Database | Supabase Postgres (`DATABASE_URL`) |
| Keep-alive | A Cloudflare Worker (`deploy/keepalive/`) pings `/health` every 10 min; backup `.github/workflows/keepalive.yml` |
| APK | `D:\rksk\countersign-latest.apk` (latest debug build), and GitHub releases |
| Test phones | vivo V2504 (adb `10BF7J24FT001KK`, plays "Mummy"); OnePlus Pad OPD2505 (adb `HQLZSWQGXOTCP7LB`, signed up as "Mayur", linked to "pushkar") |
| This laptop | Windows, i5-9300HF, GTX 1050 3 GB, 8 GB RAM. Fine for the app, tests and CPU evaluation. **Too small for the big models** |
| GPU laptop | Ryzen 9, **RTX 5070**, 16 GB. Where the conversation model was trained and where the laptop check should run |
| Emulators | `mom`, `rahul` (both have screen locks), `uipreview` (no lock, made for screenshots) |
| Tools on Windows | adb at `%LOCALAPPDATA%\Android\Sdk\platform-tools`, `JAVA_HOME` = Android Studio's `jbr`, `gh` at `C:\Program Files\GitHub CLI\gh.exe`, Python venv `.venv` (3.12) |

---

## 7. The timeline: from the first commit to now

### Before the finale (18–22 Oct 2026): the bank-side engine (Round 1)
- `2a87950` (18 Oct) **Prototype:** voice-trust engine, web apps, ML pipeline. Calls into a bank's contact centre are
  scored by S1 (synthetic speech), S2 (speaker drift), S3 (liveness challenge), S4 (context) → fusion → tier → policy.
  Agent console (Voice Trust Card), fraud desk, step-up approvals with passkeys.
- Hardening: 8 kHz pipeline, replay detection, staff PIN, rate limits (`e83d81f`, `2d95f23`).
- S1 switched to the **AntiDeepfake** W2V-Large + XLS-R-1B ensemble (`887db8e`), calibrated for noisy lines (`73a6a85`).
- IndiaCall evaluation tooling, **Amazon Connect** intake (KVS reader, Lambda), RunPod hosting scripts, load tests.
- First "CS Bank" Android app with call alerts and approval notifications (`6970770`). Check-in tag `6997328`.

### Finale, day 1 (24 Oct): rebuilt around one Android app on the victim's phone
- `687ec43` Rebuilt around one app judges set up themselves. `fc966ca` set up the three agents, the API contract, the
  fake data layer and CI.
- Caller checks (#24), home API (#27), the bank's payments / kill switch / paid APIs removed (#33),
  RealRepository (#31).
- Call listener contract (#35), cue scorer and fusion (#54), scam alert with pay guard and family alarm (#55).
- UI: theme, components, English + Hindi strings, onboarding, Home, Add family, Member, Settings, call card, pay
  guard, ring screen.
- Platform: call events (#15), overlay card (#16), locked-phone notice (#53), ListenService (#38), the mic-source spike (#37).
- "The phone does it all": live call risk on the phone, Check a recording or message, family alarm, Not a scam (#70, #74).
- Our n-gram scam classifier (#72), the spot-check kit (#73), the relay (#75), docs (#76).
- **On-phone voice-clone check** (#79), model cards (#80), relay on Supabase Postgres (#81).
- **Hybrid detection**, the call prompter, an alarm nobody can miss, the work circle (#83).

### Finale, day 2 (25 Oct): the conversation model and the demo
- Relay keep-alive and cold-start handling (#78, #82, #84, #86).
- **The conversation check** (#87): a fine-tuned multilingual-e5-small judges the call; keywords became basic mode.
  Model pack v2 (#88, #89). Results (#90).
- Smarter check (on-phone LLM) contract (#93, #94). Hybrid with two judges and two-source red (#96).
- The explainer video (#95, `video/`), the README in plain words (#97).
- Setup fixes: a permission granted silently moves its card on (#91); a phone the relay forgot goes back to sign-up (#92) (#100).
- **A scripted 5-minute demo** that holds up: rehearsal tool, pre-flight check (#103). Demo script in casual words with a
  printable PDF (#104).
- **"Intent, not words"** (#105): a warning is not an ask; an ask is not a mention; the playbook rule makes red;
  helpline numbers are not "digits read out".
- `c9759fb` Call card shows **the scam's four steps** instead of a word list. ← **last commit**

### After the last commit (all uncommitted, on branch `backend/demo-contrast`)
1. **Detection that stopped working, fixed.** Cause: the debug-only ListenSpike accessibility service competed for the
   mic and crashed the app. ListenSpike removed from debug builds.
2. **Hindi script phrases** (Devanagari) added to `scam_patterns.json`; the contrast scenes for the demo in
   `data/demo/scripts.json`; DEMO_SCRIPT and the PDF updated.
3. **Auto-alert the family without a tap**, with a Settings toggle.
4. **Name-based caller check:** if the caller names a family member (Latin or Devanagari, matched on consonant
   skeletons, kinship words excluded), the app checks that member's phone automatically (`FamilyNames.kt` + test).
5. Removed the "Says they're family? Check" chip on strangers' calls.
6. **India audit fixes:**
   - **#1** The **1600-series** bank number signal is now actually set (`CallContext.series1600`, handles +91 / 0091 / 0 forms; test).
   - **#2** Auto-alert at **red only** by default, with an optional "also on yellow" toggle.
   - **#5** **Repeated alarm-strength vibration** at red.
   - **#9** **Report** options: 1930 on the red card; after-call notification with 1930, Chakshu and cybercrime.gov.in.
7. **Full UI redesign** (see section 8).
8. **New app icon:** a green wax seal with an embossed C (see section 8).
9. **The laptop check for AI voices** (see section 9).

---

## 8. The look: design identity

- **Ink on paper.** Near-black ink on warm off-white (and the reverse in dark mode). The app has no brand colour:
  **colour only ever means something.** Green = checked and safe, amber = be careful, red = scam.
- **The phone's own font** (`FontFamily.Default`: Roboto or the maker's), and the **phone's light/dark setting**.
- **Home is the family circle:** you in the middle, family around you on a ring, lines between you; members swing into
  place; online members have a soft green halo. While calls are watched, a wave pulses from you: green when protected,
  amber when a permission is missing.
- **Motion:** pages slide in and out, buttons spring when pressed, sections rise in, colours slide from amber to red,
  the call card drops in from the top.
- **The mark:** a **green wax seal with an embossed C**. A seal is the old proof that a document is genuine;
  countersigning is sealing it a second time. The dot that closes the C is the family member who confirms. It's an
  adaptive icon with a one-colour themed version, the status-bar icon and the splash. In the app it "stamps" itself on
  the first screen.
- The name everywhere is **Countersign** (it used to say "CS Bank", which looked like a scam itself).
- Files: `ui/Theme.kt` (palettes, type, `panel()`, `fieldColors()`), `ui/components/Mark.kt` (seal, `pressScale`),
  `Motion.kt` (`rise`), `FamilyOrbit.kt`, `res/drawable/ic_launcher_*.xml`, `res/values*/themes.xml`.

---

## 9. The laptop check: catching realistic AI and cloned voices

**Why:** the phone's voice model is small. It was trained on older TTS and misses today's realistic voices. The
server's stronger check only opened at amber, so a calm cloned voice ("Mummy, it's me") was never sent at all.

**What was built:**
- `engine/voiceguard.py`: **DF-Arena 1B** (Speech-Arena-2025/DF_Arena_1B_V_1: XLS-R 1B + Conformer; trained on
  ASVspoof 2019/2024, Codecfake, MLAAD, SpoofCeleb, and other sets). It is loaded from its reviewed code in `models/hf/df_arena_1b`
  (no remote code at run time). GPU fp16, or **CPU with 8-bit weights**. Our **head** on its 1280-number
  embedding comes from `models/voiceguard/head.json`. `CallVoice` flags a call when **3 of the last 5** 4-second windows
  are over the threshold, or **2 in a row** are near-certain. `recording_flagged` covers whole recordings.
- `engine/listener/live.ai_voice_policy`: a flagged voice makes the call **amber** on its own ("ai_voice"), and **red**
  with an ask (money, OTP, remote app, digits). **Never red on voice alone** (bank IVRs are AI voices too).
- `engine/lab.py`: the server on port 8800. Key-protected (`X-Lab-Key`; key in `data/runtime/lab_key.txt`). It prints a
  **pairing QR** (`countersign-lab://<ip>:8800?key=…`). Endpoints: `/ws/listen` (live calls), `POST /api/check`
  (a recording), `/health`. Nothing is written to disk.
- `ml/voiceguard.py`: `refs` (pick FLEURS speakers to clone), `embed` (DF-Arena on every clip through phone lines:
  clean, G.711, loudspeaker + room + G.711), `fit` (head, **threshold at a 1% real-voice window rate**, an honest
  report with **Chatterbox never seen in training**), `eval <folder>`.
- `ml/clone_gen.py`: voice **clones of real speakers** with **F5-TTS** (English) and **Chatterbox Multilingual**
  (Hindi + English), each in its own venv.
- `tools/lab.ps1`: one command for the RTX laptop. It sets up `.venv-lab` with CUDA 12.8 PyTorch, downloads the models,
  makes the clones, embeds, fits, evaluates and serves (`-Train`, `-Serve`, `-NoAsr`).
- Phone: `Lab.kt` (pairing, `/health`), `ListenStream` (paired → stream from the call's start, with the key; 4401 =
  stop), Settings → **Laptop check** (scan QR, type the link, status, unpair), `ScamType.AI_VOICE` with card, alarm
  and prompter wording in English and Hindi.
- Docs: `docs/LAB.md` (plain-words how-to), CONTRACT.md "The laptop check".

**Measured so far** (this laptop, CPU, 8-bit DF-Arena, no trained head yet):
- On the kit's 15 AI and 5 real voice clips, **real voices never scored above 0.13** in any window. **AI clips scored 0.79 or more**
  (median window), including 10 scam calls through G.711.
- Recording rule: **20/20 correct**. Live rule: every long AI call flagged. Clips under ~12 s wait for more audio, as a
  live call would.
- The live server answered `/api/check` correctly (real 0.02, AI 0.97 and 0.99) and refused requests without the key.
- **Not done yet:** the clone generation, training and held-out report need the **RTX laptop**. The kit's AI voices are
  edge-tts, not the hardest case. CPU speed is about 7 s per window (unusable live). The RTX 5070 should do about
  30–50 ms.

---

## 10. How good the detection is (the numbers we have)

**Hybrid scam check** (`ml/eval/hybrid_eval.py`, `models/eval/hybrid.json`), unknown-number context:

| Set | Scam calls → amber | Scam calls → red | Genuine calls → amber | Genuine → red |
|---|---|---|---|---|
| Team's recorded calls (16 scam / 13 genuine) | 100% | 75% | 1 of 13 | 0 |
| Adversarial set (16 / 14) | 81% | 50% | 3 of 14 | 1 of 14 |
| Hinglish calls (124 scam / 22 genuine) | 100% | 22% | 0 | 0 |
| Near-domain genuine calls (30) | – | – | 6.7% | 1 of 30 |

**Conversation model** (`docs/RESULTS.md`):
- ICFD-31k held-out: scam calls reach amber 99%, red 76–83%; genuine reach amber 2–5%, red under 1%.
- Unseen scam types: 55–76% amber.

**Demo rehearsal** (`ml/eval/demo_rehearsal.py`): every demo script passes on text, clean audio, G.711 and
over-the-air audio.

**Voice:**
- Phone model: 4 of 5 kit AI clips, weak margins; one clue only.
- Laptop check: see section 9. For the live demo, **voice_ai_02** is a better pick than voice_ai_01.

Honest limits (`docs/ADVERSARIAL.md`, `docs/EDGE_CASES.md`):
- Calls on the earpiece are hard to hear: speaker is needed, and some phones cancel the far voice.
- Very subtle, slow scams.
- A genuine bank or police call uses the same words (handled by intent and two-source red, not perfectly).
- The AI-voice rule can't tell a cloned relative from a bank's TTS reminder: that's why voice alone stays amber.

---

## 11. The demo (5 minutes, `docs/DEMO_SCRIPT.md` + `.pdf`)

- Who's who: the vivo is "Mummy", the tablet is the family member, a third phone is the scammer. Hinglish is the
  main language. Fallback: **Check a recording**.
- Scene 1, "same words, different intent": a genuine bank call stays calm; the scam version with the same words goes red.
- Scene 2, "Aunty, Rahul ka accident ho gaya": the fake relative. Name-based caller check ✗, amber → red, the family
  phone rings, pay guard.
- Scene 3: the judge types their own message, no internet.
- Pre-flight: `tools/preflight.ps1`. Rehearse: `python -m ml.eval.demo_rehearsal`.
- The demo script and PDF still mention voice_ai_01, the old "Check" tap and no 1930 or auto-alert. **They need an
  update** to match the current app.

---

## 12. Repository map

| Path | What |
|---|---|
| `android/app/src/main/java/app/countersign/bank/` | The app: services (`ListenService`, `CallWatchService`), call logic (`CallListener`, `CallRisk`, `CallContext`, `ScamAlert`, `Overlay`, `Notify`, `ListenStream`, `Lab`, `VoiceCheck`) |
| `…/bank/data/` | Contract (`Models.kt`, `Repository.kt`), `RealRepository`, `FakeRepository` (sample scenarios), `listen/` (the scam check) |
| `…/bank/ui/` | Screens (Home, Setup, Settings, FamilyScreens, CheckScreen, History, FamilyAlarm, Ring), `overlay/` (call card, pay guard), `components/` |
| `android/app/src/main/assets/` | `scam_patterns.json`, `fusion.json`, `conv.json`, `scam_clf.bin` |
| `android/app/src/debug/` | Debug-only: `FeedAudio` test hook, `CardPreview` (the call card without a call) |
| `engine/` | `relay.py` (cloud), `app.py` (full engine), `lab.py` + `voiceguard.py` (laptop check), `listener/` (Python twin of the phone's check), `signals/` (S1–S4), `tests/` (247 tests) |
| `ml/` | Training and evaluation: `conv_model.py`, `voice_clone.py`, `voice_head.py`, `voiceguard.py`, `clone_gen.py`, `eval/` (kit, hybrid_eval, demo_rehearsal, run_all) |
| `models/` | Model cards and eval JSON; big weights git-ignored (`models/hf/`, `*.onnx`, `*.pt`) |
| `data/` | `kit/` (spot-check clips), `demo/` (scripts), `listener/`; **`data/runtime/` holds keys, never commit** |
| `docs/` | RESULTS, ML, MODEL_CARD, DEMO_SCRIPT, RUNBOOK, DEPLOY, LAB, ADVERSARIAL, EDGE_CASES, DISCLOSURE, PLAN_VS_BUILT, CONSENT, `agents/`, `pitch/` (deck) |
| `web/` | React pages for the bank-side engine (agent console, fraud desk, demo panel) |
| `video/` | The 2-minute explainer (Remotion) |
| `deploy/` | Keep-alive Worker, RunPod scripts |
| `tools/` | `lab.ps1`, `preflight.ps1`, `demo_pdf.py`, `onsite_share.py`, pitch tools |

---

## 13. How to run things

```powershell
# the app
cd android; .\gradlew.bat assembleDebug                     # real build (talks to the relay)
.\gradlew.bat assembleDebug -Pcountersign.fake=true          # sample data; long-press "You" on Home for the next scenario
adb shell am start -n app.countersign.bank/.MainActivity --es scenario LISTEN_SCAM      # debug: jump to a scenario
adb shell am start -n app.countersign.bank/.spike.CardPreview --es scenario LISTEN_SCAM # debug: the call card alone
.\gradlew.bat testDebugUnitTest                              # 30 unit tests

# the servers
.venv\Scripts\uvicorn engine.relay:app --port 8000           # the relay, locally
.venv\Scripts\python -m engine.lab --no-asr                  # the laptop check (GPU if present)
powershell -ExecutionPolicy Bypass -File tools\lab.ps1 -Train   # on the RTX laptop: everything, once

# tests and evaluation
.\check.ps1                                                   # all checks before a PR
.venv\Scripts\python -m pytest -q engine/tests                # 247 engine tests
.venv\Scripts\python -m ml.eval.kit data/kit                  # the phone's pipeline on the kit
.venv\Scripts\python -m ml.voiceguard eval data/kit           # the laptop check on the kit
```

Windows gotchas we hit:
- **Python heredocs eat backslashes**: write `\'` in strings.xml with the editor, or with `chr(92)`.
- An XML comment can't contain `--`.
- Hugging Face downloads need `local_dir` (no symlink rights).
- onnxruntime / pyarrow / torch DLL order matters in one process.
- The emulator needs `-gpu host`.
- Two memory-heavy jobs at once crash on 8 GB.

---

## 14. Rules we follow (from the owner and `CLAUDE.md`)

- **No AI attribution anywhere** (commits, PRs, docs).
- **Don't commit** until the owner says so. The last instruction was "do not commit anything right now".
- Never commit `data/runtime/` (keys, staff PIN) or real people's data.
- Plain, short words on screen; English and Hindi for everything.
- Don't change a phone's accessibility or security settings for the owner. Tell them what to switch.
- B and C never push to `main`; only A merges. The contract changes only through a `contract-change` issue. (Right now
  one session does all roles.)

---

## 15. Where we are right now, and what's next

**State:**
- Branch `backend/demo-contrast`, many uncommitted changes since `c9759fb`, everything in section 7, "After the last
  commit". All tests pass (engine 247, Android 30).
- Latest APK: `D:\rksk\countersign-latest.apk`.
- Neither phone is plugged in, so **the redesign, the seal icon, the India fixes and the laptop check are not on the
  phones yet**.

**Next, in order:**
1. Plug in the vivo and the tablet; install the latest APK. Check the call listener is still the active accessibility
   service; check the vibration, the 1930 link and the report notification on a real call.
2. On the RTX laptop: `tools\lab.ps1 -Train`. Copy `data\datasets\vhead` and `data\clips\voice_head` from this laptop
   first to skip ~4 GB of downloads. Read the held-out report (`models/eval/voiceguard.json`): Chatterbox clones,
   unseen speakers, real voices flagged.
3. Pair both phones with the laptop check (Settings → Laptop check → scan) and test a cloned-voice call live.
4. Update `DEMO_SCRIPT.md` / PDF:
   - voice_ai_02;
   - the automatic name-based check;
   - auto-alert at red;
   - the 1930 report;
   - the laptop-check scene.
5. Commit and merge when the owner says so.
6. Audit items not yet done: #3, #4, #6, #7, #8, #10–#14 from the India audit.

**Licences to remember:**
- DF-Arena 1B: non-commercial.
- AntiDeepfake weights: CC BY-NC-SA.
- The conversation model's base is MIT; ICFD terms apply to its training data.

Demo and research use is fine. A bank deployment would license its detector.
