"""Modelos de IA: conferir se estão baixados e baixar (voz + transcrição).

Uso pelo instalador:  python -m voicestudio.models
"""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Callable

from . import engine  # só para os nomes dos modelos; não importa o torch

# rótulo -> (repositório, arquivos necessários dentro do snapshot, filtro de download, tamanho aproximado em bytes)
MODELS = {
    "Modelo de voz": (engine.TTS_MODEL, ("model.safetensors", "audio_tokenizer/model.safetensors"), None, 3_270_000_000),
    "Modelo de transcrição": (engine.ASR_MODEL, ("model.safetensors",), ["*.json", "*.txt", "model.safetensors"],
                              1_620_000_000),
}


def cache_dir(repo: str) -> Path:
    from huggingface_hub.constants import HF_HUB_CACHE

    return Path(HF_HUB_CACHE) / ("models--" + repo.replace("/", "--"))


def is_downloaded(label: str) -> bool:
    repo, needed, _, _ = MODELS[label]
    snapshots = cache_dir(repo) / "snapshots"
    return snapshots.is_dir() and any(all((snap / f).exists() for f in needed) for snap in snapshots.iterdir())


def status() -> dict[str, bool]:
    return {label: is_downloaded(label) for label in MODELS}


def missing() -> list[str]:
    return [label for label, ok in status().items() if not ok]


def _folder_size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file() and not f.is_symlink()) if path.exists() else 0


def download_all(log: Callable[[str], None] = print, progress: Callable[[int, int], None] = lambda i, n: None) -> None:
    """Baixa o que estiver faltando. O download continua de onde parou se for interrompido."""
    from huggingface_hub import snapshot_download

    todo = missing()
    total = sum(MODELS[label][3] for label in todo) or 1
    done_before = 0
    for label in todo:
        repo, _, patterns, size = MODELS[label]
        log(f"Baixando {label.lower()} ({size / 1e9:.1f} GB)…")
        stop = threading.Event()

        def monitor(repo=repo, size=size, base=done_before, label=label):
            last = -1
            while not stop.wait(2.0):
                got = min(size, _folder_size(cache_dir(repo) / "blobs"))
                progress(int((base + got) / total * 1000), 1000)
                pct = int(got / size * 100)
                if pct // 5 != last // 5:  # uma linha a cada 5%
                    last = pct
                    log(f"{label}: {pct}%  ({got / 1e9:.2f} de {size / 1e9:.2f} GB)")

        watcher = threading.Thread(target=monitor, daemon=True)
        watcher.start()
        try:
            snapshot_download(repo, allow_patterns=patterns)
        finally:
            stop.set()
            watcher.join(timeout=3)
        done_before += size
        log(f"{label}: download concluído.")
    progress(1000, 1000)


if __name__ == "__main__":
    started = time.time()
    need = missing()
    if not need:
        print("Modelos de IA já estão baixados.")
    else:
        print("Faltam:", ", ".join(need))
        download_all()
        print(f"Modelos prontos em {time.time() - started:.0f} s.")
