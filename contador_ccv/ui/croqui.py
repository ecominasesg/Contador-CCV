"""Croqui com etiquetas de movimento arrastáveis e o marcador da câmera.

A figura, as etiquetas e a câmera ficam num "quadro" que pode ser girado,
aproximado e arrastado, para que o croqui fique na mesma posição do vídeo.
As etiquetas e a câmera ficam sempre do mesmo tamanho na tela.
"""
from __future__ import annotations

import math

from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QObject
from PySide6.QtGui import QPixmap, QPainter, QColor, QPen, QBrush, QPainterPath, QPolygonF
from PySide6.QtWidgets import (QGraphicsView, QGraphicsScene, QGraphicsObject, QGraphicsPixmapItem,
                               QGraphicsRectItem, QGraphicsItem, QMenu, QColorDialog, QMessageBox,
                               QWidget, QHBoxLayout, QPushButton, QSlider, QLabel)

from ..model import Session, SLOTS
from . import theme


class _Bus(QObject):
    clicked = Signal(str)
    moved = Signal()


def _text_on(c: QColor) -> QColor:
    lum = 0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF()
    return QColor(theme.SLOT_TEXT) if lum > 0.55 else QColor("#FFFFFF")


class ChipItem(QGraphicsObject):
    """Etiqueta do movimento: fundo escuro, contorno na cor do movimento e, quando há slot,
    um círculo grande na cor do slot com a letra."""

    def __init__(self, view: "CroquiView", code: str, parent: QGraphicsItem):
        super().__init__(parent)
        self.view, self.code = view, code
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)  # tamanho fixo e sempre na horizontal
        self.setCursor(Qt.OpenHandCursor)
        self.setZValue(10)
        self._press = None

    @property
    def k(self) -> float:
        return self.view.session.tag_scale

    def color(self) -> QColor:
        m = self.view.session.movement(self.code)
        if m and m.color:
            return QColor(m.color)
        return theme.approach_color(m.origin if m else 1)

    def text(self) -> str:
        m = self.view.session.movement(self.code)
        return self.code + (" ✓" if (m and m.done) else "")

    def boundingRect(self) -> QRectF:
        k = self.k
        h = 34 * k
        slot = self.view.session.slot_of(self.code)
        w = 20 * k + 10.5 * k * len(self.text()) + (h - 2 if slot else 0)
        return QRectF(-w / 2, -h / 2, w, h)

    def paint(self, p: QPainter, *_):
        k = self.k
        p.setRenderHint(QPainter.Antialiasing)
        r = self.boundingRect().adjusted(2, 2, -2, -2)
        slot = self.view.session.slot_of(self.code)
        col = self.color()
        # contorno grosso na cor do movimento, fundo escuro
        p.setPen(QPen(col, 4 * k))
        p.setBrush(QColor(12, 14, 18, 235))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        tr = QRectF(r)
        if slot:
            d = r.height() - 4 * k
            badge = QRectF(r.left() + 2 * k, r.top() + 2 * k, d, d)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.SLOT_COLORS[slot]))
            p.drawEllipse(badge)
            p.setPen(QColor(theme.SLOT_TEXT))
            p.setFont(theme.mono(int(18 * k), True))
            p.drawText(badge, Qt.AlignCenter, slot)
            tr.setLeft(badge.right())
        p.setPen(QColor("#FFFFFF"))
        p.setFont(theme.mono(int(16 * k), True))
        p.drawText(tr, Qt.AlignCenter, self.text())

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


class RotateHandle(QGraphicsObject):
    """Bolinha na ponta do campo de visão: arraste para girar a câmera."""

    def __init__(self, cam: "CameraItem"):
        super().__init__(cam)
        self.cam = cam
        self.setCursor(Qt.CrossCursor)
        self.setToolTip("Arraste para girar a câmera")
        self.setZValue(1)

    def boundingRect(self) -> QRectF:
        return QRectF(-9, -9, 18, 18)

    def paint(self, p: QPainter, *_):
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(0, 0, 0, 160), 2))
        p.setBrush(QColor(theme.SLOT_COLORS["A"]))
        p.drawEllipse(QPointF(0, 0), 7, 7)

    def mousePressEvent(self, e):
        e.accept()

    def mouseMoveEvent(self, e):
        self.cam.point_to(e.scenePos())

    def mouseReleaseEvent(self, e):
        self.cam.view.bus.moved.emit()


class CameraItem(QGraphicsObject):
    R = 15
    CONE = 85

    def __init__(self, view: "CroquiView", parent: QGraphicsItem):
        super().__init__(parent)
        self.view = view
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
        self.setZValue(5)
        self.setCursor(Qt.SizeAllCursor)
        self.setToolTip("Câmera: arraste para mover; arraste a bolinha amarela (ou role o mouse aqui) para girar")
        self.handle = RotateHandle(self)
        self.sync()

    def screen_angle(self) -> float:
        return self.view.session.camera.angle + self.view.session.croqui_rotation

    def point_to(self, scene_pt: QPointF):
        c = self.view.mapFromScene(self.scenePos())
        t = self.view.mapFromScene(scene_pt)
        screen_angle = math.degrees(math.atan2(t.x() - c.x(), -(t.y() - c.y())))
        self.view.session.camera.angle = (screen_angle - self.view.session.croqui_rotation) % 360
        self.sync()

    def sync(self):
        a = math.radians(self.screen_angle())
        self.prepareGeometryChange()
        self.handle.setPos(self.CONE * math.sin(a), -self.CONE * math.cos(a))
        self.update()

    def boundingRect(self) -> QRectF:
        return QRectF(-self.CONE - 10, -self.CONE - 10, 2 * self.CONE + 20, 2 * self.CONE + 20)

    def shape(self):
        path = QPainterPath()
        path.addEllipse(QPointF(0, 0), self.R + 4, self.R + 4)
        return path

    def paint(self, p: QPainter, *_):
        p.setRenderHint(QPainter.Antialiasing)
        a = math.radians(self.screen_angle())
        pts = [QPointF(0, 0)]
        for da in (-30, 30):
            aa = a + math.radians(da)
            pts.append(QPointF(self.CONE * math.sin(aa), -self.CONE * math.cos(aa)))
        p.setPen(QPen(QColor(255, 255, 255, 140), 1, Qt.DashLine))
        p.setBrush(QColor(255, 255, 255, 55))
        p.drawPolygon(QPolygonF(pts))
        p.setPen(QPen(QColor(0, 0, 0, 120), 3))
        p.setBrush(QColor(theme.TEXT))
        p.drawEllipse(QPointF(0, 0), self.R, self.R)
        p.setPen(QPen(QColor(theme.SLOT_TEXT), 1.8))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(-8, -5, 16, 11), 2, 2)
        p.drawEllipse(QPointF(0, 0.5), 3, 3)

    def turn(self, step: float):
        self.view.session.camera.angle = (self.view.session.camera.angle + step) % 360
        self.sync()
        self.view.bus.moved.emit()

    def wheelEvent(self, e):
        self.turn(15 if e.delta() > 0 else -15)
        e.accept()

    def contextMenuEvent(self, e):
        menu = QMenu()
        for txt, step in (("Girar 45° à esquerda", -45), ("Girar 45° à direita", 45), ("Inverter (180°)", 180)):
            menu.addAction(txt).triggered.connect(lambda _=False, s=step: self.turn(s))
        menu.exec(e.screenPos())

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        self.view.store_positions()


class CroquiView(QGraphicsView):
    """Mostra o croqui (figura do relatório) com as etiquetas por cima."""

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.bus = _Bus()
        self.scene_ = QGraphicsScene(self)
        self.setScene(self.scene_)
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setDragMode(QGraphicsView.ScrollHandDrag)   # arrastar o fundo move a vista
        self.setStyleSheet(f"background:{theme.INSET}; border:0; border-radius:8px;")
        self.setMinimumHeight(260)
        self.board: QGraphicsItem | None = None
        self.chips: dict[str, ChipItem] = {}
        self.camera_item: CameraItem | None = None
        self.board_w, self.board_h = 880.0, 710.0
        self.rebuild()

    # ----- montagem -----
    def set_session(self, session: Session):
        self.session = session
        self.rebuild()

    def scene_size(self) -> tuple[float, float]:
        return self.board_w, self.board_h

    def rebuild(self):
        self.scene_.clear()
        self.chips.clear()
        pm = QPixmap(self.session.croqui_path) if self.session.croqui_path else QPixmap()
        if not pm.isNull():
            if pm.width() > 1600:
                pm = pm.scaledToWidth(1600, Qt.SmoothTransformation)
            self.board = QGraphicsPixmapItem(pm)
            self.board.setTransformationMode(Qt.SmoothTransformation)
            self.board_w, self.board_h = float(pm.width()), float(pm.height())
        else:
            self.board_w, self.board_h = 880.0, 710.0
            self.board = QGraphicsRectItem(0, 0, self.board_w, self.board_h)
            self.board.setPen(QPen(QColor(theme.LINE), 2, Qt.DashLine))
            self.board.setBrush(QBrush(QColor(theme.INSET)))
            t = self.scene_.addSimpleText("Sem croqui.\nClique em “Trocar imagem” para usar a figura do relatório.")
            t.setParentItem(self.board)
            t.setBrush(QColor(theme.MUTED))
            f = t.font(); f.setPixelSize(24); t.setFont(f)
            t.setPos(self.board_w / 2 - t.boundingRect().width() / 2, self.board_h / 2 - 30)
        self.board.setAcceptedMouseButtons(Qt.NoButton)   # cliques no fundo movem a vista
        self.scene_.addItem(self.board)
        self.board.setTransformOriginPoint(self.board_w / 2, self.board_h / 2)
        self.board.setRotation(self.session.croqui_rotation)
        self.camera_item = CameraItem(self, self.board)
        cam = self.session.camera
        self.camera_item.setPos(cam.x * self.board_w, cam.y * self.board_h)
        self.camera_item.setVisible(cam.visible)
        for m in self.session.movements:
            c = ChipItem(self, m.code, self.board)
            c.setPos(m.x * self.board_w, m.y * self.board_h)
            self.chips[m.code] = c
        self._update_scene_rect()
        self.apply_view()

    def _update_scene_rect(self):
        r = self.board.sceneBoundingRect()
        m = max(r.width(), r.height())
        self.scene_.setSceneRect(r.adjusted(-m, -m, m, m))  # folga para arrastar com zoom

    def refresh(self):
        if set(self.chips) != {m.code for m in self.session.movements}:
            self.rebuild()
            return
        for c in self.chips.values():
            c.prepareGeometryChange()
            c.update()
        if self.camera_item:
            self.camera_item.sync()

    # ----- giro / zoom / posição -----
    def set_rotation(self, deg: float):
        self.session.croqui_rotation = ((deg + 180) % 360) - 180
        self.board.setRotation(self.session.croqui_rotation)
        self.camera_item.sync()
        self._update_scene_rect()
        self.apply_view()
        self.bus.moved.emit()

    def apply_view(self):
        """Ajusta à janela e aplica o zoom e o centro gravados na sessão."""
        self.resetTransform()
        r = self.board.sceneBoundingRect()
        if self.viewport().width() > 10 and r.width() > 0:
            k = min(self.viewport().width() / r.width(), self.viewport().height() / r.height())
            k *= max(self.session.croqui_zoom, 0.2)
            self.scale(k, k)
        cx, cy = self.session.croqui_center
        self.centerOn(self.board.mapToScene(QPointF(cx * self.board_w, cy * self.board_h)))

    def set_zoom(self, z: float):
        self._store_center()
        self.session.croqui_zoom = min(max(z, 0.5), 8.0)
        self.apply_view()
        self.bus.moved.emit()

    def set_tag_scale(self, k: float):
        self.session.tag_scale = round(min(max(k, 0.7), 1.9), 2)
        self.refresh()
        self.bus.moved.emit()

    def reset_view(self):
        self.session.croqui_zoom = 1.0
        self.session.croqui_center = [0.5, 0.5]
        self.apply_view()
        self.bus.moved.emit()

    def _store_center(self):
        c = self.mapToScene(self.viewport().rect().center())
        p = self.board.mapFromScene(c)
        self.session.croqui_center = [p.x() / self.board_w, p.y() / self.board_h]

    def wheelEvent(self, e):
        # roda do mouse sobre a câmera gira a câmera; no resto da figura, zoom
        item = self.itemAt(e.position().toPoint())
        if isinstance(item, (CameraItem, RotateHandle)):
            return super().wheelEvent(e)
        f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        z = min(max(self.session.croqui_zoom * f, 0.5), 8.0)
        f = z / self.session.croqui_zoom
        self.session.croqui_zoom = z
        anchor = self.mapToScene(e.position().toPoint())
        self.scale(f, f)
        delta = self.mapToScene(e.position().toPoint()) - anchor
        self.centerOn(self.mapToScene(self.viewport().rect().center()) - delta)
        self._store_center()
        self.bus.moved.emit()

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        self._store_center()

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

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.apply_view()

    # ----- menu da etiqueta -----
    def chip_menu(self, code: str, screen_pos):
        menu = QMenu(self)
        cur = self.session.slot_of(code)
        for s in SLOTS:
            act = menu.addAction(f"Slot {s}")
            act.setCheckable(True)
            act.setChecked(cur == s)
            act.triggered.connect(lambda _=False, s=s: self._assign(s, code))
        menu.addAction("Sem slot").triggered.connect(lambda: self._unassign(code))
        menu.addSeparator()
        menu.addAction("Cor da etiqueta…").triggered.connect(lambda: self._color(code))
        menu.addAction("Voltar à cor padrão").triggered.connect(lambda: self._color(code, reset=True))
        menu.addSeparator()
        m = self.session.movement(code)
        menu.addAction("Desmarcar como contado" if m.done else "Marcar como contado").triggered.connect(
            lambda: self._toggle_done(code))
        menu.addAction("Remover movimento").triggered.connect(lambda: self._remove(code))
        menu.exec(screen_pos)

    def _assign(self, s, code):
        self.session.assign(s, code)
        self.refresh(); self.bus.clicked.emit(code)

    def _unassign(self, code):
        s = self.session.slot_of(code)
        if s:
            self.session.slots[s] = None
        self.refresh(); self.bus.clicked.emit(code)

    def set_color(self, code: str, color: str, whole_approach: bool):
        m = self.session.movement(code)
        targets = [mm for mm in self.session.movements if mm.origin == m.origin] if whole_approach else [m]
        for t in targets:
            t.color = color
        self.refresh(); self.bus.clicked.emit(code)

    def _color(self, code, reset=False):
        m = self.session.movement(code)
        if reset:
            new = ""
        else:
            c = QColorDialog.getColor(self.chips[code].color(), self, f"Cor da etiqueta {code}")
            if not c.isValid():
                return
            new = c.name()
        whole = False
        if sum(1 for mm in self.session.movements if mm.origin == m.origin) > 1:
            r = QMessageBox.question(self, "Cor da etiqueta",
                                     f"Aplicar a todos os movimentos da aproximação {m.origin}?",
                                     QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
            whole = r == QMessageBox.Yes
        self.set_color(code, new, whole)

    def _toggle_done(self, code):
        m = self.session.movement(code)
        m.done = not m.done
        self.refresh(); self.bus.clicked.emit(code)

    def _remove(self, code):
        self.session.remove_movement(code)
        self.rebuild(); self.bus.clicked.emit(code)


class CroquiToolbar(QWidget):
    """Giro da figura (90° e ajuste fino) e zoom."""

    def __init__(self, view: CroquiView, parent=None):
        super().__init__(parent)
        self.view = view
        lay = QHBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(6)

        def btn(txt, tip, fn):
            b = QPushButton(txt); b.setToolTip(tip); b.setFocusPolicy(Qt.NoFocus)
            b.setStyleSheet("padding:3px 8px"); b.clicked.connect(fn); lay.addWidget(b)
            return b
        btn("⟲ 90°", "Girar a figura 90° para a esquerda", lambda: self._rot(-90))
        btn("⟳ 90°", "Girar a figura 90° para a direita", lambda: self._rot(90))
        self.slider = QSlider(Qt.Horizontal); self.slider.setRange(-180, 180); self.slider.setFocusPolicy(Qt.NoFocus)
        self.slider.setToolTip("Giro fino da figura")
        self.slider.valueChanged.connect(self._slide)
        lay.addWidget(self.slider, 1)
        self.deg = QLabel(); self.deg.setObjectName("muted"); self.deg.setMinimumWidth(40); lay.addWidget(self.deg)
        btn("−", "Afastar", lambda: self.view.set_zoom(self.view.session.croqui_zoom / 1.25))
        btn("+", "Aproximar", lambda: self.view.set_zoom(self.view.session.croqui_zoom * 1.25))
        btn("Ajustar", "Mostrar a figura inteira", self.view.reset_view)
        btn("Aa−", "Etiquetas menores", lambda: self.view.set_tag_scale(self.view.session.tag_scale - 0.15))
        btn("Aa+", "Etiquetas maiores", lambda: self.view.set_tag_scale(self.view.session.tag_scale + 0.15))
        self.view.bus.moved.connect(self.sync)
        self.sync()

    def _slide(self, v):
        if v != round(self.view.session.croqui_rotation):
            self.view.set_rotation(v)

    def _rot(self, step):
        self.view.set_rotation(self.view.session.croqui_rotation + step)

    def sync(self):
        r = round(self.view.session.croqui_rotation)
        if self.slider.value() != r:
            self.slider.blockSignals(True); self.slider.setValue(r); self.slider.blockSignals(False)
        self.deg.setText(f"{r}°")
