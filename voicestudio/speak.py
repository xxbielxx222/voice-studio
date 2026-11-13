"""Preparo do texto para fala (números por extenso) e conferência do que foi falado."""
from __future__ import annotations

import json
import re
import unicodedata

from . import DATA_DIR

# idioma do app -> código do num2words
_N2W = {"pt": "pt_BR", "en": "en", "es": "es", "fr": "fr", "de": "de", "it": "it", "ja": "ja", "ko": "ko",
        "ru": "ru", "tr": "tr", "vi": "vi", "hi": "hi", "zh": "zh"}
# nome que o Whisper devolve -> idioma do app
WHISPER_LANG = {"portuguese": "pt", "english": "en", "spanish": "es", "french": "fr", "german": "de",
                "italian": "it", "japanese": "ja", "korean": "ko", "russian": "ru", "turkish": "tr",
                "vietnamese": "vi", "hindi": "hi", "chinese": "zh"}
_DECIMAL_COMMA = {"pt", "es", "fr", "de", "it", "ru", "tr", "vi"}
_PERCENT = {"pt": "por cento", "es": "por ciento", "en": "percent", "fr": "pour cent", "de": "Prozent", "it": "per cento"}
_PT_ABBR = {"sr.": "senhor", "sra.": "senhora", "dr.": "doutor", "dra.": "doutora", "prof.": "professor",
            "profa.": "professora", "nº": "número", "n°": "número", "etc.": "etcétera", "av.": "avenida"}
_PT_COLLOQUIAL = {"pro": "para o", "pra": "para a", "pros": "para os", "pras": "para as", "tá": "está",
                  "tô": "estou", "tava": "estava", "né": "não é", "cê": "você", "vc": "você", "num": "em um",
                  "numa": "em uma", "dum": "de um", "duma": "de uma", "ok": "okay"}
_TAG = re.compile(r"\[[^\[\]]*\]")
_NUMBER = re.compile(r"\d[\d.,]*\d|\d")


def _words(value, lang: str, **kw) -> str | None:
    try:
        from num2words import num2words

        return num2words(value, lang=_N2W[lang], **kw).replace(",", "") if lang in _N2W else None
    except Exception:  # idioma ou valor sem suporte: deixa como está
        return None


def _number(token: str, lang: str) -> str:
    """'1.234,56' / '1,234.56' / '001' / '42' -> por extenso, respeitando o separador do idioma."""
    dec, thou = (",", ".") if lang in _DECIMAL_COMMA else (".", ",")
    if token.isdigit() and len(token) > 1 and token.startswith("0"):  # códigos como 001: dígito a dígito
        parts = [_words(int(d), lang) for d in token]
        return " ".join(parts) if all(parts) else token
    plain = token.replace(thou, "") if re.fullmatch(rf"\d{{1,3}}(\{thou}\d{{3}})+(\{dec}\d+)?", token) else token
    if plain.count(dec) == 1 and plain.replace(dec, "").isdigit():
        whole, frac = plain.split(dec)
        a, b = _words(int(whole), lang), [_words(int(d), lang) for d in frac]
        sep = {"pt": "vírgula", "es": "coma", "en": "point", "fr": "virgule", "de": "Komma", "it": "virgola"}.get(lang)
        return f"{a} {sep} {' '.join(b)}" if a and all(b) and sep else token
    if plain.isdigit():
        return _words(int(plain), lang) or token
    return token


def _expand(text: str, lang: str) -> str:
    if lang == "pt":
        text = re.sub(r"R\$\s*(\d[\d.]*)(?:,(\d{2}))?", _reais, text)
        text = re.sub(r"(\d+)\s*[ºo°](?=\s|$|[.,;!?])", lambda m: _words(int(m.group(1)), "pt", to="ordinal") or m.group(), text)
        text = re.sub(r"(\d+)\s*ª", lambda m: (_ordinal_f(int(m.group(1))) or m.group()), text)
        text = re.sub(r"(\d{1,2})h(\d{2})\b", lambda m: f"{m.group(1)} horas e {m.group(2)} minutos", text)
        text = re.sub(r"\S+", lambda m: _PT_ABBR.get(m.group().lower(), m.group()), text)
    if lang in _PERCENT:
        text = re.sub(r"(\d)\s*%", rf"\1 {_PERCENT[lang]}", text)
    def spell(m: re.Match) -> str:
        out = _number(m.group(), lang)
        if out == m.group():
            return out
        before = m.start() > 0 and m.string[m.start() - 1].isalpha()  # "G7" -> "G sete", não "Gsete"
        after = m.end() < len(m.string) and m.string[m.end()].isalpha()
        return (" " if before else "") + out + (" " if after else "")

    return _NUMBER.sub(spell, text)


def _reais(m: re.Match) -> str:
    whole, cents = int(m.group(1).replace(".", "")), int(m.group(2) or 0)
    out = f"{_words(whole, 'pt')} {'real' if whole == 1 else 'reais'}"
    return out + (f" e {_words(cents, 'pt')} {'centavo' if cents == 1 else 'centavos'}" if cents else "")


def _ordinal_f(n: int) -> str | None:
    masc = _words(n, "pt", to="ordinal")
    return " ".join(w[:-1] + "a" if w.endswith("o") else w for w in masc.split()) if masc else None


_DICT_FILE = DATA_DIR / "pronuncia.json"
_dict: dict[str, dict[str, str]] | None = None


def pronunciations(lang: str | None) -> dict[str, str]:
    """Dicionário de pronúncia do idioma: {como está escrito: como deve ser falado}."""
    global _dict
    if _dict is None:
        try:
            _dict = json.loads(_DICT_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _dict = {}
    return _dict.setdefault(lang or "auto", {})


def save_pronunciations(lang: str | None, entries: dict[str, str]) -> None:
    pronunciations(lang)
    _dict[lang or "auto"] = entries
    _DICT_FILE.write_text(json.dumps(_dict, ensure_ascii=False, indent=2), encoding="utf-8")


def _spoken(segment: str, lang: str | None) -> str:
    entries = pronunciations(lang)
    for written in sorted(entries, key=len, reverse=True):
        segment = re.sub(rf"(?<!\w){re.escape(written)}(?!\w)", lambda _m, to=entries[written]: to, segment,
                         flags=re.IGNORECASE)
    return _expand(segment, lang) if lang in _N2W else segment


_SPECIAL = re.compile(
    r"R\$\s?\d[\d.,]*\d|R\$\s?\d"      # dinheiro
    r"|\d[\d.,]*\d\s?%|\d\s?%"            # porcentagem
    r"|\d+\s?[ºª°]|\d{1,2}h\d{2}"          # ordinais e horas
    r"|\d[\d.,]*\d"                         # números com separador
    r"|(?<!\w)\w*\d\w*(?!\w)"              # códigos com dígito (G7, 4K, 001)
    r"|(?<!\w)[A-ZÀ-Ý]{2,6}(?!\w)"          # siglas
)


def detect_special(texts: list[str], lang: str | None) -> list[tuple[str, str, int]]:
    """Símbolos, valores e siglas do roteiro ainda fora do dicionário: (original, sugestão, vezes)."""
    known = {k.casefold() for k in pronunciations(lang)}
    found: dict[str, int] = {}
    for text in texts:
        for m in _SPECIAL.finditer(_TAG.sub(" ", text)):
            token = m.group().strip()
            if token.casefold() not in known:
                found[token] = found.get(token, 0) + 1
    out = []
    for token, count in found.items():
        spoken = _expand(token, lang) if lang in _N2W else token
        out.append((token, spoken if spoken != token else "", count))
    return out


def prepare(text: str, lang: str | None) -> str:
    """Texto como deve ser falado: dicionário de pronúncia + números por extenso.

    Tags entre colchetes ([laughter], pronúncia fonética) ficam intactas.
    """
    out, last = [], 0
    for m in _TAG.finditer(text):
        out += [_spoken(text[last:m.start()], lang), m.group()]
        last = m.end()
    out.append(_spoken(text[last:], lang))
    return "".join(out)


def _tokens(text: str, lang: str | None) -> list[str]:
    text = _TAG.sub(" ", prepare(text, lang))
    text = unicodedata.normalize("NFKC", text).casefold()
    text = "".join(ch if unicodedata.category(ch)[0] in "LNM" else " " for ch in text)
    words = text.split()
    if lang == "pt":  # formas coloquiais contam como a forma por extenso (o Whisper costuma "corrigir")
        words = [w for word in words for w in _PT_COLLOQUIAL.get(word, word).split()]
    spaced = len(words) > 1 and sum(map(len, words)) / len(words) < 12
    return words if spaced else list("".join(words))  # idiomas sem espaço: compara por caractere


def _distance(a: list[str], b: list[str]) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def fidelity(target: str, heard: str, lang: str | None) -> float:
    """0..1: quanto do texto pedido aparece no que foi ouvido (1 − taxa de erro de palavras)."""
    ref, hyp = _tokens(target, lang), _tokens(heard, lang)
    if not ref:
        return 1.0
    return max(0.0, 1.0 - _distance(ref, hyp) / len(ref))
