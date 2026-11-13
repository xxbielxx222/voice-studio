"""Tabela de roteiro: uma linha por fala, com status, ouvir, regerar, salvar e exportar."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import APP_NAME, OUTPUT_DIR
from .audio import PRESETS, master, normalize, save_audio, silence, to_srt
from .speak import prepare
from .widgets import Collapsible, PlayerBar, SliderRow, clock, hint, tool

STATUS = {"wait": "⬜ Aguardando", "gen": "⏳ Gerando", "done": "✅ Concluído", "check": "⚠️ Conferir",
          "error": "❌ Erro"}
LOW_SCORE = 0.85  # abaixo disso a linha fica marcada para conferir
FORMATS = "wav", "mp3", "flac"


@dataclass(eq=False)
class Row:
    text: str
    speaker: str = ""
    audio: np.ndarray | None = None
    status: str = "wait"
    error: str = ""
    score: float | None = None
    heard: str = ""


def _form(*rows) -> QWidget:
    w = QWidget()
    w.setObjectName("plain")
    f = QFormLayout(w)
    f.setContentsMargins(2, 0, 2, 0)
    f.setVerticalSpacing(7)
    for row in rows:
        f.addRow(*row) if isinstance(row, tuple) else f.addRow(row)
    return w


class ScriptPanel(QWidget):
    """Tabela + player. As opções (`sections()`) e os botões (`controls()`) são posicionados pela aba.

    `resolve(row)` devolve (voz, multiplicador de velocidade) ou levanta ValueError.
    """

    def __init__(self, main, resolve, language, with_speaker: bool = False):
        super().__init__()
        self.main, self.resolve, self.language = main, resolve, language
        self.with_speaker = with_speaker
        self.rows: list[Row] = []
        self._building = False

        heads = ["#", "Linha do tempo"] + (["Personagem"] if with_speaker else []) + ["Conteúdo", "Palavras", "Status", "Ação"]
        self.c_text = 3 if with_speaker else 2
        self.c_score, self.c_status, self.c_act = (self.c_text + k for k in (1, 2, 3))
        self.table = QTableWidget(0, len(heads))
        self.table.setHorizontalHeaderLabels(heads)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setWordWrap(True)
        hh = self.table.horizontalHeader()
        for c in range(len(heads)):
            hh.setSectionResizeMode(c, QHeaderView.Stretch if c == self.c_text else QHeaderView.ResizeToContents)
        self.table.horizontalHeaderItem(self.c_score).setToolTip(
            "Quanto do texto foi falado corretamente, conferido por transcrição automática.")
        self.table.itemChanged.connect(self._edited)

        self.count = hint("")
        self.count.setWordWrap(False)
        clear_btn = QPushButton("Limpar tudo")
        play_all = QPushButton("▶  Ouvir tudo")
        for b in (clear_btn, play_all):
            b.setObjectName("small")
        clear_btn.clicked.connect(lambda: self.set_rows([]))
        play_all.clicked.connect(self.play_all)

        self.player = PlayerBar()
        self.status = QLabel("Pronto!")
        main.status_changed.connect(self.status.setText)
        foot = QHBoxLayout()  # uma linha só: mensagem à esquerda, resumo e ações à direita
        foot.setContentsMargins(6, 0, 0, 0)
        foot.addWidget(self.status, 1)
        foot.addWidget(self.count)
        foot.addWidget(clear_btn)
        foot.addWidget(play_all)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lay.addWidget(self.table, 1)
        lay.addWidget(self.player)
        lay.addLayout(foot)

        self._build_options()
        self.gap.changed.connect(self._timeline)
        self.start_btn = QPushButton("▶  Iniciar processamento")
        self.start_btn.setObjectName("start")
        self.stop_btn = QPushButton("⏹  Parar")
        self.stop_btn.setObjectName("stop")
        self.stop_btn.setEnabled(False)
        self.start_btn.clicked.connect(lambda: self.start())
        self.stop_btn.clicked.connect(main.cancel)
        main.busy_changed.connect(lambda busy: (self.start_btn.setEnabled(not busy), self.stop_btn.setEnabled(busy)))

    # ---------- opções (colocadas na coluna esquerda pela aba) ----------
    def _build_options(self):
        self.steps = SliderRow(8, 64, 32, 1, "{:.0f}")
        self.steps.setToolTip("Mais passos = mais qualidade e mais tempo. 16 já é bom para rascunho.")
        self.guidance = SliderRow(0, 6, 2, 0.1, "{:.2f}")
        self.guidance.setToolTip("Quanto o modelo segue a voz/descrição. Padrão 2,00.")
        self.speed = SliderRow(0.5, 2, 1, 0.05, "{:.2f}x")
        # No diálogo a velocidade é por personagem (painel Atribuição de vozes).
        self.advanced = _form(("Passos:", self.steps), ("Orientação:", self.guidance),
                              *([] if self.with_speaker else [("Velocidade de leitura:", self.speed)]))

        self.preset = QComboBox()
        self.preset.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for label, key, desc in PRESETS:
            self.preset.addItem(label, key)
            self.preset.setItemData(self.preset.count() - 1, desc, Qt.ToolTipRole)
        self.preset_desc = hint(PRESETS[0][2])
        self.preset.currentIndexChanged.connect(lambda i: self.preset_desc.setText(PRESETS[i][2]))
        self.equalize = QCheckBox("Equalizar volume entre as falas")
        self.equalize.setChecked(True)
        self.mastering = _form(("Predefinição:", self.preset), self.preset_desc, self.equalize)

        self.gap = SliderRow(0, 3000, 300 if self.with_speaker else 80, 10, "{:.0f}ms")
        self.gap.setToolTip("Silêncio entre uma fala e a próxima no áudio final.")
        self.verify = QCheckBox("Conferir palavras e regerar se errar")
        self.verify.setChecked(True)
        self.verify.setToolTip("Depois de gerar cada linha, transcreve o áudio e compara com o texto.\n"
                               "Se as palavras não baterem, gera de novo (até 3 tentativas) e fica com a melhor.")
        self.batch = _form(("Pausa de silêncio:", self.gap), self.verify)

        self.fmt = QComboBox()
        self.fmt.setObjectName("accent")
        self.fmt.addItems([f.upper() for f in FORMATS])
        self.mode = QComboBox()
        self.mode.setObjectName("accent")
        self.mode.addItem("Mesclar em 1 arquivo", "concat")
        self.mode.addItem("Um arquivo por frase", "individual")
        self.out_dir = QLineEdit(self.main.config.get("out_dir", str(OUTPUT_DIR)))
        self.out_dir.editingFinished.connect(lambda: self.main.set_config("out_dir", self.out_dir.text().strip()))
        self.main.config_changed.connect(lambda: self.out_dir.setText(self.main.config.get("out_dir", str(OUTPUT_DIR))))
        browse = tool("…", "Escolher pasta de saída")
        browse.setObjectName("icon")
        browse.clicked.connect(self._pick_folder)
        folder = QHBoxLayout()
        folder.addWidget(self.out_dir, 1)
        folder.addWidget(browse)
        self.srt = QCheckBox("Exportar legendas também (.srt)")
        self.srt.setChecked(True)
        self.srt.setToolTip("Cria um .srt ao lado do áudio mesclado, com os tempos reais de cada frase.")
        self.export_btn = QPushButton("💾  Exportar áudio")
        self.export_btn.clicked.connect(self.export)
        self.exporting = _form(("Formato:", self.fmt), ("Modo:", self.mode), ("Pasta de saída:", folder),
                               self.srt, self.export_btn)

    def _pick_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Escolher pasta de saída", self.out_dir.text())
        if folder:
            self.out_dir.setText(folder)
            self.main.set_config("out_dir", folder)

    def sections(self) -> dict[str, Collapsible]:
        return {"advanced": Collapsible("Configurações avançadas", self.advanced),
                "mastering": Collapsible("Masterização de áudio", self.mastering),
                "batch": Collapsible("Processamento em lote", self.batch),
                "exporting": Collapsible("Configurações de exportação", self.exporting)}

    def controls(self) -> QWidget:
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 6, 8, 0)
        row.addWidget(self.start_btn, 3)
        row.addWidget(self.stop_btn, 2)
        return w

    # ---------- linhas ----------
    def set_rows(self, items: list[tuple[str, str]]):
        """items: (personagem, texto)."""
        self.rows = [Row(text, speaker) for speaker, text in items]
        self._rebuild()

    def add_rows(self, items: list[tuple[str, str]]):
        self.rows += [Row(text, speaker) for speaker, text in items]
        self._rebuild()

    def _cell(self, text: str, editable: bool = False, center: bool = False) -> QTableWidgetItem:
        item = QTableWidgetItem(text)
        flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        item.setFlags(flags | Qt.ItemIsEditable if editable else flags)
        if center:
            item.setTextAlignment(Qt.AlignCenter)
        return item

    def _rebuild(self):
        self._building = True
        self.table.setRowCount(len(self.rows))
        for i, row in enumerate(self.rows):
            self.table.setItem(i, 0, self._cell(str(i + 1), center=True))
            self.table.setItem(i, 1, self._cell("", center=True))
            if self.with_speaker:
                self.table.setItem(i, 2, self._cell(row.speaker))
            self.table.setItem(i, self.c_text, self._cell(row.text, editable=True))
            self.table.setItem(i, self.c_score, self._cell("", center=True))
            self.table.setItem(i, self.c_status, self._cell("", center=True))
            box = QWidget()
            bl = QHBoxLayout(box)
            bl.setContentsMargins(2, 0, 2, 0)
            bl.setSpacing(0)
            play = tool("▶", "Reproduzir áudio")
            regen = tool("↻", "Regerar este segmento")
            save = tool("💾", "Salvar o áudio desta linha no disco")
            delete = tool("✕", "Excluir esta linha")
            play.clicked.connect(lambda _=False, r=row: self.play_row(r))
            regen.clicked.connect(lambda _=False, r=row: self.start([r]))
            save.clicked.connect(lambda _=False, r=row: self.save_row(r))
            delete.clicked.connect(lambda _=False, r=row: self.delete_row(r))
            for b in (play, regen, save, delete):
                bl.addWidget(b)
            row.buttons = (play, save)
            self.table.setCellWidget(i, self.c_act, box)
            self._refresh(row, i)
        self._building = False
        self.table.resizeRowsToContents()
        self._timeline()

    def _refresh(self, row: Row, i: int | None = None):
        i = self.rows.index(row) if i is None else i
        was, self._building = self._building, True
        score = self.table.item(i, self.c_score)
        score.setText("—" if row.score is None or row.audio is None else f"{row.score:.0%}")
        score.setToolTip(f"Ouvido: {row.heard}" if row.heard else "")
        status = self.table.item(i, self.c_status)
        status.setText(STATUS[row.status])
        status.setToolTip(row.error)
        for b in row.buttons:
            b.setEnabled(row.audio is not None)
        self._building = was
        if not was:
            self._timeline()

    def _timeline(self):
        """Atualiza a coluna Linha do tempo (posição de cada fala no áudio final) e o resumo."""
        was, self._building = self._building, True
        sr, gap, cursor, done = self.main.engine.sample_rate, self.gap.value() / 1000, 0.0, 0
        for i, row in enumerate(self.rows):
            if row.audio is None:
                self.table.item(i, 1).setText("—")
                continue
            dur = len(row.audio) / sr
            self.table.item(i, 1).setText(f"{clock(cursor)} → {clock(cursor + dur)}")
            cursor += dur + gap
            done += 1
        self._building = was
        self.count.setText(f"{done}/{len(self.rows)} linhas  ·  {clock(max(0.0, cursor - gap))}" if self.rows else "")

    def _edited(self, item: QTableWidgetItem):
        if self._building or item.column() != self.c_text:
            return
        row = self.rows[item.row()]
        if item.text().strip() != row.text:
            row.text, row.audio, row.status, row.error = item.text().strip(), None, "wait", ""
            row.score, row.heard = None, ""
            self._refresh(row)
            self.table.resizeRowToContents(item.row())

    def delete_row(self, row: Row):
        self.rows.remove(row)
        self._rebuild()

    # ---------- geração ----------
    def start(self, rows: list[Row] | None = None):
        if not self.rows:
            return QMessageBox.information(self, APP_NAME, "A tabela de roteiro está vazia. Adicione o texto primeiro.")
        if rows is None:
            rows = [r for r in self.rows if r.audio is None and r.text.strip()]
            if not rows:
                return QMessageBox.information(
                    self, APP_NAME, "Todas as linhas já têm áudio. Use ↻ na linha para regerar, ou edite o texto.")
        try:
            plan = [(self.rows.index(row) + 1, row, *self.resolve(row)) for row in rows]
        except ValueError as exc:
            return QMessageBox.warning(self, APP_NAME, str(exc))
        steps, guidance, speed = int(self.steps.value()), self.guidance.value(), self.speed.value()
        language, engine, verify = self.language(), self.main.engine, self.verify.isChecked()

        def job(w):
            engine.load(w.log.emit)
            ok = 0
            for k, (num, row, voice, mult) in enumerate(plan):
                if w.cancel:
                    break
                w.progress.emit(k, len(plan))
                w.event.emit((row, "gen", None))
                try:
                    opts = dict(speed=speed * mult, steps=steps, guidance=guidance, language=language, log=w.log.emit)
                    if verify:
                        audio, score, heard = engine.synth_checked(row.text, voice, **opts)
                    else:
                        audio, score, heard = engine.synth(prepare(row.text, language), voice, **opts), None, ""
                    low = score is not None and score < LOW_SCORE
                    if low:
                        w.log.emit(f"Linha {num}: só {score:.0%} das palavras conferem — ouvi: “{heard}”")
                    w.event.emit((row, "check" if low else "done", (audio, score, heard)))
                    ok += 1
                except Exception as exc:
                    w.log.emit(f"Linha {num}: {exc}")
                    w.event.emit((row, "error", str(exc)))
            return ok

        def done(ok: int):
            self.main.say(f"Concluído! Geradas {ok}/{len(plan)} linhas.")
            if len(plan) == 1 and ok == 1:
                self.play_row(plan[0][1])

        self.main.run(job, done, f"Gerando {len(plan)} linha(s)…", on_event=self._event)

    def _event(self, payload):
        row, status, data = payload
        if row not in self.rows:
            return
        row.status = status
        if status in ("done", "check"):
            (row.audio, row.score, row.heard), row.error = data, ""
        elif status == "error":
            row.error = data
        elif status == "gen":
            self.table.scrollToItem(self.table.item(self.rows.index(row), 0))
        self._refresh(row)

    # ---------- áudio ----------
    def _processed(self, row: Row) -> np.ndarray:
        return normalize(row.audio) if self.equalize.isChecked() else row.audio

    def _final(self, audio: np.ndarray) -> np.ndarray:
        return master(audio, self.main.engine.sample_rate, self.preset.currentData())

    def merged(self) -> tuple[np.ndarray, list[tuple[float, float, str]]] | None:
        sr, gap = self.main.engine.sample_rate, self.gap.value() / 1000
        parts, segments, cursor = [], [], 0.0
        for row in self.rows:
            if row.audio is None:
                continue
            audio = self._processed(row)
            dur = len(audio) / sr
            segments.append((cursor, cursor + dur, row.text))
            parts += [audio, silence(gap, sr)]
            cursor += dur + gap
        return (self._final(np.concatenate(parts[:-1])), segments) if parts else None

    def play_row(self, row: Row):
        if row.audio is not None:
            self.player.set_audio(self._final(self._processed(row)), self.main.engine.sample_rate,
                                  f"Linha {self.rows.index(row) + 1}")
            self.main.say(f"Reproduzindo linha {self.rows.index(row) + 1}.")

    def play_all(self):
        result = self.merged()
        if result is None:
            return QMessageBox.information(self, APP_NAME, "Nenhum áudio gerado ainda.")
        self.player.set_audio(result[0], self.main.engine.sample_rate, "Roteiro completo")

    def save_row(self, row: Row):
        ext = FORMATS[self.fmt.currentIndex()]
        default = OUTPUT_DIR / f"linha_{self.rows.index(row) + 1:03d}.{ext}"
        path, _ = QFileDialog.getSaveFileName(self, "Salvar arquivo de áudio", str(default), f"*.{ext}")
        if path:
            save_audio(path, self.player.stretch(self._final(self._processed(row))), self.main.engine.sample_rate)
            self.main.say(f"Salvo: {path}")

    def export(self):
        """Exporta para a pasta de saída escolhida, sem perguntar o nome do arquivo."""
        ready = [r for r in self.rows if r.audio is not None]
        if not ready:
            return QMessageBox.information(self, APP_NAME, "Nenhum áudio para exportar.")
        ext, sr, rate = FORMATS[self.fmt.currentIndex()], self.main.engine.sample_rate, self.player.rate
        folder = Path(self.out_dir.text().strip() or OUTPUT_DIR)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if self.mode.currentData() == "concat":
                self.last_export = folder / f"roteiro_{stamp}.{ext}"
                audio, segments = self.merged()
                save_audio(self.last_export, self.player.stretch(audio), sr)
                if self.srt.isChecked():
                    timed = [(a / rate, b / rate, text) for a, b, text in segments]
                    self.last_export.with_suffix(".srt").write_text(to_srt(timed), encoding="utf-8")
                self.main.say(f"Arquivo salvo: {self.last_export}")
            else:
                self.last_export = folder / f"roteiro_{stamp}"
                for row in ready:
                    tag = re.sub(r"[^\w\-]+", "", row.speaker)
                    name = f"{self.rows.index(row) + 1:03d}{'_' + tag if tag else ''}.{ext}"
                    save_audio(self.last_export / name, self.player.stretch(self._final(self._processed(row))), sr)
                self.main.say(f"Exportados {len(ready)} arquivos para: {self.last_export}")
        except Exception as exc:
            QMessageBox.critical(self, APP_NAME, f"Falha ao exportar: {exc}")
