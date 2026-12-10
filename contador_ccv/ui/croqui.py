"""Croqui com botões de movimento arrastáveis e o marcador da câmera."""
from __future__ import annotations

import math

from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QObject
from PySide6.QtGui import QPixmap, QPainter, QColor, QPen, QBrush, QPainterPath, QPolygonF
from PySide6.QtWidgets import (QGraphicsView, QGraphicsScene, QGraphicsObject, QGraphicsPixmapItem,
                               QGraphicsSimpleTextItem, QMenu)

from ..model import Session, SLOTS
from . import theme


class _Bus(QObject):
    clicked = Signal(str)
    moved = Signal()


class ChipItem(QGraphicsObject):
    H = 24

    def __init__(self, view: "CroquiView", code: str):
        super().__init__()
        self.view, self.code = view, code
        self.setFlag(QGraphicsObject.ItemIsMovable, True)
        self.setFlag(QGraphicsObject.ItemSendsGeometryChanges, True)
        self.setFlag(QGraphicsObject.ItemIgnoresTransformations, True)  # tamanho fixo na tela
        self.setCursor(Qt.OpenHandCursor)
        self.setZValue(10)
        self._press = None

    def label(self) -> str:
        s = self.view.session.slot_of(self.code)
        m = self.view.session.movement(self.code)
        txt = f"{s} {self.code}" if s else self.code
        if m and m.done and not s:
            txt += " ✓"
        return txt

    def width(self) -> float:
        return 14 + 8.2 * len(self.label())

    def boundingRect(self) -> QRectF:
        w = self.width()
        return QRectF(-w / 2, -self.H / 2, w, self.H)

    def paint(self, p: QPainter, *_):
        s = self.view.session.slot_of(self.code)
        m = self.view.session.movement(self.code)
        r = self.boundingRect()
        p.setRenderHint(QPainter.Antialiasing)
        ring = theme.approach_color(m.origin if m else 1)
        if s:
            fill = QColor(theme.SLOT_COLORS[s]); txt = QColor(theme.SLOT_TEXT); ring = fill
        else:
            fill = QColor(15, 18, 22, 235); txt = QColor(theme.TEXT)
        if m and m.done and not s:
            p.setOpacity(0.7)
        p.setPen(QPen(ring, 2))
        p.setBrush(fill)
        p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 11, 11)
        p.setPen(txt)
        p.setFont(theme.mono(12, True))
        p.drawText(r, Qt.AlignCenter, self.label())

    def mousePressEvent(self, e):
        self._press = e.scenePos()
        self.setCursor(Qt.ClosedHandCursor)
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        self.setCursor(Qt.OpenHandCursor)
        if self._press is not None and (e.scenePos() - self._press).manhattanLength() < 4:
            self.view.chip_menu(self.code, e.screenPos())
        else:
            self.view.store_positions()
        self._press = None


class CameraItem(QGraphicsObject):
    R = 15

    def __init__(self, view: "CroquiView"):
        super().__init__()
        self.view = view
        self.setFlag(QGraphicsObject.ItemIsMovable, True)
        self.setFlag(QGraphicsObject.ItemIgnoresTransformations, True)
        self.setZValue(5)
        self.setCursor(Qt.SizeAllCursor)
        self.setToolTip("Câmera: arraste para mover; role a roda do mouse (ou Alt + arrastar) para girar")
        self._rot_drag = False

    def boundingRect(self) -> QRectF:
        return QRectF(-90, -90, 180, 180)

    def shape(self):
        path = QPainterPath()
        path.addEllipse(QPointF(0, 0), self.R + 4, self.R + 4)
        return path

    def paint(self, p: QPainter, *_):
        p.setRenderHint(QPainter.Antialiasing)
        a = math.radians(self.view.session.camera.angle)
        # campo de visão: cone de 60° com 85 px
        pts = [QPointF(0, 0)]
        for da in (-30, 30):
            aa = a + math.radians(da)
            pts.append(QPointF(85 * math.sin(aa), -85 * math.cos(aa)))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 50))
        p.drawPolygon(QPolygonF(pts))
        p.setPen(QPen(QColor(0, 0, 0, 120), 3))
        p.setBrush(QColor(theme.TEXT))
        p.drawEllipse(QPointF(0, 0), self.R, self.R)
        # ícone simples de câmera
        p.setPen(QPen(QColor(theme.SLOT_TEXT), 1.8))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(-8, -5, 16, 11), 2, 2)
        p.drawEllipse(QPointF(0, 0.5), 3, 3)

    def wheelEvent(self, e):
        self.view.session.camera.angle = (self.view.session.camera.angle + (15 if e.delta() > 0 else -15)) % 360
        self.update()
        self.view.bus.moved.emit()

    def mousePressEvent(self, e):
        self._rot_drag = bool(e.modifiers() & Qt.AltModifier)
        if not self._rot_drag:
            super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._rot_drag:
            d = e.scenePos() - self.scenePos()
            self.view.session.camera.angle = math.degrees(math.atan2(d.x(), -d.y()))
            self.update()
        else:
            super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        self._rot_drag = False
        self.view.store_positions()


class CroquiView(QGraphicsView):
    """Mostra o croqui (imagem do relatório) com botões de movimento por cima."""

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.bus = _Bus()
        self.scene_ = QGraphicsScene(self)
        self.setScene(self.scene_)
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet(f"background:{theme.INSET}; border:0; border-radius:8px;")
        self.setMinimumHeight(260)
        self.pix_item: QGraphicsPixmapItem | None = None
        self.placeholder: QGraphicsSimpleTextItem | None = None
        self.chips: dict[str, ChipItem] = {}
        self.camera_item: CameraItem | None = None
        self.rebuild()

    # ----- montagem -----
    def set_session(self, session: Session):
        self.session = session
        self.rebuild()

    def scene_size(self) -> tuple[float, float]:
        if self.pix_item:
            r = self.pix_item.boundingRect()
            return r.width(), r.height()
        return 880.0, 710.0

    def rebuild(self):
        self.scene_.clear()
        self.chips.clear()
        self.pix_item = None
        pm = QPixmap(self.session.croqui_path) if self.session.croqui_path else QPixmap()
        if not pm.isNull():
            if pm.width() > 1400:
                pm = pm.scaledToWidth(1400, Qt.SmoothTransformation)
            self.pix_item = self.scene_.addPixmap(pm)
        w, h = self.scene_size()
        self.scene_.setSceneRect(0, 0, w, h)
        if self.pix_item is None:
            self.scene_.addRect(0, 0, w, h, QPen(Qt.NoPen), QBrush(QColor(theme.INSET)))
            t = self.scene_.addSimpleText("Sem croqui.\nClique em “Trocar imagem” para usar a figura do relatório.")
            t.setBrush(QColor(theme.MUTED))
            f = t.font(); f.setPixelSize(22); t.setFont(f)
            t.setPos(w / 2 - t.boundingRect().width() / 2, h / 2 - 30)
        self.camera_item = CameraItem(self)
        self.scene_.addItem(self.camera_item)
        cam = self.session.camera
        self.camera_item.setPos(cam.x * w, cam.y * h)
        self.camera_item.setVisible(cam.visible)
        for m in self.session.movements:
            c = ChipItem(self, m.code)
            self.scene_.addItem(c)
            c.setPos(m.x * w, m.y * h)
            self.chips[m.code] = c
        self.fit()

    def refresh(self):
        # rótulos e cores mudam com slots / contados
        known = set(self.chips)
        codes = {m.code for m in self.session.movements}
        if known != codes:
            self.rebuild()
            return
        for c in self.chips.values():
            c.prepareGeometryChange()
            c.update()

    def store_positions(self):
        w, h = self.scene_size()
        for code, c in self.chips.items():
            m = self.session.movement(code)
            if m:
                m.x = min(max(c.pos().x() / w, 0), 1)
                m.y = min(max(c.pos().y() / h, 0), 1)
        if self.camera_item:
            self.session.camera.x = self.camera_item.pos().x() / w
            self.session.camera.y = self.camera_item.pos().y() / h
        self.bus.moved.emit()

    def fit(self):
        self.fitInView(self.scene_.sceneRect(), Qt.KeepAspectRatio)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit()

    def heightForWidth(self, w: int) -> int:
        sw, sh = self.scene_size()
        return int(w * sh / sw)

    # ----- menu do movimento -----
    def chip_menu(self, code: str, screen_pos):
        menu = QMenu(self)
        cur = self.session.slot_of(code)
        for s in SLOTS:
            act = menu.addAction(f"Slot {s}")
            act.setCheckable(True)
            act.setChecked(cur == s)
            act.triggered.connect(lambda _=False, s=s: self._assign(s, code))
        act = menu.addAction("Sem slot")
        act.triggered.connect(lambda: self._unassign(code))
        menu.addSeparator()
        m = self.session.movement(code)
        act = menu.addAction("Desmarcar como contado" if m.done else "Marcar como contado")
        act.triggered.connect(lambda: self._toggle_done(code))
        act = menu.addAction("Remover movimento")
        act.triggered.connect(lambda: self._remove(code))
        menu.exec(screen_pos)

    def _assign(self, s, code):
        self.session.assign(s, code)
        self.refresh(); self.bus.clicked.emit(code)

    def _unassign(self, code):
        s = self.session.slot_of(code)
        if s:
            self.session.slots[s] = None
        self.refresh(); self.bus.clicked.emit(code)

    def _toggle_done(self, code):
        m = self.session.movement(code)
        m.done = not m.done
        self.refresh(); self.bus.clicked.emit(code)

    def _remove(self, code):
        self.session.remove_movement(code)
        self.rebuild(); self.bus.clicked.emit(code)
