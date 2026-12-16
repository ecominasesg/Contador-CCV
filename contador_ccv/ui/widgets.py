"""Linha do tempo, quadro de movimentos e painel de teclas."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QTimer, QRectF, QTime
from PySide6.QtGui import QPainter, QColor, QPen
from PySide6.QtWidgets import (QWidget, QLabel, QGridLayout, QHBoxLayout, QVBoxLayout, QFrame,
                               QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView, QPushButton, QLineEdit)

from ..model import Session, CLASSES, CLASS_LABELS, SLOTS, fmt_hm
from ..keys import KeyProfile
from . import theme


class Timeline(QWidget):
    """Barra fina com os intervalos de 15 min do vídeo. Clique/arraste para navegar."""
    seek = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.session: Session | None = None
        self.pos_ms = 0
        self.setFixedHeight(34)
        self.setCursor(Qt.PointingHandCursor)
        self._counted: set[int] = set()

    def set_state(self, session: Session, pos_ms: int):
        self.session, self.pos_ms = session, pos_ms
        self._counted = {session.interval_start_min(e.t_ms) for e in session.events}
        self.update()

    def set_pos(self, pos_ms: int):
        self.pos_ms = pos_ms
        self.update()

    def _bar(self) -> QRectF:
        return QRectF(0, 2, self.width(), 12)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self.session
        bar = self._bar()
        if not s or s.duration_ms <= 0:
            p.fillRect(bar, QColor(theme.LINE))
            return
        dur = s.duration_ms
        st = s.clock_minutes(0)
        ivs = s.period_intervals()
        p.setFont(theme.mono(11))
        for m in ivs:
            x0 = max((m - st) * 60000 / dur, 0) * bar.width()
            x1 = min((m + 15 - st) * 60000 / dur, 1) * bar.width()
            col = QColor("#2F5D45") if m in self._counted else QColor(theme.LINE)
            p.fillRect(QRectF(x0 + 1, bar.top(), max(x1 - x0 - 2, 1), bar.height()), col)
            p.setPen(QColor(theme.MUTED))
            if x1 - x0 > 30:
                p.drawText(QRectF(x0, bar.bottom() + 3, 60, 14), Qt.AlignLeft, fmt_hm(m))
        x = self.pos_ms / dur * bar.width()
        p.setPen(QPen(QColor(theme.TEXT), 2))
        p.drawLine(int(x), 0, int(x), int(bar.bottom() + 2))

    def _emit(self, x):
        if self.session and self.session.duration_ms > 0:
            frac = min(max(x / max(self.width(), 1), 0), 1)
            self.seek.emit(int(frac * self.session.duration_ms))

    def mousePressEvent(self, e):
        self._emit(e.position().x())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._emit(e.position().x())


class MovementTable(QTableWidget):
    """Todos os movimentos da interseção: linhas = categorias, colunas = movimentos."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mode_total = False
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().setVisible(False)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.NoSelection)
        self.setFocusPolicy(Qt.NoFocus)
        self.setShowGrid(False)
        self.setFixedHeight(5 * 26 + 8)

    def update_from(self, s: Session, profile: KeyProfile, interval_min: int):
        movs = s.movements
        self.setRowCount(5)
        self.setColumnCount(len(movs) + 1)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.setColumnWidth(0, 92)
        for r in range(5):
            self.setRowHeight(r, 26)
        hdr = QTableWidgetItem("Total" if self.mode_total else f"{fmt_hm(interval_min)}–{fmt_hm(interval_min + 15)}")
        hdr.setForeground(QColor(theme.MUTED))
        self.setItem(0, 0, hdr)
        for i, cls in enumerate(CLASSES):
            it = QTableWidgetItem(CLASS_LABELS[cls]); it.setForeground(QColor(theme.MUTED))
            self.setItem(i + 1, 0, it)
        for j, m in enumerate(movs, start=1):
            slot = s.slot_of(m.code)
            if slot:
                txt = f"{slot} · {m.code}"
                it = QTableWidgetItem(txt)
                it.setBackground(QColor(theme.SLOT_COLORS[slot])); it.setForeground(QColor(theme.SLOT_TEXT))
            else:
                it = QTableWidgetItem(m.code + (" ✓" if m.done else ""))
                it.setForeground(QColor(theme.TEXT if m.done else theme.MUTED))
            it.setTextAlignment(Qt.AlignCenter)
            f = theme.mono(12, True); it.setFont(f)
            self.setItem(0, j, it)
            cnt = s.total_counts(m.code) if self.mode_total else s.interval_counts(m.code, interval_min)
            for i, cls in enumerate(CLASSES):
                key = profile.slots.get(slot, ["", "", "", ""])[i] if slot else ""
                n = cnt[cls]
                txt = f"{key}  {n}" if key else (str(n) if (n or m.done or slot) else "–")
                it = QTableWidgetItem(txt)
                it.setTextAlignment(Qt.AlignCenter)
                it.setFont(theme.mono(13))
                it.setForeground(QColor(theme.TEXT if (n or slot) else theme.DIM))
                self.setItem(i + 1, j, it)


class KeyTile(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(42)
        lay = QHBoxLayout(self); lay.setContentsMargins(10, 0, 10, 0)
        self.key = QLabel(); self.key.setFont(theme.mono(16, True))
        self.num = QLabel("0"); self.num.setFont(theme.mono(18, True))
        self.num.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.addWidget(self.key); lay.addStretch(); lay.addWidget(self.num)
        self.set_flash(False, None)

    def set_flash(self, on: bool, color: str | None):
        border = color if (on and color) else theme.BORDER
        bg = "#2A2F38" if on else theme.INSET
        self.setStyleSheet(f"KeyTile {{ background:{bg}; border:1px solid {border}; border-bottom:3px solid {border}; border-radius:8px; }}")


class SlotPanel(QWidget):
    """Linhas A–F: movimento atribuído, tecla e contagem do intervalo atual."""

    def __init__(self, parent=None):
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6); grid.setVerticalSpacing(6)
        grid.setColumnMinimumWidth(0, 86)
        for i, cls in enumerate(CLASSES):
            l = QLabel(CLASS_LABELS[cls]); l.setObjectName("muted")
            grid.addWidget(l, 0, i + 1)
        self.badges, self.names, self.tiles = {}, {}, {}
        for r, s in enumerate(SLOTS, start=1):
            box = QHBoxLayout(); box.setSpacing(6)
            b = QLabel(s); b.setAlignment(Qt.AlignCenter); b.setFixedSize(22, 20)
            n = QLabel("—"); n.setFont(theme.mono(14, True))
            box.addWidget(b); box.addWidget(n); box.addStretch()
            w = QWidget(); w.setLayout(box); box.setContentsMargins(0, 0, 0, 0)
            grid.addWidget(w, r, 0)
            self.badges[s], self.names[s] = b, n
            self.tiles[s] = []
            for i in range(4):
                t = KeyTile(); grid.addWidget(t, r, i + 1); self.tiles[s].append(t)
        for c in range(1, 5):
            grid.setColumnStretch(c, 1)
        self._timers = []

    def update_from(self, s: Session, profile: KeyProfile, interval_min: int):
        for slot in SLOTS:
            code = s.slots.get(slot)
            keys = profile.slots.get(slot, ["", "", "", ""])
            active = bool(code)
            color = theme.SLOT_COLORS[slot]
            self.badges[slot].setStyleSheet(
                f"background:{color if active else theme.LINE}; color:{theme.SLOT_TEXT if active else theme.MUTED};"
                "border-radius:4px; font-weight:700; font-size:12px;")
            self.names[slot].setText(code or "—")
            self.names[slot].setStyleSheet(f"color:{theme.TEXT if active else theme.DIM}")
            cnt = s.interval_counts(code, interval_min) if code else {c: 0 for c in CLASSES}
            for i, t in enumerate(self.tiles[slot]):
                t.key.setText(keys[i] if i < len(keys) and keys[i] else "·")
                t.num.setText(str(cnt[CLASSES[i]]) if code else "")
                t.key.setStyleSheet(f"color:{theme.TEXT if active else theme.DIM}")
                t.setEnabled(active)

    def flash(self, slot: str, idx: int):
        t = self.tiles[slot][idx]
        t.set_flash(True, theme.SLOT_COLORS[slot])
        QTimer.singleShot(160, lambda: t.set_flash(False, None))


class TimeField(QLineEdit):
    """Campo de horário HH:MM:SS que aceita digitar ou colar o horário inteiro por cima
    (o QTimeEdit só deixa editar casa a casa). ↑/↓ mudam a casa onde está o cursor.
    Mesma interface usada do QTimeEdit: time(), setTime(), timeChanged."""
    timeChanged = Signal(QTime)

    def __init__(self, t: QTime | None = None, parent=None):
        super().__init__(parent)
        self.setInputMask("99:99:99;_")
        self.setMaximumWidth(120)
        self._last = QTime(0, 0, 0)
        self.setTime(t or QTime(0, 0, 0))
        self.textEdited.connect(self._edited)
        self.editingFinished.connect(lambda: self.setTime(self._last))

    @staticmethod
    def _parse(txt: str) -> QTime | None:
        d = "".join(ch for ch in txt if ch.isdigit())
        if len(d) != 6:
            return None
        t = QTime(int(d[:2]), int(d[2:4]), int(d[4:]))
        return t if t.isValid() else None

    def time(self) -> QTime:
        return QTime(self._last)

    def setTime(self, t: QTime) -> None:
        if not t.isValid():
            return
        changed = t != self._last
        self._last = QTime(t)
        txt = t.toString("HH:mm:ss")
        if self.text() != txt:
            pos = self.cursorPosition()
            self.setText(txt)
            self.setCursorPosition(pos)
        if changed:
            self.timeChanged.emit(QTime(t))

    def _edited(self, txt: str) -> None:
        t = self._parse(txt)
        if t is not None and t != self._last:
            self._last = t
            self.timeChanged.emit(QTime(t))

    def focusInEvent(self, e):
        super().focusInEvent(e)
        QTimer.singleShot(0, self.selectAll)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Up, Qt.Key_Down):
            step = 1 if e.key() == Qt.Key_Up else -1
            sec = min(self.cursorPosition() // 3, 2)
            secs = [3600, 60, 1][sec] * step
            pos = self.cursorPosition()
            self.setTime(self._last.addSecs(secs))
            self.setCursorPosition(pos)
            return
        super().keyPressEvent(e)
