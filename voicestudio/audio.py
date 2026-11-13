"""Leitura, masterização e exportação de áudio."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf


def _resample(audio: np.ndarray, sr: int, target: int) -> np.ndarray:
    if sr == target:
        return audio
    import torch
    import torchaudio.functional as F

    out = F.resample(torch.from_numpy(audio).unsqueeze(0), sr, target)
    return out.squeeze(0).numpy()


def load_audio(path: str | Path, target_sr: int | None = None, max_seconds: float | None = None) -> tuple[np.ndarray, int]:
    """Lê qualquer áudio como mono float32 (opcionalmente só o início). Usa ffmpeg quando o formato não é suportado."""
    path = str(path)
    try:
        frames = int(max_seconds * sf.info(path).samplerate) if max_seconds else -1
        audio, sr = sf.read(path, frames=frames, dtype="float32", always_2d=True)
        audio = audio.mean(axis=1)
    except Exception:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise RuntimeError(
                "Formato de áudio não suportado sem ffmpeg. Converta para WAV/MP3/FLAC "
                "ou instale o ffmpeg no PATH."
            )
        sr = target_sr or 24000
        proc = subprocess.run(
            [ffmpeg, "-v", "error", "-i", path, *(["-t", str(max_seconds)] if max_seconds else []),
             "-vn", "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"],
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0 or not proc.stdout:
            raise RuntimeError(f"ffmpeg não conseguiu ler o arquivo: {proc.stderr.decode(errors='replace')[:300]}")
        audio = np.frombuffer(proc.stdout, dtype=np.float32).copy()
    if target_sr and sr != target_sr:
        audio, sr = _resample(audio, sr, target_sr), target_sr
    return np.ascontiguousarray(audio, dtype=np.float32), sr


def silence(seconds: float, sr: int) -> np.ndarray:
    return np.zeros(max(0, int(seconds * sr)), dtype=np.float32)


PRESETS = [
    ("📻  Radiodifusão", "broadcast", "Padrão de rádio/podcast — quente, comprimido, claro."),
    ("🎬  Cinema", "cinema", "Qualidade de cinema — reverberação ampla, compressão suave."),
    ("🎙  Podcast", "podcast", "Microfone próximo, íntimo — compressão pesada, sem reverberação."),
    ("🔇  Bruto", "raw", "Sem processamento — saída do modelo como está."),
    ("🌞  Quente", "warm", "Médios-graves realçados, sensação aconchegante."),
    ("✨  Brilhante", "bright", "Agudos cristalinos, presença reforçada, sensação arejada."),
]


def _chain(preset: str):
    from pedalboard import (Compressor, HighpassFilter, HighShelfFilter, Limiter, LowShelfFilter,
                            PeakFilter, Reverb)

    limiter = Limiter(threshold_db=-1.0)
    return {
        "broadcast": [HighpassFilter(80), Compressor(threshold_db=-18, ratio=3, attack_ms=5, release_ms=120),
                      HighShelfFilter(cutoff_frequency_hz=8000, gain_db=2), limiter],
        "podcast": [HighpassFilter(100), Compressor(threshold_db=-22, ratio=4.5, attack_ms=3, release_ms=100),
                    PeakFilter(cutoff_frequency_hz=3000, gain_db=1.5), limiter],
        "cinema": [HighpassFilter(60), Compressor(threshold_db=-20, ratio=2),
                   Reverb(room_size=0.35, wet_level=0.12, dry_level=0.9), limiter],
        "warm": [LowShelfFilter(cutoff_frequency_hz=220, gain_db=3), HighShelfFilter(cutoff_frequency_hz=8000, gain_db=-2),
                 Compressor(threshold_db=-18, ratio=2), limiter],
        "bright": [HighpassFilter(80), PeakFilter(cutoff_frequency_hz=3500, gain_db=2),
                   HighShelfFilter(cutoff_frequency_hz=7000, gain_db=4), limiter],
    }.get(preset, [])


def normalize(audio: np.ndarray, peak_db: float = -1.0) -> np.ndarray:
    audio = np.asarray(audio, dtype=np.float32)
    peak = float(np.abs(audio).max()) if audio.size else 0.0
    return audio * (10 ** (peak_db / 20) / peak) if peak > 1e-6 else audio


def master(audio: np.ndarray, sr: int, preset: str = "raw") -> np.ndarray:
    """Aplica a predefinição de masterização e limita o pico em -1 dBFS."""
    audio = np.asarray(audio, dtype=np.float32)
    if preset == "raw" or not audio.size:
        return audio
    try:
        from pedalboard import Pedalboard

        audio = Pedalboard(_chain(preset))(audio[np.newaxis, :], sr)[0]
    except ImportError:
        return audio
    return normalize(audio).astype(np.float32)


def save_audio(path: str | Path, audio: np.ndarray, sr: int) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), np.clip(audio, -1.0, 1.0), sr)


def _ts(t: float) -> str:
    ms = int(round(max(0.0, t) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def to_srt(segments: list[tuple[float, float, str]]) -> str:
    """segments: (início, fim, texto) em segundos."""
    blocks = []
    for i, (start, end, text) in enumerate(segments, 1):
        blocks.append(f"{i}\n{_ts(start)} --> {_ts(end)}\n{text.strip()}\n")
    return "\n".join(blocks)
