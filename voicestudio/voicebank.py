"""Biblioteca de vozes em disco: uma pasta por voz, com meta.json e ref.wav.

Nada de pickle: só JSON e WAV, então uma voz copiada de terceiros não executa código.
Vozes de sessão (id "tmp-…") vivem em data/_session e somem ao reabrir o app.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import uuid
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import soundfile as sf

from . import VOICES_DIR
from .audio import load_audio, save_audio

REF_SECONDS = 12.0  # amostras maiores são cortadas: referência longa estoura a VRAM e piora a clonagem
ANCHOR_MIN, ANCHOR_MAX = 1.5, 12.0
SESSION = "tmp-"


@dataclass
class Voice:
    id: str
    name: str
    kind: str  # "clone" | "design"
    instruct: str = ""
    ref_text: str = ""
    created: str = field(default_factory=lambda: time.strftime("%Y-%m-%dT%H:%M:%S"))
    note: str = ""          # descrição curta mostrada na biblioteca
    factory: bool = False   # voz do pacote de exemplo

    @property
    def label(self) -> str:
        return f"{self.name}  ·  {self.note or ('clonada' if self.kind == 'clone' else 'design')}"


def _digest(*parts: str) -> str:
    return hashlib.md5("|".join(parts).encode("utf-8")).hexdigest()[:10]


def _trim_ref(audio: np.ndarray, sr: int) -> tuple[np.ndarray, bool]:
    """Corta a amostra em até REF_SECONDS, no ponto mais silencioso depois dos 6 s."""
    if len(audio) <= REF_SECONDS * sr:
        return audio, False
    frame, lo, hi = int(0.05 * sr), int(6 * sr), int(REF_SECONDS * sr)
    n = (hi - lo) // frame
    rms = np.sqrt((audio[lo:lo + n * frame].reshape(n, frame) ** 2).mean(axis=1))
    return audio[: lo + int(np.argmin(rms)) * frame + frame // 2], True


class VoiceBank:
    def __init__(self, root: Path = VOICES_DIR):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.session = self.root.parent / "_session"
        shutil.rmtree(self.session, ignore_errors=True)
        self._clips: dict[str, bool] = {}  # trecho preparado -> foi cortado?

    def _dir(self, voice_id: str) -> Path:
        return (self.session if voice_id.startswith(SESSION) else self.root) / voice_id

    def ref_path(self, voice: Voice) -> Path:
        return self._dir(voice.id) / "ref.wav"

    def list(self) -> list[Voice]:
        voices = []
        for meta in self.root.glob("*/meta.json"):
            try:
                voices.append(Voice(**json.loads(meta.read_text(encoding="utf-8"))))
            except (ValueError, TypeError):
                continue
        return sorted(voices, key=lambda v: (v.factory, v.name.lower()))  # as suas primeiro, depois as de exemplo

    def save(self, voice: Voice) -> None:
        d = self._dir(voice.id)
        d.mkdir(parents=True, exist_ok=True)
        (d / "meta.json").write_text(json.dumps(asdict(voice), ensure_ascii=False, indent=2), encoding="utf-8")

    # ---------- vozes de sessão ----------
    def ref_clip(self, source_audio: str) -> tuple[Path, bool, float]:
        """Prepara o trecho usado como amostra. Devolve (arquivo, foi cortado?, segundos)."""
        key = _digest(source_audio, str(os.path.getmtime(source_audio)))
        clip = self.session / "clips" / f"{key}.wav"
        if key not in self._clips:
            audio, sr = load_audio(source_audio, 24000, max_seconds=60)
            if audio.size < sr:
                raise ValueError("O áudio de amostra é curto demais (use de 5 a 10 segundos).")
            audio, self._clips[key] = _trim_ref(audio, sr)
            save_audio(clip, audio, sr)
        return clip, self._clips[key], sf.info(str(clip)).duration

    def session_clone(self, source_audio: str, ref_text: str = "") -> Voice:
        """Voz clonada a partir de um arquivo, ainda não salva na biblioteca."""
        clip, _, seconds = self.ref_clip(source_audio)
        text = ref_text.strip()
        if len(text) > 30 * seconds:  # texto grande demais para o trecho: não corresponde à amostra
            text = ""
        voice = Voice(SESSION + _digest("clone", clip.name, text), Path(source_audio).stem, "clone", ref_text=text)
        if not self.ref_path(voice).exists():
            self.ref_path(voice).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(clip, self.ref_path(voice))
            self.save(voice)
        return voice

    def session_design(self, instruct: str, key: str = "") -> Voice:
        """Voz por descrição. Sem ref.wav até ser ancorada na primeira frase gerada."""
        voice = Voice(SESSION + _digest("design", instruct, key), "Design", "design", instruct=instruct)
        meta = self._dir(voice.id) / "meta.json"
        if meta.exists():  # recupera a transcrição da âncora
            voice = Voice(**json.loads(meta.read_text(encoding="utf-8")))
        return voice

    def anchor(self, voice: Voice, audio: np.ndarray, sr: int, text: str) -> bool:
        """Fixa a voz de design: a frase gerada vira a referência das próximas."""
        seconds = len(audio) / sr
        if seconds < ANCHOR_MIN:
            return False
        if seconds > ANCHOR_MAX:  # corta e deixa o texto ser transcrito depois
            audio, text = audio[: int(ANCHOR_MAX * sr)], ""
        save_audio(self.ref_path(voice), audio, sr)
        voice.ref_text = text
        self.save(voice)
        return True

    # ---------- biblioteca ----------
    def promote(self, voice: Voice, name: str, note: str = "", factory: bool = False) -> Voice:
        """Copia uma voz (de sessão ou não) para a biblioteca com um nome."""
        saved = Voice(uuid.uuid4().hex[:8], name.strip(), voice.kind, voice.instruct, voice.ref_text,
                      note=note, factory=factory)
        self._dir(saved.id).mkdir(parents=True, exist_ok=True)
        if self.ref_path(voice).exists():
            shutil.copyfile(self.ref_path(voice), self.ref_path(saved))
        self.save(saved)
        return saved

    def add_clone(self, name: str, source_audio: str, ref_text: str = "") -> Voice:
        return self.promote(self.session_clone(source_audio, ref_text), name)

    def add_design(self, name: str, instruct: str) -> Voice:
        return self.promote(self.session_design(instruct), name)

    def backup(self, voices: list[Voice], zip_path: str | Path) -> int:
        """Grava as vozes num .zip (uma pasta por voz, com meta.json e ref.wav)."""
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
            for voice in voices:
                for name in ("meta.json", "ref.wav"):
                    f = self._dir(voice.id) / name
                    if f.exists():
                        z.write(f, f"{voice.id}/{name}")
        return len(voices)

    def restore(self, zip_path: str | Path) -> int:
        """Importa vozes de um backup. Só lê meta.json e ref.wav; os caminhos de destino são nossos."""
        count = 0
        with zipfile.ZipFile(zip_path) as z:
            names = set(z.namelist())
            for meta in sorted(n for n in names if n.count("/") == 1 and n.endswith("/meta.json")):
                try:
                    data = json.loads(z.read(meta).decode("utf-8"))
                    voice = Voice(uuid.uuid4().hex[:8], str(data["name"]), str(data["kind"]),
                                  str(data.get("instruct", "")), str(data.get("ref_text", "")),
                                  note=str(data.get("note", "")), factory=bool(data.get("factory", False)))
                except (ValueError, KeyError, TypeError):
                    continue
                if voice.kind not in ("clone", "design"):
                    continue
                self.save(voice)
                ref = meta.rsplit("/", 1)[0] + "/ref.wav"
                if ref in names and z.getinfo(ref).file_size < 50_000_000:
                    self.ref_path(voice).write_bytes(z.read(ref))
                count += 1
        return count

    def delete(self, voice_id: str) -> None:
        d = self._dir(voice_id)
        if d.is_dir() and d.parent in (self.root, self.session):
            shutil.rmtree(d)
