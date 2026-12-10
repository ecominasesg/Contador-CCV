"""Teste de fumaça: abre a janela com o vídeo e o croqui, conta via teclas simuladas, desfaz, exporta, tira prints."""
import os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt, QTimer, QEvent
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication
from contador_ccv.ui.theme import QSS
from contador_ccv.ui.main_window import MainWindow
from contador_ccv.model import Session
from contador_ccv.export_calc import export_session

VIDEO, CROQUI, CALC, OUT = sys.argv[1:5]
app = QApplication(sys.argv); app.setStyle("Fusion"); app.setStyleSheet(QSS)
w = MainWindow(); w.resize(1440, 900); w.show()
s = Session(project="Teste Radda", intersection=3, survey_date="2026-08-04", start_time="06:00:00",
            video_path=VIDEO, croqui_path=CROQUI)
pos = {"1-3": (.70, .69), "1-4": (.78, .69), "2-4": (.42, .76), "2-1": (.50, .76), "3-1": (.24, .32),
       "3-2": (.33, .32), "4-3": (.60, .26), "4-2": (.68, .26)}
for c, (x, y) in pos.items():
    m = s.add_movement(c); m.x, m.y = x, y
s.movement("3-1").done = True; s.movement("3-2").done = True
for slot, c in zip("ABCDEF", ["1-3", "1-4", "2-4", "2-1", "4-3", "4-2"]):
    s.assign(slot, c)
s.camera.x, s.camera.y, s.camera.angle = .9, .88, -40
w.set_session(s)

def wait(ms):
    t = time.time()
    while (time.time() - t) * 1000 < ms:
        app.processEvents(); time.sleep(0.01)

wait(3000)
print("duração ms:", s.duration_ms, "erro:", w.player.errorString())
w.activateWindow(); w.setFocus()
w.isActiveWindow = lambda: True  # offscreen não ativa janelas
w.player.setPosition(7 * 60 * 1000 + 30000)
wait(800)
def press(text, key=0, mods=Qt.NoModifier):
    ev = QKeyEvent(QEvent.KeyPress, key, mods, text)
    w.eventFilter(w, ev)
for k in "QQQWEUUIASDZJKM":
    press(k.lower())
press("ç")
press(",")
print("eventos:", len(s.events), [ (e.mov, e.cls) for e in s.events[:5] ])
press("", Qt.Key_Z, Qt.ControlModifier)
print("após desfazer:", len(s.events))
w.player.setPosition(65 * 60 * 1000); wait(500)
for k in "qqqqwuuu": press(k)
print("relógio:", w.clock.text(), w.interval_lbl.text())
w._refresh_all(); wait(300)
w.grab().save(OUT + "/tela1.png")
w.player.setPosition(7 * 60 * 1000 + 30000); wait(600); w._refresh_all(); wait(300)
w.grab().save(OUT + "/tela2.png")
s.save(OUT + "/teste.ccv")
s2 = Session.load(OUT + "/teste.ccv"); print("recarregado eventos:", len(s2.events), s2.slots)
print(export_session(s, CALC, OUT + "/calc_teste.xlsx", backup=False))
from contador_ccv.ui.dialogs import KeysDialog
d = KeysDialog(w.store, s, w); d.resize(820, 560); d.show(); wait(300); d.grab().save(OUT + "/teclas.png"); d.close()
