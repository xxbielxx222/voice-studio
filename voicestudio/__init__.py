"""Voice Studio — estúdio local de TTS, clonagem e design de voz."""
import os
from pathlib import Path

# O backend xet do Hugging Face travou o download nesta máquina; o HTTP comum não.
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

APP_NAME = "Voice Studio"
VERSION = "0.1.0"
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
VOICES_DIR = DATA_DIR / "voices"
OUTPUT_DIR = ROOT / "output"
for _d in (VOICES_DIR, OUTPUT_DIR):
    _d.mkdir(parents=True, exist_ok=True)
