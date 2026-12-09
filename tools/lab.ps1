# The laptop check on the RTX laptop (Ryzen 9, RTX 5070, 16 GB): set up once, train once, then serve the phones.
#
#   powershell -ExecutionPolicy Bypass -File tools\lab.ps1            # set up (first time) and start the server
#   powershell -ExecutionPolicy Bypass -File tools\lab.ps1 -Train     # also: make voice clones, embed, fit the head (~1 h)
#   powershell -ExecutionPolicy Bypass -File tools\lab.ps1 -Serve     # just start the server (already set up)
#
# What it installs, all inside this repo (nothing system-wide):
#   .venv-lab         the server: PyTorch for CUDA 12.8 (RTX 50 series needs it), DF-Arena 1B, speech-to-text
#   .venv-f5          F5-TTS, only to make training clones (-Train)
#   .venv-chatterbox  Chatterbox Multilingual, only to make clones (-Train)
# Models land in models\hf (DF-Arena 1B, 4.6 GB) and data\datasets\asr (speech-to-text, ~1 GB).
#
# Windows may ask whether Python can accept connections on private networks the first time the server starts:
# allow it for private networks, or the phones can't reach it. The phones and this laptop must share a Wi-Fi.
param([switch]$Train, [switch]$Serve, [switch]$NoAsr)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = "py"
if (-not (Get-Command py -ErrorAction SilentlyContinue)) { $py = "python" }

function Venv($name, [string[]]$packages, [switch]$Cuda) {
    if (-not (Test-Path "$name\Scripts\python.exe")) {
        Write-Host "== creating $name" -ForegroundColor Cyan
        & $py -3.12 -m venv $name
        & "$name\Scripts\python.exe" -m pip install -q --upgrade pip
        if ($packages) { & "$name\Scripts\python.exe" -m pip install -q @packages }
        # last, so a package that pins an older PyTorch (Chatterbox does) still gets one that runs on an RTX 50 card
        if ($Cuda) { & "$name\Scripts\python.exe" -m pip install -q --upgrade --force-reinstall --no-deps torch torchaudio --index-url https://download.pytorch.org/whl/cu128 }
    }
    return "$name\Scripts\python.exe"
}

if (-not $Serve) {
    $lab = Venv ".venv-lab" @("-r", "requirements.txt", "einops", "qrcode", "sherpa-onnx", "edge-tts", "gTTS", "piper-tts", "onnxruntime", "onnx") -Cuda
    & $lab -c "import torch; ok = torch.cuda.is_available(); print('GPU:', torch.cuda.get_device_name(0) if ok else 'NOT FOUND (update the NVIDIA driver: the RTX 50 series needs 570 or newer)')"

    Write-Host "== DF-Arena 1B (4.6 GB, once)" -ForegroundColor Cyan
    & $lab -c @"
from huggingface_hub import hf_hub_download, snapshot_download
snapshot_download('Speech-Arena-2025/DF_Arena_1B_V_1', local_dir='models/hf/df_arena_1b')
hf_hub_download('facebook/wav2vec2-xls-r-1b', 'config.json', local_dir='models/hf/xls-r-1b')
print('ok')
"@

    if (-not $NoAsr) {
        $asr = "sherpa-onnx-omnilingual-asr-1600-languages-1B-ctc-v2-int8-2026-02-05"
        if (-not (Test-Path "data\datasets\asr\$asr\model.int8.onnx")) {
            Write-Host "== speech-to-text: Omnilingual ASR 1B (once)" -ForegroundColor Cyan
            New-Item -ItemType Directory -Force "data\datasets\asr" | Out-Null
            $tar = "data\datasets\asr\$asr.tar.bz2"
            Invoke-WebRequest "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/$asr.tar.bz2" -OutFile $tar
            tar -xjf $tar -C "data\datasets\asr"
            Remove-Item $tar
        }
    }
}

if ($Train) {
    $lab = ".venv-lab\Scripts\python.exe"
    Write-Host "== training data: real speakers and older AI voices (FLEURS, ASVspoof, IndicSynth, edge-tts, Piper, gTTS)" -ForegroundColor Cyan
    if (-not (Test-Path "data\datasets\vhead\google__fleurs\parquet-data\bn_in")) {
        & $lab data\datasets\vhead\fetch.py
        & $lab data\datasets\vhead\fetch2.py
    }
    if (-not (Test-Path "data\clips\voice_head\edge-tts")) { & $lab -m ml.voice_head gen }

    Write-Host "== voice clones of real speakers (F5-TTS, Chatterbox) on the GPU" -ForegroundColor Cyan
    & $lab -m ml.voiceguard refs
    $f5 = Venv ".venv-f5" @("f5-tts", "soundfile") -Cuda
    & $f5 ml\clone_gen.py --engine f5 --refs data\clips\voiceguard\refs.json --out data\clips\voiceguard\clones
    $cb = Venv ".venv-chatterbox" @("chatterbox-tts", "soundfile") -Cuda
    & $cb ml\clone_gen.py --engine chatterbox --refs data\clips\voiceguard\refs.json --out data\clips\voiceguard\clones

    Write-Host "== DF-Arena on every clip, through phone lines" -ForegroundColor Cyan
    & $lab -m ml.voiceguard embed
    Write-Host "== our head, the threshold, and the held-out report" -ForegroundColor Cyan
    & $lab -m ml.voiceguard fit
    & $lab -m ml.voiceguard eval data\kit
}

Write-Host "== starting the laptop check (Ctrl+C to stop)" -ForegroundColor Green
$args_ = @("-m", "engine.lab")
if ($NoAsr) { $args_ += "--no-asr" }
& ".venv-lab\Scripts\python.exe" @args_
