"""Montagem guiada: balões que levam a pessoa passo a passo pelo Preparar vídeo e pela preparação da
contagem. A tela escurece, só o ponto do passo fica aceso (e clicável), e o passo só avança quando a
tarefa é feita — ou pela seta (pular) no canto do balão. O X encerra a montagem.

Os passos ficam em tour_steps.py (textos e condições)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from PySide6.QtCore import Qt, QTimer, QRect, QPoint, QObject, QEvent
from PySide6.QtGui import QPainter, QColor, QPen, QRegion, QPainterPath
from PySide6.QtWidgets import (QWidget, QFrame, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QApplication,
                               QScrollArea, QToolButton)

DIM = QColor(0, 0, 0, 150)
ACCENT = QColor("#FFD84D")


@dataclass
class Step:
    title: str
    text: str
    target: Callable[[], object] | None = None          # widget, lista de widgets ou None
    done: Callable[[], bool] | None = None              # tarefa feita -> avança sozinho
    confirm: str = ""                                    # botão no balão (avança ao clicar)
    check: Callable[[], str] | None = None              # devolve aviso ("" = pode seguir) antes do confirm
    back: Callable[[], bool] | None = None              # voltar um passo (ex.: janela cancelada)
    jump: Callable[[], int] | None = None               # pular adiante n passos (ex.: já fez o próximo)
    on_enter: Callable[[], None] | None = None
    on_leave: Callable[[], None] | None = None
    waiting: str = "A montagem segue quando você fizer isso."
    state: dict = field(default_factory=dict)


def _widgets(t) -> list[QWidget]:
    if t is None:
        return []
    if isinstance(t, QWidget):
        t = [t]
    return [w for w in t if isinstance(w, QWidget) and w.isVisible()]


class Overlay(QWidget):
    """Escurece a janela inteira menos o furo; cliques fora do furo não chegam aos controles."""

    def __init__(self, host: QWidget):
        super().__init__(host)
        self.hole = QRect()
        self.setFocusPolicy(Qt.NoFocus)
        self.setAttribute(Qt.WA_NoSystemBackground)
        host.installEventFilter(self)
        self.setGeometry(host.rect())

    def eventFilter(self, obj, e):
        if obj is self.parent() and e.type() == QEvent.Resize:
            self.setGeometry(self.parent().rect())
            self._mask()
        return False

    def set_hole(self, r: QRect):
        if r != self.hole:
            self.hole = QRect(r)
            self._mask()
            self.update()

    def _mask(self):
        full = QRegion(self.rect())
        if not self.hole.isNull():
            full = full.subtracted(QRegion(self.hole))
        self.setMask(full)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath(); path.addRect(self.rect())
        if not self.hole.isNull():
            hp = QPainterPath(); hp.addRoundedRect(self.hole, 8, 8)
            path = path.subtracted(hp)
        p.fillPath(path, DIM)
        if not self.hole.isNull():
            p.setPen(QPen(ACCENT, 3))
            p.drawRoundedRect(self.hole.adjusted(-2, -2, 2, 2), 9, 9)


class Balloon(QFrame):
    QSS = """
    QFrame#balloon { background:#F5F7FA; border:1px solid #FFD84D; border-radius:12px; }
    QFrame#balloon QLabel { color:#14161A; background:transparent; }
    QLabel#bhead { color:#5B6573; font-size:10px; font-weight:700; letter-spacing:1px; }
    QLabel#btitle { font-size:15px; font-weight:700; }
    QLabel#bwait { color:#5B6573; font-size:11px; font-style:italic; }
    QLabel#bhint { color:#B42318; font-size:12px; }
    QToolButton { color:#14161A; background:transparent; border:1px solid #C9CED6; border-radius:6px;
                  font-size:14px; min-width:24px; min-height:22px; }
    QToolButton:hover { background:#E3E7EC; }
    QPushButton#bconfirm { background:#14161A; color:#F5F7FA; border:0; border-radius:6px;
                           padding:6px 14px; font-weight:600; }
    QPushButton#bconfirm:hover { background:#2A313B; }
    """

    FLAGS = Qt.Tool | Qt.FramelessWindowHint

    def __init__(self, tour: "Tour"):
        # janela própria (e não filha da tela): fica por cima do vídeo, que no Windows é desenhado
        # numa camada nativa que cobre qualquer widget filho colocado sobre ele
        super().__init__(None, self.FLAGS)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.tour = tour
        self.setObjectName("balloon")
        self.setStyleSheet(self.QSS)
        self.setFixedWidth(360)
        v = QVBoxLayout(self); v.setContentsMargins(16, 10, 10, 14); v.setSpacing(6)
        top = QHBoxLayout(); top.setSpacing(4)
        self.head = QLabel(); self.head.setObjectName("bhead"); self.head.setWordWrap(True); top.addWidget(self.head, 1)
        self.skip = QToolButton(); self.skip.setText("→"); self.skip.setToolTip("Pular este passo")
        self.close_ = QToolButton(); self.close_.setText("✕"); self.close_.setToolTip("Encerrar a montagem guiada")
        for b in (self.skip, self.close_):
            b.setFocusPolicy(Qt.NoFocus); b.setCursor(Qt.PointingHandCursor); top.addWidget(b)
        self.skip.clicked.connect(tour.skip)
        self.close_.clicked.connect(tour.stop)
        v.addLayout(top)
        inner = QVBoxLayout(); inner.setContentsMargins(0, 0, 6, 0); inner.setSpacing(6)
        self.title = QLabel(); self.title.setObjectName("btitle"); self.title.setWordWrap(True); inner.addWidget(self.title)
        self.text = QLabel(); self.text.setWordWrap(True); self.text.setTextFormat(Qt.RichText); inner.addWidget(self.text)
        self.hint = QLabel(); self.hint.setObjectName("bhint"); self.hint.setWordWrap(True); inner.addWidget(self.hint)
        row = QHBoxLayout()
        self.wait = QLabel(); self.wait.setObjectName("bwait"); self.wait.setWordWrap(True); row.addWidget(self.wait, 1)
        self.confirm = QPushButton(); self.confirm.setObjectName("bconfirm"); self.confirm.setFocusPolicy(Qt.NoFocus)
        self.confirm.setCursor(Qt.PointingHandCursor)
        self.confirm.clicked.connect(tour.confirm_clicked)
        row.addStretch()
        row.addWidget(self.confirm)
        inner.addLayout(row)
        v.addLayout(inner)

    def show_step(self, head: str, step: Step):
        self.head.setText(head.upper())
        self.title.setText(step.title)
        self.text.setText(step.text)
        self.hint.setText(""); self.hint.hide()
        self.confirm.setVisible(bool(step.confirm)); self.confirm.setText(step.confirm)
        self.wait.setText("" if step.confirm else step.waiting)
        self.wait.setVisible(not step.confirm)
        self._fit()

    def show_hint(self, txt: str):
        self.hint.setText(txt); self.hint.setVisible(bool(txt)); self._fit()

    def _fit(self):
        """Altura certa para o texto quebrado em linhas (adjustSize corta o fim do texto)."""
        lay = self.layout()
        lay.invalidate(); lay.activate()
        self.setFixedHeight(max(lay.totalHeightForWidth(self.width()), lay.totalMinimumSize().height()))


class Tour(QObject):
    def __init__(self, name: str, steps: list[Step], main: QWidget):
        super().__init__(main)
        self.name, self.steps, self.main = name, steps, main
        self.i = -1
        self.overlays: dict[int, Overlay] = {}
        self.balloon = Balloon(self)
        self.timer = QTimer(self); self.timer.setInterval(150); self.timer.timeout.connect(self._tick)
        self.host: QWidget | None = None
        self.running = False
        self.on_stop: Callable[[], None] | None = None

    # ---------------- ciclo ----------------
    def start(self):
        self.running = True
        self._go(0)
        self.timer.start()

    def stop(self):
        if not self.running:
            return
        self._leave()
        self.running = False
        self.timer.stop()
        for o in self.overlays.values():
            try:
                o.hide(); o.deleteLater()
            except RuntimeError:
                pass
        self.overlays.clear()
        try:
            self.balloon.hide(); self.balloon.setParent(None); self.balloon.deleteLater()
        except RuntimeError:
            pass
        if self.on_stop:
            try:
                self.on_stop()
            except Exception:
                pass
        self.deleteLater()

    def _leave(self):
        if 0 <= self.i < len(self.steps):
            st = self.steps[self.i]
            if st.on_leave:
                try:
                    st.on_leave()
                except Exception:
                    pass

    def _go(self, i: int):
        self._leave()
        if i >= len(self.steps):
            self.stop(); return
        self.i = max(i, 0)
        st = self.steps[self.i]
        st.state.clear()
        if st.on_enter:
            st.on_enter()
        self.balloon.show_step(f"{self.name} · passo {self.i + 1} de {len(self.steps)}", st)
        for w in _widgets(self._target(st)):
            self._reveal(w)
        self._tick()

    def skip(self):
        self._go(self.i + 1)

    def confirm_clicked(self):
        st = self.steps[self.i]
        if st.check:
            msg = st.check()
            if msg:
                self.balloon.show_hint(msg); self._place(); return
        self._go(self.i + 1)

    # ---------------- a cada 150 ms ----------------
    @staticmethod
    def _target(st: Step):
        try:
            return st.target() if st.target else None
        except Exception:
            return None

    def _tick(self):
        if not self.running:
            return
        st = self.steps[self.i]
        try:
            if st.jump:
                n = st.jump()
                if n:
                    self._go(self.i + n); return
            if st.back and st.back():
                self._go(self.i - 1); return
            if st.done and st.done():
                self._go(self.i + 1); return
        except Exception:
            pass
        ws = _widgets(self._target(st))
        host = ws[0].window() if ws else (QApplication.activeModalWidget() or QApplication.activeWindow() or self.main)
        if host is self.balloon or not isinstance(host, QWidget) or not host.isVisible():
            host = self.main
        self._set_host(host)
        hole = QRect()
        for w in ws:
            if w.window() is host:
                r = QRect(w.mapTo(host, QPoint(0, 0)), w.size())
                hole = r if hole.isNull() else hole.united(r)
        if not hole.isNull():
            hole = hole.adjusted(-6, -6, 6, 6).intersected(host.rect())
        ov = self._overlay(host)
        ov.set_hole(hole)
        if hole.isNull():      # nada para destacar (janela ainda abrindo, passo final): não bloqueia nada
            ov.hide()
        else:
            ov.raise_(); ov.show()
        self.balloon.raise_()
        self._place(hole)

    def _set_host(self, host: QWidget):
        if host is self.host:
            return
        for k, o in list(self.overlays.items()):
            try:
                if o.parent() is not host:
                    o.hide()
            except RuntimeError:
                self.overlays.pop(k, None)
        self.host = host
        self.balloon.setParent(host, Balloon.FLAGS)   # continua janela, mas presa à janela do passo
        self.balloon.show()

    def _overlay(self, host: QWidget) -> Overlay:
        o = self.overlays.get(id(host))
        try:
            if o is None or o.parent() is not host:
                raise RuntimeError
        except RuntimeError:
            o = Overlay(host)
            self.overlays[id(host)] = o
            host.destroyed.connect(lambda _=None, k=id(host): self.overlays.pop(k, None))
        return o

    def _place(self, hole: QRect | None = None):
        host = self.host
        if host is None:
            return
        if hole is None:
            hole = self._overlay(host).hole
        b = self.balloon
        bw, bh, m = b.width(), b.height(), 14
        R = host.rect()
        if hole.isNull():
            x, y = R.center().x() - bw // 2, R.center().y() - bh // 2
        else:
            cands = [
                (hole.right() + m, hole.top()),                       # à direita
                (hole.left() - m - bw, hole.top()),                   # à esquerda
                (hole.left(), hole.bottom() + m),                     # abaixo
                (hole.left(), hole.top() - m - bh),                   # acima
            ]
            x, y = cands[0]
            for cx, cy in cands:
                if cx >= 0 and cx + bw <= R.width() and cy + bh <= R.height() + 40 and cy >= -40:
                    x, y = cx, cy
                    break
            else:
                x, y = R.right() - bw - m, R.bottom() - bh - m   # canto, por cima do escuro
        x = max(m, min(x, R.width() - bw - m))
        y = max(m, min(y, R.height() - bh - m))
        b.move(host.mapToGlobal(QPoint(x, y)))

    @staticmethod
    def _reveal(w: QWidget):
        p = w.parentWidget()
        while p is not None:
            if isinstance(p, QScrollArea):
                p.ensureWidgetVisible(w, 20, 20)
                return
            p = p.parentWidget()
