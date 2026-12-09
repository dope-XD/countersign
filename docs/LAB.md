# The laptop check

The phone's own voice check is small, so it can run on a phone. It misses a lot of today's AI voices, the ones that
sound just like a person. The laptop check runs a much bigger model on a laptop with a graphics card, and the phones
send it their calls over the same Wi-Fi.

## What it catches

- **AI voices and copied (cloned) voices.** DF-Arena 1B, an open detector trained on modern voice generators, plus
  our own layer on top trained on Indian speakers, voice clones made with F5-TTS and Chatterbox, and phone-line sound.
- **Scam talk**, with a bigger speech-to-text model than the phone has.

A paired phone sends every call from the first second. A calm cloned voice saying "Mummy, it's me" hasn't said
anything scammy yet, so waiting for scam words would be too late.

What the card shows:
- The voice is AI-made, and nothing else is wrong yet: **amber**, "This caller's voice sounds AI-made."
- AI voice **and** they ask for money, an OTP or a remote app: **red**.
- An AI voice alone is never red, because banks' recorded reminders are AI voices too.

## Setting it up (the RTX laptop)

You need Python 3.12, an NVIDIA driver from 2025 or later (the RTX 50 series needs 570+), and about 15 GB of disk.

```powershell
powershell -ExecutionPolicy Bypass -File tools\lab.ps1 -Train
```

The first time, this:
1. installs everything into `.venv-lab`;
2. downloads DF-Arena 1B (4.6 GB) and the speech-to-text model;
3. makes the voice clones;
4. trains our layer and prints how well it does on voices it never saw;
5. starts the server.

After that, just:

```powershell
powershell -ExecutionPolicy Bypass -File tools\lab.ps1 -Serve
```

If Windows asks whether Python may accept connections, allow it on **private** networks.

## Pairing a phone

The laptop prints a QR code. On the phone: **Settings → Laptop check → Scan the laptop's code**. It then says
"Connected: DF-Arena 1B on the laptop's GPU". Calls only go to the laptop while the phone and the laptop are on the
same Wi-Fi. Without it, the phone carries on with its own checks.

## Privacy

Audio stays in the laptop's memory for the length of the call and is then dropped. Nothing is saved, and only phones
holding the pairing key can connect.

## How good is it?

`models/eval/voiceguard.json` holds the numbers from the last training run. The test voices are ones it never
trained on: a whole voice-cloning engine it never saw (Chatterbox), clones of people it never heard, Piper, held-out
edge-tts voices, and real Indian speakers it never heard. The threshold is set so that about 1 in 100 four-second
pieces of a real person's voice goes over it, and a call is only flagged when 3 of 5 pieces agree.

## Licences

DF-Arena 1B is non-commercial (research and demo use), like the AntiDeepfake weights the phone uses. A bank would
license a detector for production.
