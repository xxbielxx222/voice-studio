"""Divisão de texto em linhas de roteiro e importação de .srt."""
from __future__ import annotations

import re

SPLIT_MODES = [
    ("Automático (ponto final)", "auto"),
    ("Final de frase (. ! ?)", "sentence"),
    ("Nova linha", "newline"),
    ("Linha em branco", "blank"),
]
_SRT_TIME = re.compile(r"\d\d:\d\d:\d\d[,.]\d{3}\s*-->\s*\d\d:\d\d:\d\d[,.]\d{3}")
_SENTENCE = re.compile(r"(?<=[.!?…。！？])\s+")


def parse_srt(text: str) -> list[str]:
    lines = []
    for block in re.split(r"\n\s*\n", text.strip()):
        body = [ln.strip() for ln in block.splitlines()
                if ln.strip() and not _SRT_TIME.search(ln) and not ln.strip().isdigit()]
        if body:
            lines.append(" ".join(body))
    return lines


def split_text(text: str, mode: str = "auto", max_chars: int = 220) -> list[str]:
    """Devolve as linhas de roteiro. Texto em formato .srt é reconhecido sozinho."""
    text = text.replace("\r\n", "\n").strip()
    if not text:
        return []
    if _SRT_TIME.search(text):
        return parse_srt(text)
    if mode == "blank":
        parts = [" ".join(p.split()) for p in re.split(r"\n\s*\n", text)]
    elif mode == "newline":
        parts = [p.strip() for p in text.splitlines()]
    else:
        parts = [s.strip() for para in text.splitlines() for s in _SENTENCE.split(para)]
        if mode == "auto":  # junta frases curtas para a fala não ficar picotada
            merged: list[str] = []
            for s in filter(None, parts):
                if merged and len(merged[-1]) + len(s) + 1 <= max_chars:
                    merged[-1] += " " + s
                else:
                    merged.append(s)
            parts = merged
    return [p for p in parts if p]
