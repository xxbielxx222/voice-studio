"""Motor de síntese (OmniVoice, k2-fsa) e transcrição (Whisper), ambos locais."""
from __future__ import annotations

import ast
import gc
import importlib.util
import inspect
import threading
from pathlib import Path
from typing import Callable

import numpy as np

from .audio import _resample, load_audio
from .speak import WHISPER_LANG, fidelity, prepare
from .voicebank import Voice, VoiceBank

TTS_MODEL = "k2-fsa/OmniVoice"
ASR_MODEL = "openai/whisper-large-v3-turbo"
Log = Callable[[str], None]
ANCHOR_TEXT = {
    "pt": "Olá, esta é a minha voz. Vou falar com calma e clareza, do começo ao fim.",
    "en": "Hello, this is my voice. I will speak calmly and clearly, from start to finish.",
    "es": "Hola, esta es mi voz. Voy a hablar con calma y claridad, de principio a fin.",
}


def model_languages() -> list[tuple[str, str]]:
    """(nome, código) de todos os idiomas do modelo, lidos do pacote sem importar o torch."""
    try:
        spec = importlib.util.find_spec("omnivoice")
        source = (Path(spec.origin).parent / "utils" / "lang_map.py").read_text(encoding="utf-8")
        for node in ast.parse(source).body:
            target = node.targets[0] if isinstance(node, ast.Assign) else getattr(node, "target", None)
            if getattr(target, "id", "") == "LANG_NAME_TO_ID":
                table = ast.literal_eval(node.value)
                return sorted((name.title(), code) for name, code in table.items())
    except Exception:
        pass
    return []


class Engine:
    def __init__(self, bank: VoiceBank):
        self.bank = bank
        self.model = None
        self.asr = None
        self.device = "cpu"
        self.device_pref = "auto"  # auto | cuda | cpu
        self._lock = threading.RLock()  # uma inferência por vez na GPU
        self._prompts: dict[str, object] = {}
        self._gen_params: set[str] = set()

    # ---------- ciclo de vida ----------
    @property
    def loaded(self) -> bool:
        return self.model is not None

    @property
    def sample_rate(self) -> int:
        return int(getattr(self.model, "sampling_rate", 24000) or 24000)

    def load(self, log: Log = print) -> None:
        if self.loaded:
            return
        import torch
        from omnivoice import OmniVoice

        self.device = self._pick_device()
        dtype = torch.float16 if self.device.startswith("cuda") else torch.float32
        log(f"Carregando {TTS_MODEL} em {self.device} (o primeiro uso baixa o modelo)…")
        self.model = OmniVoice.from_pretrained(TTS_MODEL, device_map=self.device, dtype=dtype)
        self._gen_params = set(inspect.signature(self.model.generate).parameters)
        log("Modelo de voz pronto.")

    def _pick_device(self) -> str:
        import torch

        if self.device_pref == "cpu":
            return "cpu"
        if torch.cuda.is_available():
            return "cuda:0"
        if self.device_pref == "cuda":
            raise RuntimeError("GPU NVIDIA (CUDA) não disponível neste computador. Escolha Automático ou Apenas CPU.")
        return "cpu"

    def warm_up(self, log: Log = print) -> None:
        """Deixa voz e transcrição prontas na memória, para a primeira geração não esperar."""
        self.load(log)
        with self._lock:
            self._asr(log)

    def unload(self) -> None:
        with self._lock:
            self.model = None
            self.asr = None
            self._prompts.clear()
            gc.collect()
            try:
                import torch

                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except ImportError:
                pass

    # ---------- síntese ----------
    def _voice_kwargs(self, voice: Voice | None, log: Log) -> dict:
        if voice is None:
            return {}
        if voice.kind == "design" and not self.bank.ref_path(voice).exists():
            return {"instruct": voice.instruct} if voice.instruct else {}
        prompt = self._prompts.get(voice.id)
        if prompt is None:
            log(f"Preparando a voz “{voice.name}”…")
            ref = str(self.bank.ref_path(voice))
            if not voice.ref_text:
                # Transcreve com o mesmo Whisper da aba Voz para Texto, em vez de deixar o
                # OmniVoice carregar uma segunda cópia na VRAM.
                voice.ref_text = self.transcribe(ref, None, log)[0]
                self.bank.save(voice)
            prompt = self.model.create_voice_clone_prompt(ref_audio=ref, ref_text=voice.ref_text or None)
            self._prompts[voice.id] = prompt
        return {"voice_clone_prompt": prompt}

    def _anchor(self, voice: Voice, text: str, steps: int, language: str | None, log: Log) -> None:
        """Voz de design/automática: gera uma frase-semente e a usa como referência fixa.

        Sem isso o modelo sorteia um timbre diferente a cada linha do roteiro.
        """
        seed = ANCHOR_TEXT.get(language or "")
        if not seed:  # idioma desconhecido: repete o próprio texto até dar uma amostra útil
            seed = text if len(text) >= 60 else " ".join([text] * (60 // max(1, len(text)) + 1))
        kwargs = {"text": seed, "num_step": steps}
        if voice.instruct:
            kwargs["instruct"] = voice.instruct
        if language and "language" in self._gen_params:
            kwargs["language"] = language
        log(f"Criando o timbre da voz “{voice.name}”…")
        sample = np.asarray(self.model.generate(**kwargs)[0], dtype=np.float32).reshape(-1)
        self.bank.anchor(voice, sample, self.sample_rate, seed)

    def synth(
        self,
        text: str,
        voice: Voice | None = None,
        *,
        speed: float = 1.0,
        steps: int = 32,
        guidance: float = 2.0,
        language: str | None = None,
        log: Log = print,
    ) -> np.ndarray:
        text = text.strip()
        if not text:
            raise ValueError("Texto vazio.")
        self.load(log)
        with self._lock:
            if voice is not None and voice.kind == "design" and not self.bank.ref_path(voice).exists():
                self._anchor(voice, text, int(steps), language, log)
            kwargs = {"text": text, "num_step": int(steps), **self._voice_kwargs(voice, log)}
            if abs(speed - 1.0) > 1e-3:
                kwargs["speed"] = float(speed)
            if "kwargs" in self._gen_params or "guidance_scale" in self._gen_params:
                kwargs["guidance_scale"] = float(guidance)
            if language and "language" in self._gen_params:
                kwargs["language"] = language
            # O modelo falha de vez em quando em frases muito curtas (tensor vazio) ou devolve
            # áudio sem conteúdo; como a geração é sorteada, tentar de novo costuma resolver.
            failure = None
            for _ in range(3):
                try:
                    audio = np.asarray(self.model.generate(**kwargs)[0], dtype=np.float32).reshape(-1)
                except RuntimeError as exc:
                    failure = exc
                    continue
                if len(audio) >= 0.15 * self.sample_rate:
                    return audio
            raise RuntimeError("O modelo não conseguiu gerar esta linha. Tente reescrever a frase ou juntá-la "
                               "com a anterior.") from failure

    # ---------- conferência ----------
    def synth_checked(
        self,
        text: str,
        voice: Voice | None = None,
        *,
        language: str | None = None,
        tries: int = 3,
        accept: float = 0.95,
        log: Log = print,
        **kwargs,
    ) -> tuple[np.ndarray, float, str]:
        """Gera, transcreve o resultado e regera se as palavras não baterem.

        Devolve (áudio, fidelidade 0..1, o que foi ouvido) da melhor tentativa.
        Vale para qualquer idioma: em Automático, usa o idioma que o Whisper detectar.
        """
        spoken = prepare(text, language)
        best = None
        for attempt in range(1, tries + 1):
            audio = self.synth(spoken, voice, language=language, log=log, **kwargs)
            heard, detected = self._hear(_resample(audio, self.sample_rate, 16000), language, log)
            score = fidelity(spoken, heard, language or detected)
            if best is None or score > best[1]:
                best = (audio, score, heard)
            if score >= accept:
                break
            if attempt < tries:
                log(f"Conferência {score:.0%} — ouvi: “{heard}”. Gerando de novo ({attempt + 1}/{tries})…")
        return best

    # ---------- transcrição ----------
    def _asr(self, log: Log):
        import torch
        from transformers import pipeline

        if self.asr is None:
            device = self._pick_device()
            dtype = torch.float16 if device.startswith("cuda") else torch.float32
            log(f"Carregando {ASR_MODEL} em {device}…")
            try:
                self.asr = pipeline("automatic-speech-recognition", model=ASR_MODEL, dtype=dtype, device=device)
            except TypeError:  # transformers antigos
                self.asr = pipeline("automatic-speech-recognition", model=ASR_MODEL, torch_dtype=dtype, device=device)
        return self.asr

    def _run_asr(self, audio16k: np.ndarray, language: str | None, log: Log) -> dict:
        sample = {"raw": audio16k, "sampling_rate": 16000}
        with self._lock:
            asr = self._asr(log)
            # Tenta do mais específico ao mais simples: o Whisper não conhece todos os idiomas do
            # modelo de voz, e versões antigas não aceitam return_language.
            attempts = [({"language": language}, True), ({}, True), ({}, False)] if language else [({}, True), ({}, False)]
            for extra, with_lang in attempts:
                try:
                    return asr(dict(sample), return_timestamps=True, generate_kwargs={"task": "transcribe", **extra},
                               **({"return_language": True} if with_lang else {}))
                except (TypeError, ValueError):
                    continue
            raise RuntimeError("Não foi possível transcrever o áudio.")

    def _hear(self, audio16k: np.ndarray, language: str | None, log: Log) -> tuple[str, str | None]:
        """Texto ouvido e idioma detectado (código do app), para a conferência."""
        out = self._run_asr(audio16k, language, log)
        names = [c.get("language") for c in out.get("chunks") or [] if c.get("language")]
        return out["text"].strip(), WHISPER_LANG.get(str(names[0]).lower()) if names else None

    def transcribe(self, path: str, language: str | None = None, log: Log = print):
        """Devolve (texto, segmentos[(início, fim, texto)])."""
        audio, sr = load_audio(path, 16000)
        log(f"Transcrevendo {len(audio) / sr:.0f} s de áudio…")
        out = self._run_asr(audio, language, log)
        total = len(audio) / sr
        segments = []
        for chunk in out.get("chunks") or []:
            start, end = chunk.get("timestamp") or (None, None)
            if start is None:
                continue
            segments.append((float(start), float(end if end is not None else total), chunk["text"].strip()))
        return out["text"].strip(), segments
