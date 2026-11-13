"""Janela principal e abas."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QCompleter, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
    QGroupBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSpinBox, QStackedWidget, QTableWidget,
    QTableWidgetItem, QTabWidget, QToolButton, QVBoxLayout, QWidget,
)

from . import APP_NAME, DATA_DIR, OUTPUT_DIR, ROOT, VERSION, VOICES_DIR, dialogue
from .api import DEFAULT_PORT, ApiServer, new_key
from .audio import to_srt
from .engine import ASR_MODEL, TTS_MODEL, Engine, model_languages
from .script import ScriptPanel
from .speak import detect_special, pronunciations, save_pronunciations
from .text import SPLIT_MODES, split_text
from .voicebank import Voice, VoiceBank
from .widgets import STYLE, Collapsible, Worker, clock, hint, primary, tool

AUDIO_FILTER = "Áudio / vídeo (*.wav *.mp3 *.flac *.ogg *.m4a *.aac *.opus *.mp4 *.mkv *.webm);;Todos (*.*)"
TEXT_FILTER = "Texto (*.txt *.srt *.md);;Todos (*.*)"
LANGUAGES = [("Automático", None), ("Português", "pt"), ("Inglês", "en"), ("Espanhol", "es"), ("Francês", "fr"),
             ("Alemão", "de"), ("Italiano", "it"), ("Japonês", "ja"), ("Coreano", "ko"), ("Chinês", "zh"),
             ("Russo", "ru"), ("Hindi", "hi"), ("Turco", "tr"), ("Vietnamita", "vi")]
DESIGN = {
    "Gênero:": [("Masculino", "male"), ("Feminino", "female")],
    "Idade:": [("Criança", "child"), ("Adolescente", "teenager"), ("Jovem adulto", "young adult"),
               ("Meia-idade", "middle-aged"), ("Idoso", "elderly")],
    "Tom:": [("Muito grave", "very low pitch"), ("Grave", "low pitch"), ("Médio", "moderate pitch"),
             ("Agudo", "high pitch"), ("Muito agudo", "very high pitch")],
    "Estilo:": [("Sussurro", "whisper")],
    "Sotaque:": [("Americano", "american accent"), ("Britânico", "british accent"),
                          ("Australiano", "australian accent"), ("Canadense", "canadian accent"),
                          ("Indiano", "indian accent"), ("Português", "portuguese accent"),
                          ("Russo", "russian accent"), ("Japonês", "japanese accent"),
                          ("Coreano", "korean accent"), ("Chinês", "chinese accent")],
}
LEFT_WIDTH = 336  # medidas tiradas da tela de referência


_ALL_LANGUAGES: list | None = None


def language_combo() -> QComboBox:
    """Idiomas mais usados no topo e, abaixo, todos os que o modelo conhece. Dá para digitar e buscar."""
    global _ALL_LANGUAGES
    if _ALL_LANGUAGES is None:
        _ALL_LANGUAGES = model_languages()
    cb = QComboBox()
    for label, code in LANGUAGES:
        cb.addItem(label, code)
    if _ALL_LANGUAGES:
        cb.insertSeparator(cb.count())
        for label, code in _ALL_LANGUAGES:
            cb.addItem(label, code)
    cb.setEditable(True)
    cb.setInsertPolicy(QComboBox.NoInsert)
    cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)  # 646 idiomas não alargam a coluna
    cb.setMinimumContentsLength(8)
    cb.setMaxVisibleItems(14)
    cb.completer().setCompletionMode(QCompleter.PopupCompletion)
    cb.completer().setFilterMode(Qt.MatchContains)
    cb.completer().setCaseSensitivity(Qt.CaseInsensitive)
    cb.setCurrentIndex(1)  # Português; "Automático" deixa o modelo adivinhar e erra mais
    cb.setToolTip("Idioma do texto. Digite para buscar entre todos os idiomas do modelo.")
    return cb


def section_title(text: str = "") -> QLabel:
    lb = QLabel(text)
    lb.setObjectName("sectionTitle")
    return lb


def labeled(label: str, widget: QWidget) -> QHBoxLayout:
    row = QHBoxLayout()
    row.addWidget(QLabel(label))
    row.addWidget(widget, 1)
    return row


def left_column(items: list, controls: QWidget) -> QWidget:
    """Coluna esquerda: opções roláveis em cima, Iniciar/Parar fixos embaixo."""
    inner = QWidget()
    lay = QVBoxLayout(inner)
    lay.setContentsMargins(0, 0, 8, 0)
    lay.setSpacing(6)
    for item in items:
        lay.addLayout(item) if isinstance(item, (QHBoxLayout, QVBoxLayout, QFormLayout)) else lay.addWidget(item)
    lay.addStretch(1)
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    area.setWidget(inner)
    box = QWidget()
    box.setFixedWidth(LEFT_WIDTH)
    bl = QVBoxLayout(box)
    bl.setContentsMargins(0, 0, 0, 0)
    bl.addWidget(area, 1)
    bl.addWidget(controls)
    return box


def two_columns(parent: QWidget, left: QWidget, right) -> None:
    lay = QHBoxLayout(parent)
    lay.setContentsMargins(12, 2, 10, 2)
    lay.setSpacing(22)
    right.setSpacing(6)  # sem isto o layout filho herda os 22 px do pai
    lay.addWidget(left)
    lay.addLayout(right, 1)


class PronunciationDialog(QDialog):
    """Detecta símbolos, valores e siglas do roteiro e guarda como cada um deve ser falado (por idioma)."""

    def __init__(self, parent, lang: str | None, lang_label: str, texts: list[str]):
        super().__init__(parent)
        self.lang = lang
        self.setWindowTitle("Editar pronúncia de caracteres especiais")
        self.resize(780, 540)
        detected = detect_special(texts, lang)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Original", "Pronunciado como", "Aparece em"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(44)
        for written, spoken, count in detected:
            self._add(written, spoken, f"{count}× no roteiro")
        for written, spoken in pronunciations(lang).items():
            self._add(written, spoken, "salvo")
        title = section_title(f"Detectado(s) {len(detected)} símbolo(s) / palavra(s) sem pronúncia" if detected
                              else "Nenhum símbolo novo no roteiro")
        title.setStyleSheet("font-size:15px;")
        add = QPushButton("＋  Adicionar")
        remove = QPushButton("Remover linha")
        save = primary("✓  Aplicar e salvar")
        skip = QPushButton("Pular, manter como está")
        skip.setToolTip("Gera o áudio sem mexer no dicionário — números ainda são lidos por extenso automaticamente.")
        add.clicked.connect(self._new)
        remove.clicked.connect(lambda: self.table.removeRow(self.table.currentRow()))
        save.clicked.connect(self._save)
        skip.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch(1)
        row.addWidget(save)
        row.addWidget(skip)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(12)
        lay.addWidget(title)
        lay.addWidget(hint(f"Idioma de saída: {lang_label}. Digite cada pronúncia uma vez — na próxima vez, o app "
                           "aplica automaticamente. Deixe em branco o que não quiser alterar."))
        lay.addWidget(self.table, 1)
        lay.addLayout(row)

    def _add(self, written: str, spoken: str, where: str = ""):
        r = self.table.rowCount()
        self.table.insertRow(r)
        self.table.setItem(r, 0, QTableWidgetItem(written))
        self.table.setItem(r, 1, QTableWidgetItem(spoken))
        info = QTableWidgetItem(where)
        info.setFlags(Qt.ItemIsEnabled)
        self.table.setItem(r, 2, info)

    def _new(self):
        self._add("", "")
        self.table.scrollToBottom()
        self.table.editItem(self.table.item(self.table.rowCount() - 1, 0))

    def _save(self):
        entries = {}
        for r in range(self.table.rowCount()):
            written, spoken = (self.table.item(r, c).text().strip() if self.table.item(r, c) else "" for c in (0, 1))
            if written and spoken:
                entries[written] = spoken
        save_pronunciations(self.lang, entries)
        self.accept()


class ExpandDialog(QDialog):
    """Editor grande para o texto ou roteiro."""

    def __init__(self, parent, text: str):
        super().__init__(parent)
        self.setWindowTitle("Edição detalhada do texto")
        self.resize(1000, 760)
        self.editor = QPlainTextEdit(text)
        save = QPushButton("Salvar && Fechar")
        save.setObjectName("solid")
        save.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(save)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 12)
        lay.addWidget(self.editor, 1)
        lay.addLayout(row)


def expand_editor(parent: QWidget, edit: QPlainTextEdit) -> None:
    dlg = ExpandDialog(parent, edit.toPlainText())
    if dlg.exec():
        edit.setPlainText(dlg.editor.toPlainText())


class VoiceTab(QWidget):
    """Clone de Voz (mode='clone') e Texto para Voz por descrição (mode='design')."""

    def __init__(self, main: "MainWindow", mode: str):
        super().__init__()
        self.main, self.mode, self.salt = main, mode, 0
        self.lang = language_combo()
        self.panel = ScriptPanel(main, lambda row: (self.current_voice(), 1.0), lambda: self.lang.currentData())

        # biblioteca
        self.lib = QComboBox()
        self.lib.setObjectName("accent")
        self.lib.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.lib.setMinimumContentsLength(8)
        self.lib.currentIndexChanged.connect(self._lib_changed)
        del_btn = tool("🗑", "Excluir a voz selecionada da sua biblioteca.")
        more = tool("⋯", "Backup / restauração de vozes")
        for b in (del_btn, more):
            b.setObjectName("icon")
        menu = QMenu(more)
        menu.addAction("💾  Fazer backup da voz selecionada…", lambda: self._backup(False))
        menu.addAction("📦  Fazer backup de toda a biblioteca…", lambda: self._backup(True))
        menu.addAction("📥  Restaurar backup (.zip)…", self._restore)
        menu.addSeparator()
        menu.addAction("✨  Criar vozes de exemplo…", main.create_voice_pack)
        menu.addAction("📁  Abrir pasta de vozes", lambda: os.startfile(VOICES_DIR))
        more.setMenu(menu)
        more.setPopupMode(QToolButton.InstantPopup)
        del_btn.clicked.connect(self._delete_voice)
        self.lib_title = section_title()
        self.lib_hint = hint("")
        self.save_hint = hint("Guarda a voz em uso para reutilizar em qualquer aba.")
        save_btn = QPushButton("💾  Salvar")
        save_btn.clicked.connect(self._save_voice)
        line = QFrame()
        line.setObjectName("line")
        line.setFixedHeight(1)
        lib = QWidget()
        lib.setObjectName("plain")
        ll = QVBoxLayout(lib)
        ll.setContentsMargins(2, 0, 2, 0)
        ll.setSpacing(6)
        ll.addWidget(self.lib_title)
        row = QHBoxLayout()
        row.addWidget(self.lib, 1)
        row.addWidget(del_btn)
        row.addWidget(more)
        ll.addLayout(row)
        ll.addWidget(self.lib_hint)
        ll.addWidget(line)
        ll.addWidget(section_title("Salvar voz atual na biblioteca"))
        ll.addWidget(self.save_hint)
        ll.addWidget(save_btn)
        self.lib_section = Collapsible("Biblioteca de Vozes", lib)

        self.source = self._clone_source() if mode == "clone" else self._design_source()
        sec = self.panel.sections()
        top = [self.source, labeled("Idioma:", self.lang)]
        if mode == "design":
            top.reverse()
            self.panel.steps.default = 24
            self.panel.steps.setValue(24)
        left = left_column(top + [sec["advanced"], sec["mastering"], sec["batch"], self.lib_section, sec["exporting"]],
                           self.panel.controls())

        # direita: texto -> tabela -> player
        self.text = QPlainTextEdit()
        self.text.setFixedHeight(78)
        self.text.setPlaceholderText(
            "Digite o texto a sintetizar.\nEscolha um modo de divisão adequado — frases muito longas podem soar sem fôlego.")
        expand = tool("⛶", "Edição detalhada do texto")
        expand.setObjectName("reset")
        expand.clicked.connect(lambda: expand_editor(self, self.text))
        head = QHBoxLayout()
        head.addWidget(QLabel("Conteúdo do texto:"))
        head.addWidget(expand)
        head.addStretch(1)
        self.split = QComboBox()
        self.split.setObjectName("accent")
        for label, key in SPLIT_MODES:
            self.split.addItem(label, key)
        pron = QPushButton("🔤  Pronúncia")
        pron.setToolTip("Ver e editar o dicionário de pronúncia para o idioma de saída atual.")
        add = QPushButton("📋  Adicionar à tabela")
        imp = QPushButton("📂  Importar (.txt, .srt)")
        pron.clicked.connect(lambda: main.edit_pronunciation(
            self.lang, [self.text.toPlainText()] + [r.text for r in self.panel.rows]))
        add.clicked.connect(self._add)
        imp.clicked.connect(self._import)
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Modo de divisão:"))
        bar.addWidget(self.split)
        bar.addStretch(1)
        for b in (pron, add, imp):
            bar.addWidget(b)
        right = QVBoxLayout()
        right.addLayout(head)
        right.addWidget(self.text)
        right.addLayout(bar)
        right.addWidget(self.panel, 1)
        two_columns(self, left, right)
        main.voices_changed.connect(self.refresh_library)
        self.refresh_library()

    # ---------- origem da voz ----------
    def _clone_source(self) -> QWidget:
        w = QWidget()
        self.ref_path = QLineEdit()
        self.ref_path.setPlaceholderText("Nenhum arquivo selecionado…")
        browse = QPushButton("Selecionar…")
        browse.clicked.connect(self._browse_ref)
        self.ref_text = QPlainTextEdit()
        self.ref_text.setFixedHeight(74)
        self.ref_text.setPlaceholderText(
            "Digite a transcrição exata do áudio de amostra (com pontuação). Uma transcrição correta é o que "
            "permite clonar a voz com qualidade. Em branco, é transcrita automaticamente. "
            "Arquivos longos: só os primeiros ~12 s são usados.")
        suggest = QPushButton("✨  Sugerir com IA")
        suggest.setToolTip("Usa o Whisper para transcrever o áudio de amostra. Revise antes de gerar.")
        suggest.clicked.connect(self._suggest)
        self.consent = QCheckBox("Tenho autorização para usar esta voz")
        self.consent.setToolTip("Marque se a voz é sua ou se quem fala autorizou o uso.")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(5)
        lay.addWidget(QLabel("Áudio de amostra (5–10 segundos):"))
        row = QHBoxLayout()
        row.addWidget(self.ref_path, 1)
        row.addWidget(browse)
        lay.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("Texto da amostra:"), 1)
        row.addWidget(suggest)
        lay.addLayout(row)
        lay.addWidget(self.ref_text)
        lay.addWidget(self.consent)
        return w

    def _design_source(self) -> QWidget:
        w = QWidget()
        w.setObjectName("plain")
        form = QFormLayout(w)
        form.setContentsMargins(2, 0, 2, 0)
        form.setVerticalSpacing(6)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.fields: list[QComboBox] = []
        for label, choices in DESIGN.items():
            cb = QComboBox()
            cb.addItem("Automático", "")
            for name, value in choices:
                cb.addItem(name, value)
            self.fields.append(cb)
            form.addRow(label, cb)
        reroll = QPushButton("🎲  Sortear outra voz")
        reroll.setToolTip("Mantém a descrição e sorteia um novo timbre na próxima geração.")
        reroll.clicked.connect(self._reroll)
        form.addRow(reroll)
        w.setToolTip("O timbre é criado uma vez e mantido em todas as linhas do roteiro.\n"
                     "A descrição foi treinada em inglês e chinês; em português o efeito pode ser parcial.")
        return Collapsible("Design de Voz", w, opened=True)

    def _reroll(self):
        self.salt += 1
        self.main.say("Novo timbre será sorteado na próxima geração (use ↻ nas linhas já geradas).")

    def _browse_ref(self):
        path, _ = QFileDialog.getOpenFileName(self, "Selecionar arquivo de áudio de amostra", "", AUDIO_FILTER)
        if path:
            self.ref_path.setText(path)

    def _suggest(self):
        path = self.ref_path.text().strip()
        if not Path(path).is_file():
            return QMessageBox.information(self, APP_NAME, "Nenhum arquivo de áudio de referência selecionado.")
        try:
            clip, trimmed, seconds = self.main.bank.ref_clip(path)
        except Exception as exc:
            return QMessageBox.warning(self, APP_NAME, str(exc))
        if trimmed:
            self.main.say(f"O arquivo é longo: só os primeiros {seconds:.0f} s são usados como amostra.")

        def done(res):
            if res[0]:
                self.ref_text.setPlainText(res[0])
                self.main.say("A IA gerou a transcrição. Revise antes de gerar.")
            else:
                QMessageBox.warning(self, APP_NAME, "A IA não conseguiu reconhecer fala no áudio de amostra.")

        self.main.run(lambda w: self.main.engine.transcribe(str(clip), None, log=w.log.emit), done, "Reconhecendo…")

    def instruct(self) -> str:
        return ", ".join(cb.currentData() for cb in self.fields if cb.currentData())

    def current_voice(self) -> Voice:
        chosen = self.lib.currentData()
        if isinstance(chosen, Voice):
            return chosen
        if self.mode == "design":
            return self.main.bank.session_design(self.instruct(), key=str(self.salt))
        path = self.ref_path.text().strip()
        if not Path(path).is_file():
            raise ValueError("Nenhum arquivo de áudio de referência selecionado.")
        if not self.consent.isChecked():
            raise ValueError("Confirme que a voz é sua ou que você tem autorização de quem fala.")
        voice = self.main.bank.session_clone(path, self.ref_text.toPlainText())
        if self.ref_text.toPlainText().strip() and not voice.ref_text and getattr(self, "_warned", None) != voice.id:
            self._warned = voice.id
            self.main.say("O texto da amostra é longo demais para o trecho usado e foi ignorado; "
                          "a amostra será transcrita automaticamente. Use “Sugerir com IA” para ver o texto certo.")
        return voice

    # ---------- biblioteca ----------
    def refresh_library(self):
        current = self.lib.currentData().id if isinstance(self.lib.currentData(), Voice) else None
        self.lib.blockSignals(True)
        self.lib.clear()
        self.lib.addItem("— Padrão —", None)
        self.lib.setItemData(0, "Usa a amostra de áudio acima." if self.mode == "clone" else "Usa o design de voz acima.",
                             Qt.ToolTipRole)
        for v in self.main.bank.list():
            self.lib.addItem(v.label, v)
            if v.id == current:
                self.lib.setCurrentIndex(self.lib.count() - 1)
        self.lib.blockSignals(False)
        self._lib_changed()

    def _lib_changed(self):
        chosen = self.lib.currentData()
        self.source.setEnabled(not isinstance(chosen, Voice))
        self.lib_title.setText(f"Carregar voz da biblioteca ({self.lib.count() - 1} salvas)")
        self.lib_hint.setText(f"Usando a voz: {chosen.name}" if isinstance(chosen, Voice)
                              else "Escolha uma voz salva para pular a etapa de preparo do áudio.")

    def _backup(self, everything: bool):
        chosen = self.lib.currentData()
        voices = self.main.bank.list() if everything else ([chosen] if isinstance(chosen, Voice) else [])
        if not voices:
            return QMessageBox.information(self, APP_NAME, "Escolha uma voz salva para fazer backup.")
        default = OUTPUT_DIR / ("vozes_backup.zip" if everything else f"voz_{voices[0].name}.zip")
        path, _ = QFileDialog.getSaveFileName(self, "Backup de voz", str(default), "Backup (*.zip)")
        if path:
            try:
                self.main.say(f"Backup de {self.main.bank.backup(voices, path)} voz(es) em: {path}")
            except Exception as exc:
                QMessageBox.critical(self, APP_NAME, f"Falha no backup: {exc}")

    def _restore(self):
        path, _ = QFileDialog.getOpenFileName(self, "Restaurar vozes", str(OUTPUT_DIR), "Backup (*.zip)")
        if path:
            try:
                self.main.say(f"Importadas {self.main.bank.restore(path)} voz(es) para sua biblioteca.")
                self.main.voices_changed.emit()
            except Exception as exc:
                QMessageBox.critical(self, APP_NAME, f"Falha ao restaurar: {exc}")

    def _save_voice(self):
        if isinstance(self.lib.currentData(), Voice):
            return QMessageBox.information(self, APP_NAME, "Esta voz já está na biblioteca.")
        try:
            voice = self.current_voice()
        except ValueError as exc:
            return QMessageBox.warning(self, APP_NAME, str(exc))
        if voice.kind == "design" and not self.main.bank.ref_path(voice).exists():
            return QMessageBox.information(
                self, APP_NAME, "Gere ao menos uma linha primeiro: o timbre só é criado na primeira geração.")
        name, ok = QInputDialog.getText(self, "Salvar voz na biblioteca", "Nome da voz:")
        if ok and name.strip():
            saved = self.main.bank.promote(voice, name)
            self.main.say(f"Voz salva: {saved.name}")
            self.main.voices_changed.emit()
            self.lib.setCurrentIndex(max(0, self.lib.findText(saved.label)))

    def _delete_voice(self):
        voice = self.lib.currentData()
        if not isinstance(voice, Voice):
            return QMessageBox.information(self, APP_NAME, "Escolha uma voz salva para excluir.")
        if QMessageBox.question(
                self, "Excluir voz da biblioteca",
                f"Remover permanentemente a voz “{voice.name}”?\nEsta ação não pode ser desfeita.") == QMessageBox.Yes:
            self.main.bank.delete(voice.id)
            self.main.say(f"Voz excluída: {voice.name}")
            self.main.voices_changed.emit()

    # ---------- texto ----------
    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Importar arquivo de texto", "", TEXT_FILTER)
        if path:
            self.text.setPlainText(Path(path).read_text(encoding="utf-8", errors="replace"))

    def _add(self):
        lines = split_text(self.text.toPlainText(), self.split.currentData())
        if not lines:
            return QMessageBox.information(self, APP_NAME, "Nenhum conteúdo encontrado.")
        self.panel.add_rows([("", ln) for ln in lines])
        self.main.say(f"Importadas {len(lines)} frases para a tabela.")


class DialogueTab(QWidget):
    def __init__(self, main: "MainWindow"):
        super().__init__()
        self.main = main
        self.cast: dict[str, tuple[QComboBox, QDoubleSpinBox]] = {}
        self.lang = language_combo()
        self.panel = ScriptPanel(main, self._resolve, lambda: self.lang.currentData(), with_speaker=True)

        self.assign_title = section_title()
        self.assign_title.setWordWrap(True)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Personagem", "Voz", "Velocidade"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.assign_hint = hint("")
        assign = QWidget()
        assign.setObjectName("plain")
        al = QVBoxLayout(assign)
        al.setContentsMargins(2, 0, 2, 0)
        al.setSpacing(6)
        al.addWidget(self.assign_title)
        al.addWidget(self.table)
        al.addWidget(self.assign_hint)
        self.assign_section = Collapsible("Atribuição de vozes", assign)
        sec = self.panel.sections()
        left = left_column([labeled("Idioma:", self.lang), sec["advanced"], sec["mastering"], sec["batch"],
                            self.assign_section, sec["exporting"]], self.panel.controls())

        self.text = QPlainTextEdit()
        self.text.setFixedHeight(78)
        self.text.setPlaceholderText(
            "Digite o roteiro: uma fala por linha, começando com <Nome>.\n<Ana> Oi, tudo bem?\n<Bruno> Tudo ótimo, e você?")
        expand = tool("⛶", "Edição detalhada do texto")
        expand.setObjectName("reset")
        expand.clicked.connect(lambda: expand_editor(self, self.text))
        sample = QPushButton("📋  Diálogo de exemplo")
        sample.setObjectName("small")
        sample.setToolTip("Cola um diálogo de exemplo (com notas de sintaxe) no campo de roteiro.")
        sample.clicked.connect(self._sample)
        head = QHBoxLayout()
        head.addWidget(QLabel("Conteúdo do texto:"))
        head.addWidget(expand)
        head.addStretch(1)
        head.addWidget(sample)
        self.split = QComboBox()
        self.split.setObjectName("accent")
        for label, key in SPLIT_MODES:
            self.split.addItem(label, key)
        pron = QPushButton("🔤  Pronúncia")
        parse = QPushButton("🎭  Analisar diálogo")
        imp = QPushButton("📂  Importar (.txt, .srt)")
        pron.clicked.connect(lambda: main.edit_pronunciation(
            self.lang, [self.text.toPlainText()] + [r.text for r in self.panel.rows]))
        parse.clicked.connect(self.analyze)
        imp.clicked.connect(self._import)
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Modo de divisão:"))
        bar.addWidget(self.split)
        bar.addStretch(1)
        for b in (pron, parse, imp):
            bar.addWidget(b)
        right = QVBoxLayout()
        right.addLayout(head)
        right.addWidget(self.text)
        right.addLayout(bar)
        right.addWidget(self.panel, 1)
        two_columns(self, left, right)
        main.voices_changed.connect(self._fill_cast)
        self._fill_cast()

    def _sample(self):
        if self.text.toPlainText().strip() and QMessageBox.question(
                self, APP_NAME, "O campo de roteiro não está vazio. Substituir pelo exemplo?") != QMessageBox.Yes:
            return
        self.text.setPlainText(dialogue.SAMPLE)
        self.main.say("Exemplo carregado. Pressione “Analisar diálogo” para preencher a tabela.")

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Importar roteiro", "", TEXT_FILTER)
        if path:
            self.text.setPlainText(Path(path).read_text(encoding="utf-8", errors="replace"))

    def analyze(self):
        lines = dialogue.parse(self.text.toPlainText())
        if not lines:
            return QMessageBox.information(self, APP_NAME, "Nenhum conteúdo encontrado.")
        mode = self.split.currentData()
        self.panel.set_rows([(ln.speaker, part) for ln in lines for part in (split_text(ln.text, mode) or [ln.text])])
        self._fill_cast()
        self.assign_section.set_open(True)
        self.main.say(f"Analisadas {len(self.panel.rows)} linhas, {self.table.rowCount()} personagens.")

    def _fill_cast(self):
        names = []
        for row in self.panel.rows:
            if row.speaker not in names:
                names.append(row.speaker)
        previous = {n: (cb.currentData().id if isinstance(cb.currentData(), Voice) else None, sp.value())
                    for n, (cb, sp) in self.cast.items()}
        voices = self.main.bank.list()
        self.cast = {}
        self.table.setRowCount(len(names))
        for r, name in enumerate(names):
            item = QTableWidgetItem(name)
            item.setFlags(Qt.ItemIsEnabled)
            self.table.setItem(r, 0, item)
            cb = QComboBox()
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(6)
            cb.addItem("Automática (fixa)", None)
            cb.setToolTip("“Automática” sorteia um timbre e o mantém em todas as falas do personagem.")
            wanted, speed = previous.get(name, (next((v.id for v in voices if v.name.lower() == name.lower()), None), 1.0))
            for v in voices:
                cb.addItem(v.label, v)
                if v.id == wanted:
                    cb.setCurrentIndex(cb.count() - 1)
            sp = QDoubleSpinBox()
            sp.setRange(0.5, 2.0)
            sp.setSingleStep(0.05)
            sp.setValue(speed)
            sp.setSuffix("×")
            self.table.setCellWidget(r, 1, cb)
            self.table.setCellWidget(r, 2, sp)
            self.cast[name] = (cb, sp)
        self.table.setVisible(bool(names))
        self.table.setFixedHeight(40 + 35 * len(names))
        self.assign_title.setText(f"{len(names)} personagem(ns) detectado(s)" if names
                                  else "Nenhum personagem ainda — pressione “Analisar diálogo” primeiro.")
        self.assign_hint.setText(
            "Escolha uma voz da sua biblioteca e a velocidade para cada um. Crie vozes nas abas Clone de Voz e "
            "Texto para Voz." if names else
            "Os personagens detectados aparecerão aqui após a análise — escolha uma voz da sua biblioteca para cada um.")

    def _resolve(self, row):
        if row.speaker not in self.cast:
            raise ValueError("Pressione “Analisar diálogo” antes de gerar.")
        cb, sp = self.cast[row.speaker]
        voice = cb.currentData()
        if not isinstance(voice, Voice):
            voice = self.main.bank.session_design("", key=f"auto|{row.speaker}")
            voice.name = row.speaker
        return voice, sp.value()


class TranscribeTab(QWidget):
    def __init__(self, main: "MainWindow"):
        super().__init__()
        self.main = main
        self.segments: list = []
        self.path = QLineEdit()
        self.path.setPlaceholderText("Selecione um arquivo de áudio ou vídeo…")
        browse = QPushButton("Selecionar…")
        browse.clicked.connect(self._browse)
        self.lang = language_combo()
        self.lang.setCurrentIndex(0)  # Automático: o Whisper detecta o idioma falado
        go = QPushButton("▶  Iniciar processamento")
        go.setObjectName("start")
        stop = QPushButton("⏹  Parar")
        stop.setObjectName("stop")
        stop.setEnabled(False)
        stop.setToolTip("A transcrição não pode ser interrompida no meio; o botão vale para as abas de geração.")
        go.clicked.connect(self._start)
        main.busy_changed.connect(lambda busy: go.setEnabled(not busy))
        self.info = QLabel("Pronto!")
        self.info.setAlignment(Qt.AlignCenter)
        self.info.setStyleSheet("font-weight:700;")
        self.bar = QProgressBar()
        self.bar.setRange(0, 1)
        self.bar.setValue(0)
        self.fmt = QComboBox()
        self.fmt.setObjectName("accent")
        self.fmt.addItems(["TXT", "SRT"])
        export = QPushButton("💾  Exportar resultado")
        export.clicked.connect(self._export)

        left = QWidget()
        left.setFixedWidth(LEFT_WIDTH + 96)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(7)
        ll.addWidget(QLabel("Arquivo de mídia / áudio:"))
        row = QHBoxLayout()
        row.addWidget(self.path, 1)
        row.addWidget(browse)
        ll.addLayout(row)
        ll.addLayout(labeled("Idioma falado:", self.lang))
        ll.addSpacing(8)
        row = QHBoxLayout()
        row.addWidget(go, 1)
        row.addWidget(stop, 1)
        ll.addLayout(row)
        ll.addSpacing(14)
        ll.addWidget(self.info)
        ll.addWidget(self.bar)
        ll.addStretch(1)
        row = QHBoxLayout()
        row.addWidget(self.fmt)
        row.addWidget(export, 1)
        ll.addLayout(row)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["#", "Linha do tempo", "Conteúdo"])
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(True)
        for c, mode in enumerate((QHeaderView.ResizeToContents, QHeaderView.ResizeToContents, QHeaderView.Stretch)):
            self.table.horizontalHeader().setSectionResizeMode(c, mode)
        copy = QPushButton("📋  Copiar texto")
        to_tts = QPushButton("Enviar para Texto para Voz")
        for b in (copy, to_tts):
            b.setObjectName("small")
        copy.clicked.connect(lambda: (QApplication.clipboard().setText(self.text()), main.say("Texto copiado.")))
        to_tts.clicked.connect(self._to_tts)
        head = QHBoxLayout()
        head.addWidget(section_title("Resultado em texto"))
        head.addStretch(1)
        head.addWidget(copy)
        head.addWidget(to_tts)
        right = QVBoxLayout()
        right.addLayout(head)
        right.addWidget(self.table, 1)
        two_columns(self, left, right)

    def text(self) -> str:
        return "\n".join(seg[2] for seg in self.segments)

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Selecionar arquivo de mídia", "", AUDIO_FILTER)
        if path:
            self.path.setText(path)

    def _start(self):
        path = self.path.text().strip()
        if not Path(path).is_file():
            return QMessageBox.information(self, APP_NAME, "Selecione um arquivo de mídia válido.")
        lang = self.lang.currentData()
        self.info.setText("Transcrevendo áudio…")
        self.bar.setRange(0, 0)

        def done(res):
            text, self.segments = res
            if not self.segments and text:
                self.segments = [(0.0, 0.0, text)]
            self.table.setRowCount(len(self.segments))
            for i, (start, end, content) in enumerate(self.segments):
                for c, value in enumerate((str(i + 1), f"{clock(start)} → {clock(end)}", content)):
                    item = QTableWidgetItem(value)
                    if c < 2:
                        item.setTextAlignment(Qt.AlignCenter)
                    self.table.setItem(i, c, item)
            self.table.resizeRowsToContents()
            self.info.setText(f"Transcrição concluída! {len(self.segments)} trechos.")

        self.main.run(lambda w: self.main.engine.transcribe(path, lang, log=w.log.emit), done, "Transcrevendo áudio…")
        self.main.busy_changed.connect(self._idle_bar)

    def _idle_bar(self, busy: bool):
        if not busy:
            self.bar.setRange(0, 1)
            self.bar.setValue(1 if self.segments else 0)
            if self.info.text().startswith("Transcrevendo"):
                self.info.setText("Pronto!")
            self.main.busy_changed.disconnect(self._idle_bar)

    def _to_tts(self):
        if self.segments:
            self.main.tts.text.setPlainText(self.text())
            self.main.tabs.setCurrentWidget(self.main.tts)

    def _export(self):
        if not self.segments:
            return QMessageBox.information(self, APP_NAME, "Nada para exportar ainda.")
        ext = self.fmt.currentText().lower()
        folder = Path(self.main.config.get("out_dir", str(OUTPUT_DIR)))
        default = folder / f"transcricao_{time.strftime('%Y%m%d_%H%M%S')}.{ext}"
        path, _ = QFileDialog.getSaveFileName(self, "Exportar resultado", str(default), f"*.{ext}")
        if path:
            Path(path).write_text(to_srt(self.segments) if ext == "srt" else self.text(), encoding="utf-8")
            self.main.say(f"Arquivo salvo: {path}")


def titled_box(title: str) -> tuple[QWidget, QVBoxLayout]:
    """Caixa com o título numa aba colada em cima, como na tela de configuração."""
    label = QLabel(title)
    label.setObjectName("boxTitle")
    head = QHBoxLayout()
    head.setContentsMargins(22, 0, 0, 0)
    head.addWidget(label)
    head.addStretch(1)
    box = QFrame()
    box.setObjectName("box")
    inner = QVBoxLayout(box)
    inner.setContentsMargins(16, 11, 16, 13)
    inner.setSpacing(8)
    wrap = QWidget()
    lay = QVBoxLayout(wrap)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    lay.addLayout(head)
    lay.addWidget(box)
    return wrap, inner


class SettingsTab(QWidget):
    ACCEL = (("Automático", "auto"), ("GPU (Forçar CUDA)", "cuda"), ("Apenas CPU", "cpu"))

    def __init__(self, main: "MainWindow"):
        super().__init__()
        self.main = main
        # modelo
        model, ml = titled_box("Gerenciamento do modelo de IA")
        self.model_status = QLabel("Status: verificando…")
        self.model_path = QLabel("")
        self.model_path.setObjectName("tiny")
        self.loaded = QLabel("")
        self.autoload = QCheckBox("Carregar os modelos ao abrir o app")
        self.autoload.setChecked(bool(main.config.get("autoload", True)))
        self.autoload.toggled.connect(lambda on: main.set_config("autoload", on))
        self.download_btn = QPushButton("⬇  Baixar modelos")
        self.download_btn.setObjectName("primary")
        self.download_btn.setVisible(False)
        self.download_btn.clicked.connect(main.download_models)
        load = QPushButton("Carregar agora")
        unload = QPushButton("Liberar memória")
        load.clicked.connect(main.warm_up)
        unload.clicked.connect(main.unload)
        row = QHBoxLayout()
        row.addWidget(self.loaded)
        row.addSpacing(16)
        row.addWidget(self.autoload)
        row.addStretch(1)
        row.addWidget(self.download_btn)
        row.addWidget(load)
        row.addWidget(unload)
        ml.addWidget(self.model_status)
        ml.addWidget(self.model_path)
        ml.addLayout(row)

        # hardware
        hw, hl = titled_box("Informações de hardware")
        good = QFrame()
        good.setObjectName("good")
        gl = QVBoxLayout(good)
        gl.setContentsMargins(14, 8, 14, 8)
        self.gpu = QLabel("GPU: detectando…")
        self.support = QLabel("")
        self.support.setObjectName("ok")
        gl.addWidget(self.gpu)
        gl.addWidget(self.support)
        self.accel = QComboBox()
        for label, key in self.ACCEL:
            self.accel.addItem(label, key)
        self.accel.setCurrentIndex(max(0, self.accel.findData(main.config.get("accel", "auto"))))
        self.accel.setFixedWidth(270)
        self.accel.currentIndexChanged.connect(self._accel_changed)
        main.engine.device_pref = self.accel.currentData()
        row = QHBoxLayout()
        row.addWidget(QLabel("Aceleração de hardware:"))
        row.addWidget(self.accel)
        row.addStretch(1)
        warn = QFrame()
        warn.setObjectName("warn")
        wl = QVBoxLayout(warn)
        wl.setContentsMargins(12, 7, 12, 7)
        note = QLabel("⚠  Aviso de hardware: o Voice Studio executa o modelo de voz por IA diretamente na sua máquina. "
                      "Para a melhor experiência, use um PC com GPU NVIDIA. Máquinas sem GPU, ou com GPU não-NVIDIA, "
                      "funcionam mas serão bem mais lentas.")
        note.setWordWrap(True)
        wl.addWidget(note)
        hl.addWidget(good)
        hl.addLayout(row)
        hl.addWidget(warn)

        # VRAM
        vram, vl = titled_box("Liberar VRAM automaticamente")
        self.idle = QSpinBox()
        self.idle.setRange(0, 120)
        self.idle.setSuffix(" min")
        self.idle.setSpecialValueText("Desligado")
        self.idle.setValue(int(main.config.get("idle_minutes", 5)))
        self.idle.setFixedWidth(130)
        self.idle.valueChanged.connect(lambda v: main.set_config("idle_minutes", v))
        row = QHBoxLayout()
        row.addWidget(QLabel("Quando ocioso:"))
        row.addWidget(self.idle)
        row.addStretch(1)
        vl.addLayout(row)

        lay = QVBoxLayout(self)
        logs, gl2 = titled_box("Registro de atividades")
        gl2.addWidget(main.log)
        lay.setContentsMargins(24, 12, 24, 6)
        lay.setSpacing(14)
        for box in (model, hw, vram):
            lay.addWidget(box)
        lay.addWidget(logs, 1)
        self._probe = Worker(self._detect, self)
        self._probe.done.connect(self._detected)
        self._probe.failed.connect(lambda e: self.gpu.setText(f"GPU: não foi possível detectar ({e})"))
        QTimer.singleShot(300, self._probe.start)

    def set_loaded(self, state: str):
        self.loaded.setText(f"Memória: <b>{state}</b>")

    def refresh_models(self) -> bool:
        """Atualiza a linha de status com o que já está baixado. Devolve True se está tudo pronto."""
        from .models import MODELS, cache_dir, status

        state = status()
        self.model_status.setText("Status:   " + "     ".join(
            f"{'✅' if ok else '⬇️'} {label}: {'baixado' if ok else 'não baixado'}" for label, ok in state.items()))
        self.model_path.setText("Caminho: " + str(cache_dir(next(iter(MODELS.values()))[0]).parent))
        self.download_btn.setVisible(not all(state.values()))
        return all(state.values())

    def _accel_changed(self):
        self.main.set_config("accel", self.accel.currentData())
        self.main.engine.device_pref = self.accel.currentData()
        if self.main.engine.loaded or self.main.engine.asr is not None:
            self.main.unload()
            self.main.say("Aceleração alterada: o modelo será recarregado na próxima geração.")

    @staticmethod
    def _detect(_w) -> dict:
        import torch

        info = {"cuda": False, "gpu": "nenhuma GPU NVIDIA detectada"}
        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            info.update(cuda=True, gpu=f"{props.name}  ·  {props.total_memory / 1024 ** 3:.0f} GB de VRAM  ·  CUDA {torch.version.cuda}")
        return info

    def _detected(self, info: dict):
        self.gpu.setText(f"GPU: <b>{info['gpu']}</b>")
        self.refresh_models()
        self.support.setText("✨ Suportado" if info["cuda"] else "⚠️ Limitado (vai usar a CPU, bem mais lento)")
        if not info["cuda"]:
            self.support.setStyleSheet("color:#ff9d4d;")


class WebhookPage(QWidget):
    """Liga/desliga a API local e mostra como chamá-la."""

    def __init__(self, main: "MainWindow"):
        super().__init__()
        self.main, self.api = main, main.api
        if not main.config.get("api_key"):
            main.set_config("api_key", new_key())

        server, sl = titled_box("Servidor da API")
        self.state = QLabel()
        self.state.setStyleSheet("font-size:14px; font-weight:700;")
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(int(main.config.get("api_port", DEFAULT_PORT)))
        self.port.setFixedWidth(120)
        self.lan = QCheckBox("Permitir acesso de outros computadores da rede")
        self.lan.setChecked(bool(main.config.get("api_lan", False)))
        self.lan.setToolTip("Desligado: só programas neste computador conseguem chamar a API.\n"
                            "Ligado: qualquer aparelho da sua rede que tenha a chave consegue.")
        self.auto = QCheckBox("Iniciar o servidor junto com o app")
        self.auto.setChecked(bool(main.config.get("api_autostart", False)))
        self.auto.toggled.connect(lambda on: main.set_config("api_autostart", on))
        self.toggle = QPushButton()
        self.toggle.setObjectName("start")
        self.toggle.setFixedWidth(190)
        self.toggle.clicked.connect(self._toggle)
        row = QHBoxLayout()
        row.addWidget(QLabel("Porta:"))
        row.addWidget(self.port)
        row.addSpacing(18)
        row.addWidget(self.lan)
        row.addStretch(1)
        row.addWidget(self.toggle)
        sl.addWidget(self.state)
        sl.addLayout(row)
        sl.addWidget(self.auto)

        keybox, kl = titled_box("Chave de acesso")
        self.key = QLineEdit(main.config["api_key"])
        self.key.setReadOnly(True)
        copy_key = QPushButton("📋  Copiar")
        renew = QPushButton("Gerar nova chave")
        copy_key.clicked.connect(lambda: self._copy(self.key.text(), "Chave copiada."))
        renew.clicked.connect(self._renew)
        row = QHBoxLayout()
        row.addWidget(self.key, 1)
        row.addWidget(copy_key)
        row.addWidget(renew)
        kl.addLayout(row)
        kl.addWidget(hint("Envie no cabeçalho X-API-Key (ou Authorization: Bearer) em todas as chamadas, menos /ping. "
                          "Quem tiver esta chave consegue gerar áudio no seu computador — não publique."))

        docs, dl = titled_box("Endpoints disponíveis")
        table = QLabel(
            "<table cellspacing='0' cellpadding='5'>"
            "<tr><td><b style='color:#2ecc71'>GET</b></td><td><b>/ping</b></td><td>Estado do app. Não exige chave.</td></tr>"
            "<tr><td><b style='color:#2ecc71'>GET</b></td><td><b>/voices</b></td><td>Lista as vozes da sua biblioteca.</td></tr>"
            "<tr><td><b style='color:#ff9d4d'>POST</b></td><td><b>/tts</b></td><td>Texto → áudio. JSON: <i>text</i> (obrigatório), "
            "<i>voice</i> (nome ou id da biblioteca), <i>language</i> (pt, en…), <i>speed</i>, <i>steps</i>, <i>format</i> "
            "(wav, mp3, flac), <i>preset</i> (raw, broadcast, podcast, cinema, warm, bright), <i>verify</i> (true/false), "
            "<i>output</i> (“audio” devolve o arquivo; “file” salva na pasta de saída e devolve o caminho). "
            "Sem <i>voice</i>: use <i>instruct</i> (“female, young adult”) ou <i>ref_audio</i> + <i>ref_text</i>.</td></tr>"
            "<tr><td><b style='color:#ff9d4d'>POST</b></td><td><b>/transcribe</b></td><td>Áudio → texto. Envie o arquivo no corpo, "
            "ou JSON com <i>path</i> de um arquivo deste computador. Opcional: <i>language</i>.</td></tr></table>")
        table.setWordWrap(True)
        table.setTextFormat(Qt.RichText)
        dl.addWidget(table)

        example, el = titled_box("Exemplo pronto para copiar")
        self.kind = QComboBox()
        self.kind.setObjectName("accent")
        self.kind.addItems(["curl", "Python", "n8n / Make (HTTP Request)"])
        self.kind.currentIndexChanged.connect(self._refresh)
        copy_ex = QPushButton("📋  Copiar exemplo")
        copy_ex.clicked.connect(lambda: self._copy(self.sample.toPlainText(), "Exemplo copiado."))
        row = QHBoxLayout()
        row.addWidget(self.kind)
        row.addStretch(1)
        row.addWidget(copy_ex)
        self.sample = QPlainTextEdit()
        self.sample.setReadOnly(True)
        self.sample.setFixedHeight(118)
        self.sample.setStyleSheet("font-family:Consolas, monospace; font-size:12px;")
        el.addLayout(row)
        el.addWidget(self.sample)

        recent, rl = titled_box("Requisições recentes")
        self.requests = QPlainTextEdit()
        self.requests.setReadOnly(True)
        self.requests.setMaximumBlockCount(200)
        self.requests.setPlaceholderText("As chamadas recebidas aparecem aqui.")
        self.requests.setMinimumHeight(90)
        rl.addWidget(self.requests)

        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(24, 12, 24, 8)
        lay.setSpacing(13)
        for box in (server, keybox, docs, example, recent):
            lay.addWidget(box)
        lay.addStretch(1)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(inner)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(area)

        self.api.changed.connect(self._refresh)
        self.api.log.connect(lambda line: self.requests.appendPlainText(f"{time.strftime('%H:%M:%S')}  {line}"))
        self.port.valueChanged.connect(lambda v: (main.set_config("api_port", v), self._refresh()))
        self.lan.toggled.connect(lambda on: main.set_config("api_lan", on))
        self._refresh()
        if self.auto.isChecked():
            QTimer.singleShot(0, self.start)

    def _copy(self, text: str, message: str):
        QApplication.clipboard().setText(text)
        self.main.say(message)

    def _renew(self):
        if QMessageBox.question(self, APP_NAME, "Gerar uma chave nova? A atual deixa de funcionar em tudo que já "
                                                "estiver conectado.") != QMessageBox.Yes:
            return
        self.main.set_config("api_key", new_key())
        self.key.setText(self.main.config["api_key"])
        if self.api.running:
            self.start()
        self._refresh()

    def _toggle(self):
        if self.api.running:
            self.api.stop()
            self.main.say("Webhook parado.")
        else:
            self.start()

    def start(self):
        try:
            self.api.start(self.port.value(), self.main.config["api_key"], self.lan.isChecked())
            self.main.say(f"Webhook rodando em {self.api.url}")
        except OSError as exc:
            QMessageBox.critical(self, APP_NAME, f"Não foi possível abrir a porta {self.port.value()}: {exc}\n"
                                                 "Escolha outra porta.")

    def _refresh(self):
        on = self.api.running
        self.state.setText(f"<span style='color:#2ecc71'>●</span>  Rodando em {self.api.url}"
                           + ("  (aberto para a rede)" if self.api.host != "127.0.0.1" else "")
                           if on else "<span style='color:#ff7b7b'>●</span>  Parado")
        self.toggle.setText("⏹  Parar servidor" if on else "▶  Iniciar servidor")
        self.port.setEnabled(not on)
        self.lan.setEnabled(not on)
        base, key = f"http://127.0.0.1:{self.port.value()}", self.key.text()
        self.sample.setPlainText((
            f'curl -X POST {base}/tts ^\n'
            f'  -H "X-API-Key: {key}" ^\n'
            f'  -H "Content-Type: application/json" ^\n'
            f'  -d "{{\\"text\\": \\"Olá! Este áudio veio pela API.\\", \\"language\\": \\"pt\\", \\"format\\": \\"mp3\\"}}" ^\n'
            f'  --output fala.mp3',
            f'import requests\n\n'
            f'r = requests.post(\n'
            f'    "{base}/tts",\n'
            f'    headers={{"X-API-Key": "{key}"}},\n'
            f'    json={{"text": "Olá! Este áudio veio pela API.", "language": "pt", "format": "mp3"}},\n'
            f')\n'
            f'r.raise_for_status()\n'
            f'open("fala.mp3", "wb").write(r.content)',
            f'Método: POST\n'
            f'URL: {base}/tts\n'
            f'Cabeçalho: X-API-Key = {key}\n'
            f'Corpo (JSON): {{"text": "{{{{texto}}}}", "language": "pt", "format": "mp3", "output": "file"}}\n'
            f'Resposta: {{"file": "caminho do .mp3", "seconds": 3.2, "fidelity": 1.0}}\n'
            f'Se o n8n/Make rodar em outro computador, ligue “Permitir acesso de outros computadores” e troque 127.0.0.1 '
            f'pelo IP desta máquina.',
        )[self.kind.currentIndex()])


class MainWindow(QMainWindow):
    voices_changed = Signal()
    config_changed = Signal()
    busy_changed = Signal(bool)
    status_changed = Signal(str)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {VERSION}")
        self.resize(1440, 860)
        self.setStyleSheet(STYLE)
        self.bank = VoiceBank()
        self.engine = Engine(self.bank)
        try:
            self.config = json.loads((DATA_DIR / "config.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.config = {}
        self.worker: Worker | None = None
        self.models_ready = True  # conferido de verdade em _startup
        self.last_use = time.monotonic()
        self.api = ApiServer(self.engine, self.bank, self.config, self._touch, self)

        # barra lateral
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(152)
        logo = QLabel()
        pix = QPixmap(str(ROOT / "assets" / "logo.png"))
        pix.setDevicePixelRatio(2)  # nítido em telas de alta densidade
        logo.setPixmap(pix.scaled(56, 56, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        name = QLabel("Voice <span style='color:#00e5ff'>Studio</span>")
        name.setObjectName("brand")
        brand = QWidget()
        brand.setStyleSheet("background:transparent;")
        bl = QHBoxLayout(brand)
        bl.setContentsMargins(1, 0, 0, 5)
        bl.setSpacing(7)
        bl.addWidget(logo)
        bl.addWidget(name, 1)
        self.nav_studio = QPushButton("🎙  Voice Studio")
        self.nav_webhook = QPushButton("🔗  Webhook")
        self.nav_settings = QPushButton("⚙  Configurações")
        self.nav_output = QPushButton("📁  Pasta de saída")
        for b in (self.nav_studio, self.nav_webhook, self.nav_settings, self.nav_output):
            b.setObjectName("nav")
            b.setCursor(Qt.PointingHandCursor)
        for b in (self.nav_studio, self.nav_webhook, self.nav_settings):
            b.setCheckable(True)
        self.chip = QLabel()
        self.chip.setObjectName("chip")
        self.chip.setWordWrap(True)
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(8, 10, 8, 10)
        sl.setSpacing(7)
        sl.addWidget(brand)
        sl.addWidget(self.nav_studio)
        sl.addWidget(self.nav_webhook)
        sl.addStretch(1)
        sl.addWidget(self.progress)
        sl.addWidget(self.chip)
        sl.addWidget(self.nav_output)
        sl.addWidget(self.nav_settings)

        self.log = QPlainTextEdit()  # mostrado em Configuração do Ambiente › Registro de atividades
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(1000)
        self.log.setMinimumHeight(90)
        self.tabs = QTabWidget()
        self.clone = VoiceTab(self, "clone")
        self.tts = VoiceTab(self, "design")
        self.dialogue = DialogueTab(self)
        self.asr = TranscribeTab(self)
        self.settings = SettingsTab(self)
        for widget, label in ((self.clone, "🔊  Clone de Voz"), (self.tts, "🎛️  Texto para Voz"),
                              (self.dialogue, "💬  Diálogo de Várias Vozes"), (self.asr, "📝  Voz para Texto"),
                              (self.settings, "⚙️  Configuração do Ambiente")):
            self.tabs.addTab(widget, label)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.webhook = WebhookPage(self)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.tabs)
        self.stack.addWidget(self.webhook)
        self.nav_studio.clicked.connect(lambda: self._go(0, self.clone if self.tabs.currentWidget() is self.settings else None))
        self.nav_webhook.clicked.connect(lambda: self._go(1))
        self.nav_settings.clicked.connect(lambda: self._go(0, self.settings))
        self.api.changed.connect(lambda: self.nav_webhook.setText("🔗  Webhook  ●" if self.api.running else "🔗  Webhook"))
        self.nav_output.clicked.connect(lambda: os.startfile(OUTPUT_DIR))

        content = QWidget()
        cl = QVBoxLayout(content)
        cl.setContentsMargins(2, 8, 2, 6)
        cl.addWidget(self.stack, 1)
        root = QWidget()
        rl = QHBoxLayout(root)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        rl.addWidget(side)
        rl.addWidget(content, 1)
        self.setCentralWidget(root)

        self._idle = QTimer(self)
        self._idle.setInterval(30_000)
        self._idle.timeout.connect(self._check_idle)
        self._idle.start()
        self._tab_changed()
        self._set_busy(False)
        self.say("Pronto!")
        if not os.environ.get("VOICESTUDIO_NO_STARTUP"):  # testes automatizados pulam a preparação
            QTimer.singleShot(300, self._startup)

    # ---------- infraestrutura ----------
    def say(self, text: str):
        self.log.appendPlainText(f"{time.strftime('%H:%M:%S')}  {text}")
        self.status_changed.emit(text)

    def set_config(self, key: str, value):
        if self.config.get(key) != value:
            self.config[key] = value
            (DATA_DIR / "config.json").write_text(json.dumps(self.config, ensure_ascii=False, indent=2), encoding="utf-8")
            self.config_changed.emit()

    def _touch(self):
        self.last_use = time.monotonic()  # chamado pela API a cada requisição (adiar a liberação de VRAM)

    def _go(self, page: int, tab: QWidget | None = None):
        self.stack.setCurrentIndex(page)
        if tab is not None:
            self.tabs.setCurrentWidget(tab)
        self._tab_changed()

    def _tab_changed(self):
        on_webhook = self.stack.currentIndex() == 1
        on_settings = not on_webhook and self.tabs.currentWidget() is self.settings
        self.nav_webhook.setChecked(on_webhook)
        self.nav_settings.setChecked(on_settings)
        self.nav_studio.setChecked(not on_webhook and not on_settings)

    def _set_busy(self, busy: bool, label: str = ""):
        self.progress.setVisible(busy)
        self.progress.setRange(0, 0)
        self.busy_changed.emit(busy)
        if busy:
            self.chip.setText(f"⏳ {label}")
            self.status_changed.emit(label)
        else:
            dev = "GPU" if self.engine.device.startswith("cuda") else "CPU"
            if self.engine.loaded:
                state, tip = f"● Modelo pronto ({dev})", "Voz carregada na memória: a geração começa na hora."
            elif self.models_ready:
                state, tip = "Modelo em espera", ("O modelo está instalado e carrega sozinho na próxima geração.\n"
                                                 "Ele sai da memória quando o app fica ocioso, para liberar a VRAM.")
            else:
                state, tip = "Modelo não baixado", "Baixe em Configuração do Ambiente › Baixar modelos."
            self.chip.setText(state)
            self.chip.setToolTip(tip)
            self.settings.set_loaded(state.lstrip("● "))

    def run(self, fn, on_done, label: str, on_event=None):
        if self.worker is not None:
            return self.say("Processando, aguarde…")
        w = Worker(fn, self)
        self.worker = w
        w.log.connect(self.say)
        w.progress.connect(lambda i, n: (self.progress.setRange(0, n), self.progress.setValue(i)))
        if on_event:
            w.event.connect(on_event)

        def finish(ok: bool, payload):
            self.worker = None
            self.last_use = time.monotonic()
            self._set_busy(False)
            if ok:
                on_done(payload)
            else:
                self.say(f"Erro: {payload}")
                QMessageBox.critical(self, APP_NAME, str(payload))

        w.done.connect(lambda r: finish(True, r))
        w.failed.connect(lambda e: finish(False, e))
        w.finished.connect(w.deleteLater)
        self._set_busy(True, label)
        w.start()

    def cancel(self):
        if self.worker:
            self.worker.cancel = True
            self.say("Parando após a linha atual…")

    def unload(self):
        if self.worker is not None:
            return self.say("Processando, aguarde…")
        self.engine.unload()
        self._set_busy(False)
        self.say("Memória liberada.")

    # ---------- preparação: vozes de exemplo e modelos ----------
    def _startup(self):
        from .models import missing

        pack = ROOT / "assets" / "vozes_exemplo.zip"
        if pack.exists() and not self.config.get("pack_installed"):
            if not any(v.factory for v in self.bank.list()):
                self.bank.restore(pack)
                self.voices_changed.emit()
            self.set_config("pack_installed", True)  # se o usuário apagar as vozes, elas não voltam sozinhas
        need = missing()
        self.models_ready = self.settings.refresh_models()
        self._set_busy(False)
        if need:
            answer = QMessageBox.question(
                self, "Modelos de IA ausentes",
                "O Voice Studio precisa baixar os modelos de IA para funcionar (cerca de 5 GB, uma vez só).\n\n"
                f"Faltam: {', '.join(need)}.\n\nBaixar agora?")
            if answer == QMessageBox.Yes:
                self.download_models()
            else:
                self.say("Modelos não baixados. Baixe depois em Configuração do Ambiente.")
        elif self.config.get("autoload", True):
            self.warm_up()

    def download_models(self):
        from .models import download_all

        def done(_):
            self.models_ready = self.settings.refresh_models()
            self.say("Modelos de IA baixados.")
            self.warm_up()

        self.run(lambda w: download_all(w.log.emit, w.progress.emit), done, "Baixando modelos de IA…")

    def warm_up(self):
        self.run(lambda w: self.engine.warm_up(w.log.emit), lambda _: self.say("Pronto!"), "Carregando modelos…")

    def create_voice_pack(self):
        """Gera o pacote de vozes de exemplo (sintéticas, criadas pelo próprio modelo)."""
        from .factory import PACK, create_pack

        def done(made: int):
            self.say(f"{made} voz(es) de exemplo adicionada(s) à biblioteca." if made
                     else "As vozes de exemplo já estão todas na biblioteca.")
            self.voices_changed.emit()

        self.run(lambda w: create_pack(self.engine, self.bank, w.log.emit, w.progress.emit, lambda: w.cancel),
                 done, f"Criando {len(PACK)} vozes de exemplo…")

    def edit_pronunciation(self, lang_combo: QComboBox, texts: list[str]):
        if PronunciationDialog(self, lang_combo.currentData(), lang_combo.currentText(), texts).exec():
            self.say("Dicionário de pronúncia salvo. Regere (↻) as linhas afetadas.")

    def _check_idle(self):
        minutes = self.settings.idle.value()
        loaded = self.engine.loaded or self.engine.asr is not None
        if minutes and loaded and self.worker is None and time.monotonic() - self.last_use > minutes * 60:
            self.say(f"Ocioso há {minutes} min — liberando a VRAM.")
            self.unload()

    def closeEvent(self, event):
        self.api.stop()
        if self.worker is not None:
            self.worker.cancel = True
            self.worker.wait(5000)
        try:
            import sounddevice as sd

            sd.stop()
        except Exception:
            pass
        super().closeEvent(event)
