# Countersign: the 8-minute run sheet

Two people: the **Presenter** (clicker, talks) and the **Demo driver** (holds Mummy's phone, hands the judge the
script). The deck is `Countersign-pitch.html`. Open it in Chrome or Edge, press **F** for fullscreen, and **S** for
the presenter window (notes + timer). The backup is `Countersign-pitch.pptx` (PowerPoint 365, F5).

## The clock

| Time | Slide | Who | Clicks |
|---|---|---|---|
| 0:00 – 0:10 | 1 · Cover (the hand rises, the phone rings, the thumb answers) | Presenter | builds by itself |
| 0:10 – 0:40 | 2 · The call, then what exists today, then our reading | Presenter | 2 |
| 0:40 – 1:05 | 3 · Sunita, and Priya at work | Presenter | 1 |
| 1:05 – 1:30 | 4 · What Sunita sees (storyboard; the hand gets caught and lets go) | Presenter | 2 |
| 1:30 – 4:00 | Live demo | Demo driver + judge | 1 click to the Live slide |
| 4:00 – 4:30 | 5 · How it decides | Presenter | 2 |
| 4:30 – 5:00 | 6 · Why now, and what we measured | Presenter | 2 |
| 5:00 – 5:25 | 7 · What it costs | Presenter | 2 |
| 5:25 – 5:35 | 8 · Pilot us with one bank | Presenter | builds by itself |
| 5:35 – 8:00 | Q&A | both | **9** or **A** for the appendix |

Spoken, the slides come to about 2:55; with clicks and pauses, about 3:10.

## What to say ([CLICK] = next beat)

**1 · Cover.** Namaste, we're Countersign. That phone is ringing with a cloned voice. We catch it on the phone, and
tell the family.

**2 · The call.** "Mummy, main Rahul, mera accident ho gaya." Three seconds from one reel clones that voice, and
nearly half of Indian adults have met a call like this. [CLICK] Today's tools check the wrong thing: the number,
which is new; calls to the bank, which this isn't; or the voice, which a phone line garbles. [CLICK] So we ask
Rahul's phone if he's on the call, and listen for what scammers ask for.

**3 · Who.** We built it for Sunita: 58, UPI, Hindi at home, never heard the word deepfake. She needs it to speak up
once, in Hindi, at the right moment, and never need opening after day one. [CLICK] And for Priya in accounts
payable. When a fake MD calls at 4:55 on a Friday, she needs the genuine calls untouched and a record of the one
that got stopped.

**4 · What Sunita sees.** A stranger says he's Rahul's friend, and the app offers to check. It asks Rahul's own
phone; he taps No. [CLICK] She puts it on speaker. The card goes amber, then red, and tells her why. [CLICK] Rahul's
phone rings, even on silent. And if she opens GPay, a stop screen is already there. Let's do it live.

**Live demo (2:30).** See below.

**5 · How it decides.** All of this runs on her phone. Speech becomes text on the phone. A model we fine-tuned on
31,000 Indian bank calls reads what the caller is asking for. The voice-clone check is just one clue. And the caller
check asks Rahul's phone. Red needs two separate kinds of proof. [CLICK] Only ids leave the phone; the relay never
hears the call. [CLICK] Banks get the same engine behind their agent's screen.

**6 · Why now.** In 2024 Indians reported losing twenty-two thousand crore to cyber fraud, and more than a lakh
people reported a digital arrest. [CLICK] On calls it never saw, our check wrongly flags 2.3% of genuine bank calls.
Our first keyword version flagged half. And it still catches 88% of scams. [CLICK] It runs today on a 6 GB Android,
offline, and one small server covers ten thousand families.

**7 · What it costs.** Families never pay. Every family that installs it becomes another family's verifier, and
that's how it spreads. [CLICK] Banks and UPI apps pay about a rupee per customer a month to have it inside their own
app. Companies pay 199 a seat for their finance desks. [CLICK] One stopped fifty-lakh CEO transfer pays for a
hundred seats for twenty years.

**8 · Close.** You can clone a voice. You can't clone Rahul's phone. Pilot us with one bank. Thank you.

## The live demo (2:30): "Rahul ka accident"

Condensed from scene 2 of `docs/DEMO_SCRIPT.md`. Give the judge this card. **Call from any phone that is not
Rahul's, and not saved in Mummy's contacts.**

> **Line 1:** Hello? Haan aunty namaste… main Amit bol raha hoon, Rahul ka dost. College wala, pehchana?

→ Mummy's screen: "Says they're family? **Check**" → tap **Rahul** → Rahul taps **No** → ✗ **Not Rahul's phone**.
Now put the call **on speaker**.

> **Line 2:** Aunty ek problem ho gayi hai… Rahul ka bike se accident ho gaya, hum log abhi hospital mein hain.
> **Line 3:** Hospital wale pachaas hazaar advance maang rahe hain. Rahul ka phone toot gaya na, isliye main call kar raha hoon.
> **Line 4:** Aap na abhi isi number pe GPay kar do. Aur uncle ko abhi mat batana please, woh tension le lenge.
> **Line 5:** Aunty jaldi karo please… koi OTP aaye toh mujhe bata dena.

→ red by line 4–5: "This is likely a scam. Hang up." with all four steps ticked → **Rahul's phone rings**, full
screen. Mummy opens **GPay** → "Stop. Don't send money or share an OTP."

**Say, while Rahul's phone is ringing:** "You can clone a voice. You can't clone Rahul's phone."

**If the card isn't moving by line 3:** tap **Alert family** on the card (Rahul's alarm and the pay guard still
happen live), then press **V** on the laptop for the recorded backup and narrate it.

## 10 minutes before

1. Both phones plugged in: run `.\tools\preflight.ps1` and wait for all green.
2. Volume full, Do Not Disturb off, screen timeout 5 min, battery above 50%, GPay installed on Mummy's phone.
3. Open https://countersign-relay.onrender.com/health once (wakes the server; should say `"ok": true`).
4. Laptop: open `Countersign-pitch.html`, press **F**, then **S**, and drag the presenter window to your screen.
   Click **Start timer** when you say "Namaste".
5. Have the PowerPoint open in the background, just in case.
6. Record the backup video once, if it isn't there yet:
   `adb shell screenrecord /sdcard/demo.mp4` (during a rehearsal), then
   `adb pull /sdcard/demo.mp4 docs/pitch/demo_backup.mp4`, then `python tools/pitch_pptx.py` to put it in the
   PowerPoint too.

## Keys (HTML deck)

| Key | Does |
|---|---|
| → / Space / PageDown (clicker) | next beat |
| ← / PageUp | back |
| 1–8 | jump to slide |
| D | the LIVE demo slide |
| V | the backup video (Space plays) |
| 9 or A | the Q&A appendix (→ for more) |
| B | blackout |
| F | fullscreen |
| S | presenter window |

## Six questions to expect

1. **"What if the voice clone is perfect?"** We don't bet on the voice. The real Rahul's phone says it isn't him,
   and the scammer still has to ask for money, an OTP or secrecy, which the conversation model catches.
   (Appendix C)
2. **"How many false alarms?"** 2.3% of genuine bank calls reach amber, and 0.4% reach red, on calls the model never
   saw. One tap clears it and tells the family. (Appendix A)
3. **"Is my conversation uploaded?"** No. Speech-to-text and the scam check run on the phone, even in airplane mode.
   The family gets only the scam type. (Appendix B)
4. **"Why would a bank pay if it's free?"** The bank pays to have it inside its own app: the pay guard on its own
   payment screen, alerts into its fraud desk, and fewer reimbursed frauds. About ₹1 per protected customer a month.
5. **"What if she doesn't put it on speaker?"** Android doesn't give apps the caller's audio, so the card asks for
   speaker. The caller check and the pay guard work without it.
6. **"What doesn't work yet?"** Polite, scripted English scams can slip by, and over a loudspeaker recognition drops.
   We publish these misses in `docs/RESULTS.md` rather than hide them.

## The PowerPoint backup

Before the event, on the laptop that will present: open `docs/pitch/fonts/` and install **BricolageDeck-Regular**,
**BricolageDeck-Bold**, **Satoshi** (Regular, Medium, Bold) and **NotoSansDevanagari** (right-click, Install).
Without them PowerPoint swaps in its own fonts and the layout drifts. To carry the fonts inside the file, open the
.pptx in PowerPoint once on that laptop and save with File, Options, Save, "Embed fonts in the file".

Open it once and press F5 before the event: no repair prompt, the hand rises on the cover, and it glides into
slide 2.

## Rebuilding after an edit

Edit `docs/pitch/deck.html` (the hand is in `docs/pitch/hand.js`), then:

```bash
python tools/pitch_lint.py
```

```bash
python tools/pitch_build.py
```

```bash
python tools/pitch_pptx.py
```

The lint fails on AI-sounding words, em dashes, slogan triplets, gradient text, glass, glows and bouncy or linear
easing. The PowerPoint build takes about 10 minutes. Fonts: Bricolage Grotesque and Noto Sans Devanagari (OFL),
Satoshi (Fontshare, free licence).
