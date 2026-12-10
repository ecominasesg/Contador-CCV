import os, sys, time, math
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt, QPointF, QPoint
from PySide6.QtWidgets import QApplication
from contador_ccv.ui.theme import QSS
from contador_ccv.ui.main_window import MainWindow
from contador_ccv.model import Session
from PySide6.QtTest import QTest

CROQUI, OUT = sys.argv[1:3]
app = QApplication(sys.argv); app.setStyle("Fusion"); app.setStyleSheet(QSS)
w = MainWindow(); w.resize(1440, 900); w.show()
s = Session(project="Teste", intersection=3, survey_date="2026-08-04", croqui_path=CROQUI)
for c, (x, y) in {"1-3": (.49, .70), "1-4": (.53, .55), "2-4": (.33, .76), "2-1": (.42, .80),
                  "3-1": (.27, .30), "3-2": (.22, .45), "4-3": (.41, .28), "4-2": (.30, .58)}.items():
    m = s.add_movement(c); m.x, m.y = x, y
for slot, c in zip("ABCD", ["1-3", "1-4", "3-1", "3-2"]): s.assign(slot, c)
s.camera.x, s.camera.y = .15, .85
w.set_session(s)
def wait(ms):
    t = time.time()
    while (time.time() - t) * 1000 < ms: app.processEvents(); time.sleep(0.01)
wait(300)
cv = w.croqui
# cores pela aproximação, iguais ao croqui (vermelho, azul, laranja, magenta)
for code, col in [("1-3", "#e00000"), ("2-4", "#0000ff"), ("3-1", "#ff6a00"), ("4-3", "#cc00cc")]:
    cv.set_color(code, col, whole_approach=True)
print("cores:", {m.code: m.color for m in s.movements})
# girar a figura 90° e ajuste fino
w.croqui_bar._rot(90); w.croqui_bar.slider.setValue(75); wait(100)
print("giro da figura:", s.croqui_rotation)
# girar a câmera arrastando a bolinha: aponta para o centro da figura
cam = cv.camera_item
target = cv.board.mapToScene(QPointF(cv.board_w / 2, cv.board_h / 2))
cam.point_to(target); wait(50)
print("ângulo câmera (relativo à figura):", round(s.camera.angle, 1))
# roda do mouse sobre a câmera
before = s.camera.angle
vp = cv.mapFromScene(cam.scenePos())
ev_pos = QPointF(vp)
from PySide6.QtGui import QWheelEvent
we = QWheelEvent(ev_pos, cv.viewport().mapToGlobal(vp).toPointF(), QPoint(), QPoint(0, 120), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
QApplication.sendEvent(cv.viewport(), we); wait(50)
print("roda sobre a câmera:", round(before, 1), "->", round(s.camera.angle, 1))
# zoom
cv.set_zoom(1.6); wait(100)
w._refresh_all(); wait(200)
w.grab().save(OUT + "/croqui_girado.png")
s.save(OUT + "/t.ccv"); s2 = Session.load(OUT + "/t.ccv")
print("recarregado:", s2.croqui_rotation, round(s2.croqui_zoom, 2), [round(v, 2) for v in s2.croqui_center], s2.movement("2-1").color)
w2 = MainWindow(); w2.resize(1440, 900); w2.show(); w2.set_session(s2); wait(300)
print("chips na mesma posição:", all(abs(w2.croqui.chips[c].pos().x() - cv.chips[c].pos().x()) < 0.5 for c in cv.chips))
w2.dirty = False; w.dirty = False
