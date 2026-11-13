"""Pacote de vozes de exemplo do Voice Studio.

São vozes sintéticas criadas aqui mesmo pelo modelo, a partir de uma descrição
(gênero, idade, tom) — não são gravações nem vozes de outro programa.
"""
from __future__ import annotations

from typing import Callable

import numpy as np

from .audio import load_audio
from .voicebank import Voice, VoiceBank

SEED_TEXT = "Olá, esta é a minha voz. Vou falar com calma e clareza, do começo ao fim, para você ouvir como eu soo."
# (nome, descrição mostrada, instrução para o modelo, gênero esperado para conferência: "f", "m" ou None)
PACK = [
    ("Lívia", "Feminina, jovem, tom agudo", "female, young adult, high pitch", "f"),
    ("Clara", "Feminina, jovem, tom médio", "female, young adult, moderate pitch", "f"),
    ("Helena", "Feminina, meia-idade, tom médio", "female, middle-aged, moderate pitch", "f"),
    ("Marina", "Feminina, meia-idade, tom grave", "female, middle-aged, low pitch", "f"),
    ("Beatriz", "Feminina, adolescente, tom agudo", "female, teenager, high pitch", "f"),
    ("Lúcia", "Feminina, idosa, tom médio", "female, elderly, moderate pitch", "f"),
    ("Sofia", "Feminina, criança, tom muito agudo", "female, child, very high pitch", None),
    ("Íris", "Feminina, jovem, sussurro", "female, young adult, whisper", None),
    ("Rafael", "Masculina, jovem, tom médio", "male, young adult, moderate pitch", "m"),
    ("Tomás", "Masculina, jovem, tom agudo", "male, young adult, high pitch", "m"),
    ("Bruno", "Masculina, jovem, tom grave", "male, young adult, low pitch", "m"),
    ("Otávio", "Masculina, meia-idade, tom grave", "male, middle-aged, low pitch", "m"),
    ("Heitor", "Masculina, meia-idade, tom muito grave", "male, middle-aged, very low pitch", "m"),
    ("Caio", "Masculina, adolescente, tom médio", "male, teenager, moderate pitch", "m"),
    ("Antônio", "Masculina, idoso, tom grave", "male, elderly, low pitch", "m"),
    ("Noel", "Masculina, meia-idade, sussurro", "male, middle-aged, whisper", None),
]


def median_pitch(path) -> float:
    """Tom fundamental mediano (Hz) da fala; 0 se não houver trecho vozeado."""
    import librosa

    audio, sr = load_audio(path, 16000)
    f0, voiced, _ = librosa.pyin(audio, fmin=60, fmax=500, sr=sr)
    f0 = f0[voiced] if voiced is not None else f0[~np.isnan(f0)]
    return float(np.median(f0)) if len(f0) else 0.0


def create_pack(engine, bank: VoiceBank, log: Callable[[str], None] = print,
                progress: Callable[[int, int], None] = lambda i, n: None,
                cancelled: Callable[[], bool] = lambda: False) -> int:
    """Cria as vozes do pacote que ainda não existem na biblioteca. Devolve quantas criou."""
    existing = {v.name for v in bank.list() if v.factory}
    todo = [p for p in PACK if p[0] not in existing]
    engine.load(log)
    made = 0
    for i, (name, note, instruct, gender) in enumerate(todo):
        if cancelled():
            break
        progress(i, len(todo))
        best = None
        for attempt in range(8):  # a descrição nem sempre "pega": confere o gênero pelo tom e sorteia de novo
            voice = bank.session_design(instruct, key=f"pack|{name}|{attempt}")
            voice.name = name
            if not bank.ref_path(voice).exists():
                with engine._lock:
                    engine._anchor(voice, SEED_TEXT, 32, "pt", lambda *_: None)
            pitch = median_pitch(bank.ref_path(voice)) if gender else 0.0
            ok = gender is None or (pitch > 165 if gender == "f" else 0 < pitch < 190)
            if best is None or ok:
                best = (voice, pitch, ok)
            if ok:
                break
        voice, pitch, ok = best
        saved = bank.promote(voice, name, note=note, factory=True)
        made += 1
        log(f"Voz de exemplo criada: {saved.name} — {note}" + (f" ({pitch:.0f} Hz)" if pitch else "")
            + ("" if ok else "  ⚠ o tom não bateu com a descrição"))
    progress(len(todo), len(todo))
    return made
