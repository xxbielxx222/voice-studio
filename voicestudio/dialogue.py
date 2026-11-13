"""Parser de roteiro com vários locutores.

Sintaxe aceita, uma fala por linha:
    <Ana> Oi, tudo bem?
    <Ana>: Oi, tudo bem?
    Ana: Oi, tudo bem?
Linhas em branco e iniciadas por # são ignoradas. Uma linha sem locutor
continua a fala do locutor anterior (ou do "Narrador" se for a primeira).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_TAGGED = re.compile(r"^<\s*([^<>\s]+)\s*>\s*:?\s*(.*)$")
_PLAIN = re.compile(r"^([A-Za-zÀ-ÿ0-9_\-]{1,24})\s*:\s+(.+)$")
DEFAULT_SPEAKER = "Narrador"


@dataclass
class Line:
    speaker: str
    text: str


def parse(script: str) -> list[Line]:
    lines: list[Line] = []
    names: dict[str, str] = {}  # minúsculo -> grafia da primeira ocorrência
    current = DEFAULT_SPEAKER
    for raw in script.splitlines():
        raw = raw.strip()
        if not raw or raw.startswith("#"):
            continue
        m = _TAGGED.match(raw) or _PLAIN.match(raw)
        if m:
            current = names.setdefault(m.group(1).lower(), m.group(1))
            text = m.group(2).strip()
        else:
            text = raw
        if text:
            lines.append(Line(current, text))
    return lines


def speakers(lines: list[Line]) -> list[str]:
    seen: list[str] = []
    for ln in lines:
        if ln.speaker not in seen:
            seen.append(ln.speaker)
    return seen


SAMPLE = """# ============================================================
# DIÁLOGO DE EXEMPLO — Voice Studio
# ============================================================
#
# Sintaxe:
#   <NomeDoPersonagem> conteúdo da fala
#   <NomeDoPersonagem>: conteúdo da fala      (também aceito)
#
# Regras:
#   • Uma linha = uma fala
#   • Comece a linha com <Nome>, uma única palavra, sem espaços dentro
#   • Maiúsculas e minúsculas não importam: <Ana> e <ana> são a mesma pessoa
#   • Linhas em branco e linhas começando com # (como esta) são ignoradas
#   • Uma linha sem <Nome> continua a fala do personagem anterior
#
# Depois de pressionar "Analisar diálogo":
#   1. O roteiro vira linhas na tabela, com a coluna "Personagem"
#   2. O painel "Atribuição de vozes" lista os personagens encontrados
#   3. Escolha uma voz da biblioteca para cada um (ou deixe em Automática)
#   4. Pressione "Iniciar processamento" — cada linha usa a voz do seu personagem
#
# Exemplo de diálogo curto:
# ============================================================

<Apresentador>: Olá a todos, hoje a conversa é sobre inteligência artificial.
<Ana>: Oi, pessoal! Que bom estar aqui com vocês.
<Bruno>: Obrigado pelo convite. Por onde a gente começa?
<Apresentador>: Pelo básico: o que mudou no último ano?
<Ana>: Muita coisa. As ferramentas ficaram mais rápidas e mais fáceis de usar.
<Bruno>: E mais baratas também, o que colocou muita gente nova no jogo.
<Apresentador>: Ótimo ponto. Vamos aos exemplos práticos.
"""
