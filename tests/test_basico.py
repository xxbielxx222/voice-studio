"""Testes rápidos da lógica que não depende de GPU nem dos modelos.

    python -m pytest tests
"""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from voicestudio import dialogue, speak
from voicestudio.audio import PRESETS, load_audio, master, normalize, save_audio, to_srt
from voicestudio.text import split_text
from voicestudio.voicebank import VoiceBank


@pytest.fixture(autouse=True)
def dicionario_isolado(tmp_path, monkeypatch):
    """Cada teste usa um dicionário de pronúncia vazio, sem tocar no do usuário."""
    monkeypatch.setattr(speak, "_DICT_FILE", tmp_path / "pronuncia.json")
    monkeypatch.setattr(speak, "_dict", None)


def tom(seconds: float, sr: int = 24000) -> np.ndarray:
    return (0.3 * np.sin(2 * np.pi * 220 * np.arange(int(seconds * sr)) / sr)).astype(np.float32)


# ---------- divisão de texto ----------
def test_divide_por_frase_e_agrupa():
    texto = "Oi. Tudo bem? Sim!"
    assert split_text(texto, "sentence") == ["Oi.", "Tudo bem?", "Sim!"]
    assert split_text(texto, "auto") == ["Oi. Tudo bem? Sim!"]


def test_divide_por_linha_e_linha_em_branco():
    assert split_text("a\nb\n\nc", "newline") == ["a", "b", "c"]
    assert split_text("a\nb\n\nc", "blank") == ["a b", "c"]


def test_reconhece_srt():
    srt = "1\n00:00:00,000 --> 00:00:02,500\nOlá mundo\n\n2\n00:00:03,000 --> 00:00:04,000\nSegunda\nlinha"
    assert split_text(srt, "auto") == ["Olá mundo", "Segunda linha"]


# ---------- números por extenso e conferência ----------
def test_numeros_em_portugues():
    assert speak.prepare("Custa R$ 1.234,56.", "pt") == \
        "Custa mil duzentos e trinta e quatro reais e cinquenta e seis centavos."
    assert speak.prepare("Rende 12,5% em 2026.", "pt") == "Rende doze vírgula cinco por cento em dois mil e vinte e seis."
    assert speak.prepare("Na 001 e no G7", "pt") == "Na zero zero um e no G sete"


def test_tags_ficam_intactas():
    assert speak.prepare("[laughter] São 3.", "pt") == "[laughter] São três."


def test_sem_idioma_nao_mexe():
    assert speak.prepare("São 42.", None) == "São 42."


def test_dicionario_de_pronuncia():
    speak.save_pronunciations("pt", {"IA": "i á"})
    assert speak.prepare("A IA da FIAT.", "pt") == "A i á da FIAT."


def test_detecta_simbolos():
    achados = {token: sugestao for token, sugestao, _ in speak.detect_special(["R$190,00 às 14h30 com a IA."], "pt")}
    assert achados["R$190,00"] == "cento e noventa reais"
    assert achados["14h30"] == "catorze horas e trinta minutos"
    assert achados["IA"] == ""  # sigla: sem sugestão automática


def test_fidelidade():
    alvo = "O que parecia só uma fofoca virou caso de segurança nacional."
    assert speak.fidelity(alvo, "O que parecia só uma fofoca, virou caso de segurança nacional!", "pt") == 1.0
    assert speak.fidelity(alvo, "O que parecia só uma foca virou casa de segurança nacional", "pt") < 0.9
    assert speak.fidelity("Custa 25 reais.", "Custa vinte e cinco reais.", "pt") == 1.0
    assert speak.fidelity("vai pro ar, tá?", "Vai para o ar, está?", "pt") == 1.0


# ---------- diálogo ----------
def test_roteiro_de_dialogo():
    falas = dialogue.parse("# comentário\n<Ana> Oi\n<bruno>: Olá\ncontinua\n<ANA> Tchau")
    assert [(f.speaker, f.text) for f in falas] == [("Ana", "Oi"), ("bruno", "Olá"), ("bruno", "continua"), ("Ana", "Tchau")]
    assert dialogue.speakers(falas) == ["Ana", "bruno"]


def test_exemplo_de_dialogo_tem_tres_personagens():
    assert dialogue.speakers(dialogue.parse(dialogue.SAMPLE)) == ["Apresentador", "Ana", "Bruno"]


# ---------- áudio ----------
@pytest.mark.parametrize("ext", ["wav", "mp3", "flac"])
def test_salva_e_le(tmp_path, ext):
    save_audio(tmp_path / f"a.{ext}", tom(1.0), 24000)
    audio, sr = load_audio(tmp_path / f"a.{ext}", 16000)
    assert sr == 16000 and abs(len(audio) - 16000) < 2000


def test_masterizacao_nao_estoura():
    for _, preset, _ in PRESETS:
        out = master(tom(1.0), 24000, preset)
        assert len(out) == 24000 and float(np.abs(out).max()) <= 1.0
    assert abs(float(np.abs(normalize(tom(1.0))).max()) - 10 ** (-1 / 20)) < 1e-3


def test_legenda():
    assert to_srt([(0, 1.5, "a"), (3661.25, 3662, "b")]) == \
        "1\n00:00:00,000 --> 00:00:01,500\na\n\n2\n01:01:01,250 --> 01:01:02,000\nb\n"


# ---------- biblioteca de vozes ----------
def test_biblioteca_salva_corta_e_restaura(tmp_path):
    banco = VoiceBank(tmp_path / "voices")
    save_audio(tmp_path / "longo.wav", tom(30.0), 24000)
    _, cortado, segundos = banco.ref_clip(str(tmp_path / "longo.wav"))
    assert cortado and segundos <= 12.1

    voz = banco.add_clone("Teste", str(tmp_path / "longo.wav"), "x" * 5000)
    assert voz.ref_text == ""  # texto grande demais para o trecho é descartado
    banco.promote(banco.session_design("female"), "Pacote", note="Feminina", factory=True)
    assert [v.name for v in banco.list()] == ["Teste", "Pacote"]  # as do usuário primeiro

    banco.backup(banco.list(), tmp_path / "b.zip")
    outro = VoiceBank(tmp_path / "outro" / "voices")
    assert outro.restore(tmp_path / "b.zip") == 2
    restauradas = {v.name: v for v in outro.list()}
    assert restauradas["Pacote"].factory and restauradas["Pacote"].note == "Feminina"
    assert outro.ref_path(restauradas["Teste"]).exists()

    banco.delete(voz.id)
    assert [v.name for v in banco.list()] == ["Pacote"]
