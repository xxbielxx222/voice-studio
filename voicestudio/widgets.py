"""Componentes reutilizáveis: tema, worker, seção recolhível, forma de onda e player."""
from __future__ import annotations

import time
import traceback

import numpy as np
from PySide6.QtCore import QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QSlider, QToolButton, QVBoxLayout, QWidget,
)

ACCENT = "#00d8f0"
STYLE = """
QWidget { background:#0b0e14; color:#e0e0e0; font-family:'Segoe UI'; font-size:12px; }
QLabel, QCheckBox { background:transparent; }
QLineEdit, QPlainTextEdit, QComboBox, QDoubleSpinBox, QSpinBox, QTableWidget {
  background:#12161d; border:1px solid #2a3342; border-radius:6px; padding:5px 7px; selection-background-color:#006d7a; }
QPlainTextEdit:focus, QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus { border-color:#00d8f0; }
QComboBox#accent { color:#00e5ff; font-weight:700; background:#2b3240; border-color:#2b3240; }
QComboBox::drop-down { subcontrol-origin:padding; subcontrol-position:center right; width:28px;
  border-left:1px solid #2a3342; }
QComboBox::down-arrow { image:none; width:9px; height:3px; background:#00d8f0; border-radius:1px; }
QComboBox QAbstractItemView::item { padding:7px 10px; min-height:24px; }
QComboBox QAbstractItemView::item:selected { background:#252b38; color:#00e5ff; }
QLabel#sectionTitle { color:#00d8f0; font-weight:700; }
QLabel#boxTitle { color:#00d8f0; font-weight:700; background:#252b38; padding:5px 13px;
  border-top-left-radius:8px; border-top-right-radius:8px; }
QFrame#box { background:#161a22; border:1px solid #2a3342; border-radius:10px; }
QFrame#box QLabel, QFrame#box QCheckBox { background:transparent; }
QFrame#good { background:#10262b; border:1px solid #1d4a52; border-radius:8px; }
QFrame#warn { background:#2a2018; border:1px solid #7a4a1e; border-radius:6px; }
QFrame#warn QLabel { color:#ff9d4d; }
QLabel#ok { color:#2ecc71; font-weight:700; }
QLabel#tiny { color:#6b7280; font-size:11px; }
QFrame#line { background:#2a3342; max-height:1px; border:none; }
QToolButton#icon { background:#252b38; border-radius:6px; padding:8px 10px; }
QToolButton#icon:hover { background:#303849; }
QToolButton#icon::menu-indicator { image:none; }
QToolButton#reset { color:#00d8f0; font-size:15px; }
QMenu { background:#1a1e26; border:1px solid #303642; padding:4px; }
QMenu::item { padding:7px 18px; border-radius:4px; }
QMenu::item:selected { background:#252b38; color:#00e5ff; }
QComboBox QAbstractItemView { background:#1a1e26; color:#e0e0e0; border:1px solid #303642; selection-background-color:#006d7a; }
QPushButton { background:#1a1e26; border:1px solid #2a3342; border-radius:6px; padding:6px 11px; font-weight:600; }
QPushButton:hover { background:#252a35; border-color:#40485a; }
QPushButton:disabled { color:#5a6070; background:#141820; border-color:#222835; }
QPushButton#primary { background:#0f2a33; border:1px solid #00a8b3; color:#00e5ff; }
QPushButton#primary:hover { background:#12353f; }
QPushButton#start { background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #00e0ff,stop:0.55 #2f7bff,stop:1 #8a2be2);
  border:none; color:#ffffff; font-size:13px; font-weight:700; padding:12px 8px; }
QPushButton#start:hover { background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #4decff,stop:0.55 #5a97ff,stop:1 #a352ee); }
QPushButton#start:disabled { background:#1d2b3a; color:#5a6f85; }
QPushButton#stop { padding:12px 10px; font-size:13px; }
QPushButton#danger { color:#ff7b7b; }
QPushButton#solid { background:#00d8f0; border:none; color:#051218; font-weight:700; padding:10px 18px; }
QPushButton#solid:hover { background:#33ebff; }
QPushButton#small { background:#252b38; border:none; color:#00e5ff; padding:4px 10px; font-size:11px; }
QPushButton#small:hover { background:#303849; }
QPushButton#round { background:#00d8f0; border:none; border-radius:18px; color:#051218; font-size:14px; padding:0; }
QPushButton#round:hover { background:#33ebff; }
QPushButton#round:disabled { background:#1d3a40; color:#4f7a80; }
QFrame#sidebar { background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #1b2740,stop:1 #151e33); border:none; }
QFrame#sidebar QLabel { background:transparent; }
QPushButton#nav { background:#1f3147; border:2px solid transparent; border-radius:8px; padding:8px 9px;
  text-align:left; font-size:13px; font-weight:700; color:#ffffff; }
QPushButton#nav:hover { background:#27405c; }
QPushButton#nav:checked { border-color:#35c8e8; background:#1c3550; }
QLabel#brand { font-size:14px; font-weight:800; color:#ffffff; }
QLabel#chip { color:#7fe9f5; font-weight:600; background:#10272c; border:1px solid #1d4a52; border-radius:7px; padding:5px 7px; font-size:11px; }
QToolButton { background:transparent; border:none; border-radius:5px; padding:2px 4px; font-size:13px; }
QToolButton:hover { background:#303642; }
QToolButton:disabled { color:#40485a; }
QFrame#collapseHead { background:#2b3240; border-radius:8px; }
QFrame#collapseHead:hover { background:#333b4c; }
QLabel#collapseTitle { color:#00d8f0; font-weight:700; font-size:11px; }
QLabel#collapseArrow { color:#00d8f0; font-size:10px; }
QFrame#collapseBody { background:#161a22; border:1px solid #2b3240; border-top:none;
  border-bottom-left-radius:8px; border-bottom-right-radius:8px; }
QFrame#collapseBody QWidget#plain { background:transparent; }
QTabWidget::pane { border:none; }
QTabBar::tab { background:#12161d; border:1px solid #2a3342; border-radius:8px; padding:10px 20px; margin:0 6px 6px 0;
  color:#cfd3da; font-size:13px; }
QTabBar::tab:hover { border-color:#40485a; }
QTabBar::tab:selected { color:#00e5ff; border-color:#00a8b3; background:#0f2a33; }
QHeaderView::section { background:#12161d; color:#cfd3da; border:none; border-bottom:1px solid #2a3342; padding:8px 6px; font-weight:700; }
QTableWidget { gridline-color:#1c212b; alternate-background-color:#0f1319; padding:0; }
QTableWidget::item { padding:2px 5px; }
QTableWidget::item:selected { background:#12333a; color:#ffffff; }
QTableWidget QComboBox, QTableWidget QDoubleSpinBox { margin:3px; padding:3px 5px; }
QProgressBar { background:#0e1117; border:1px solid #2a3342; border-radius:4px; height:8px; text-align:center; color:transparent; }
QProgressBar::chunk { background:#00d8f0; border-radius:3px; }
QSlider::groove:horizontal { height:4px; background:#2a3342; border-radius:2px; }
QSlider::sub-page:horizontal { background:#00d8f0; border-radius:2px; }
QSlider::handle:horizontal { background:#00d8f0; width:14px; height:14px; margin:-5px 0; border-radius:7px; }
QLabel#hint { color:#8a8f99; }
QLabel#now { color:#00e5ff; font-size:14px; font-weight:700; }
QCheckBox { spacing:7px; }
QCheckBox::indicator { width:15px; height:15px; border:1px solid #5a6070; border-radius:5px; background:#0e1117; }
QCheckBox::indicator:hover { border-color:#2ecc71; }
QCheckBox::indicator:checked { background:#27ae60; border-color:#27ae60; }
QScrollArea { border:none; }
QScrollBar:vertical { background:transparent; width:10px; }
QScrollBar::handle:vertical { background:#40485a; border-radius:5px; min-height:30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
QScrollBar:horizontal { background:transparent; height:10px; }
QScrollBar::handle:horizontal { background:#40485a; border-radius:5px; min-width:30px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width:0; }
QScrollBar::add-page, QScrollBar::sub-page { background:transparent; }
QToolTip { background:#252a35; color:#e0e0e0; border:1px solid #40485a; padding:4px; }
"""


class Worker(QThread):
    done = Signal(object)
    failed = Signal(str)
    log = Signal(str)
    progress = Signal(int, int)
    event = Signal(object)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn
        self.cancel = False

    def run(self):
        try:
            self.done.emit(self.fn(self))
        except Exception as exc:  # mostrado na interface
            traceback.print_exc()
            self.failed.emit(f"{type(exc).__name__}: {exc}")


def primary(text: str) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("primary")
    return b


def hint(text: str) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName("hint")
    lb.setWordWrap(True)
    return lb


def tool(text: str, tip: str) -> QToolButton:
    b = QToolButton()
    b.setText(text)
    b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


class _Head(QFrame):
    clicked = Signal()

    def mousePressEvent(self, _):
        self.clicked.emit()


class Collapsible(QWidget):
    """Barra com título e seta; clicar mostra/esconde o conteúdo."""

    def __init__(self, title: str, content: QWidget, opened: bool = False, parent=None):
        super().__init__(parent)
        head = _Head()
        head.setObjectName("collapseHead")
        head.setCursor(Qt.PointingHandCursor)
        label = QLabel(title)
        label.setObjectName("collapseTitle")
        self.arrow = QLabel()
        self.arrow.setObjectName("collapseArrow")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(12, 7, 12, 7)
        hl.addWidget(label, 1)
        hl.addWidget(self.arrow)
        self.body = QFrame()
        self.body.setObjectName("collapseBody")
        bl = QVBoxLayout(self.body)
        bl.setContentsMargins(9, 8, 9, 8)
        bl.addWidget(content)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(head)
        lay.addWidget(self.body)
        head.clicked.connect(lambda: self.set_open(not self.body.isVisible()))
        self.set_open(opened)

    def set_open(self, opened: bool):
        self.body.setVisible(opened)
        self.arrow.setText("▲" if opened else "▼")


class Waveform(QWidget):
    """Forma de onda com o trecho já tocado em destaque; clique para pular."""
    seek = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(58)
        self.peaks = np.zeros(0, dtype=np.float32)
        self.pos = 0.0

    def set_audio(self, audio):
        if audio is None or not len(audio):
            self.peaks = np.zeros(0, dtype=np.float32)
        else:
            chunks = np.array_split(np.abs(audio), min(480, len(audio)))
            peaks = np.array([c.max() for c in chunks], dtype=np.float32)
            self.peaks = peaks / max(float(peaks.max()), 1e-6)
            self.setCursor(Qt.PointingHandCursor)
        self.pos = 0.0
        self.update()

    def set_pos(self, frac: float):
        self.pos = frac
        self.update()

    def mousePressEvent(self, event):
        if len(self.peaks):
            self.seek.emit(min(1.0, max(0.0, event.position().x() / max(1, self.width()))))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#1e222b"))
        p.drawRoundedRect(QRectF(self.rect()), 8, 8)
        n = len(self.peaks)
        if not n:
            p.setPen(QColor("#5a6070"))
            p.drawText(self.rect(), Qt.AlignCenter, "Nenhum arquivo de áudio")
            return
        w, h = self.width() - 16, self.height()
        bar = w / n
        played, rest = QColor(ACCENT), QColor("#465066")
        for i, v in enumerate(self.peaks):
            hh = max(1.0, float(v) * (h - 18) / 2)
            p.setBrush(played if i / n < self.pos else rest)
            p.drawRect(QRectF(8 + i * bar, h / 2 - hh, max(1.0, bar - 1), hh * 2))


class SliderRow(QWidget):
    """Controle deslizante com o valor ao lado e botão de restaurar o padrão."""
    changed = Signal()

    def __init__(self, low: float, high: float, default: float, step: float = 1.0, fmt: str = "{:.0f}", parent=None):
        super().__init__(parent)
        self.step, self.default, self.fmt = step, default, fmt
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(round(low / step), round(high / step))
        self.label = QLabel()
        self.label.setFixedWidth(46)
        self.label.setAlignment(Qt.AlignCenter)
        reset = tool("↻", "Restaurar o padrão")
        reset.setObjectName("reset")
        reset.clicked.connect(lambda: self.setValue(self.default))
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.slider, 1)
        row.addWidget(self.label)
        row.addWidget(reset)
        self.slider.valueChanged.connect(self._moved)
        self.setValue(default)

    def _moved(self):
        self.label.setText(self.fmt.format(self.value()))
        self.changed.emit()

    def value(self) -> float:
        return self.slider.value() * self.step

    def setValue(self, value: float):
        self.slider.setValue(round(value / self.step))
        self.label.setText(self.fmt.format(self.value()))


def clock(t: float) -> str:
    return f"{int(t) // 60:02d}:{int(t) % 60:02d}"


class PlayerBar(QWidget):
    """Forma de onda + tocar/pausar, barra de posição e velocidade. Só um player toca por vez."""
    _active = None
    SPEEDS = (0.75, 1.0, 1.25, 1.5, 2.0)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.source: np.ndarray | None = None  # áudio na velocidade original
        self.audio: np.ndarray | None = None   # áudio na velocidade escolhida
        self.sr = 24000
        self.pos = 0.0  # segundos já tocados
        self.playing = False
        self._t0 = 0.0
        self.wave = Waveform()
        self.wave.seek.connect(self.play)
        self.play_btn = QPushButton("▶")
        self.play_btn.setObjectName("round")
        self.play_btn.setFixedSize(36, 36)
        self.play_btn.setToolTip("Reproduzir/Pausar")
        self.now = QLabel("00:00")
        self.now.setObjectName("now")
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 1000)
        self.total = hint("00:00")
        self.speed = QComboBox()
        self.speed.setObjectName("accent")
        for rate in self.SPEEDS:
            self.speed.addItem(f"{rate:g}x", rate)
        self.speed.setCurrentIndex(1)
        self.speed.setToolTip("Velocidade da prévia. O áudio exportado é salvo nessa mesma velocidade.")
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)
        row = QHBoxLayout()
        row.setContentsMargins(6, 0, 6, 0)
        row.setSpacing(9)
        row.addWidget(self.play_btn)
        row.addWidget(self.now)
        row.addWidget(self.slider, 1)
        row.addWidget(self.total)
        row.addWidget(QLabel("Velocidade:"))
        row.addWidget(self.speed)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.wave)
        lay.addLayout(row)
        self.play_btn.clicked.connect(self.toggle)
        self.slider.sliderReleased.connect(lambda: self.play(self.slider.value() / 1000))
        self.speed.currentIndexChanged.connect(self._speed_changed)
        self._enable()

    def _enable(self):
        self.play_btn.setEnabled(self.audio is not None)
        self.slider.setEnabled(self.audio is not None)

    @property
    def rate(self) -> float:
        return self.speed.currentData()

    @property
    def duration(self) -> float:
        return len(self.audio) / self.sr if self.audio is not None else 0.0

    def stretch(self, audio: np.ndarray) -> np.ndarray:
        """Aplica a velocidade escolhida sem mudar o tom."""
        if abs(self.rate - 1.0) < 1e-3 or audio is None or not len(audio):
            return audio
        try:
            from pedalboard import time_stretch

            return time_stretch(audio[np.newaxis, :], self.sr, stretch_factor=self.rate)[0].astype(np.float32)
        except Exception:
            return audio

    def set_audio(self, audio, sr: int, label: str = "", autoplay: bool = True):
        self.stop()
        self.source, self.sr = audio, sr
        self.audio = self.stretch(audio)
        self.wave.set_audio(self.audio)
        self.wave.setToolTip(label)
        self.total.setText(clock(self.duration))
        self._enable()
        if autoplay and audio is not None:
            self.play()

    def _speed_changed(self):
        if self.source is None:
            return
        frac, was = (self.pos / self.duration if self.duration else 0.0), self.playing
        self.pause()
        self.audio = self.stretch(self.source)
        self.wave.set_audio(self.audio)
        self.total.setText(clock(self.duration))
        self.pos = frac * self.duration
        if was:
            self.play(frac)

    def toggle(self):
        if self.playing:
            self.pause()
        else:
            self.play(self.pos / self.duration if 0 < self.pos < self.duration else 0.0)

    def play(self, start: float = 0.0):
        if self.audio is None:
            return
        if PlayerBar._active not in (None, self):
            PlayerBar._active.pause()
        PlayerBar._active = self
        offset = int(start * len(self.audio))
        try:
            import sounddevice as sd

            sd.stop()
            sd.play(self.audio[offset:], self.sr)
        except Exception as exc:
            self.wave.setToolTip(f"Não foi possível reproduzir: {exc}")
            return
        self._t0 = time.monotonic() - offset / self.sr
        self.playing = True
        self.play_btn.setText("⏸")
        self._timer.start()

    def _show(self, t: float):
        frac = t / self.duration if self.duration else 0.0
        self.wave.set_pos(frac)
        self.now.setText(clock(t))
        if not self.slider.isSliderDown():
            self.slider.setValue(int(frac * 1000))

    def _tick(self):
        t = time.monotonic() - self._t0
        if t >= self.duration:
            return self.stop()
        self.pos = t
        self._show(t)

    def pause(self):
        if self.playing:
            self.pos = min(self.duration, time.monotonic() - self._t0)
        self._timer.stop()
        self.playing = False
        self.play_btn.setText("▶")
        try:
            import sounddevice as sd

            sd.stop()
        except Exception:
            pass

    def stop(self):
        self.pause()
        self.pos = 0.0
        self._show(0.0)
