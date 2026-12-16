"""Teste de fumaça da Montagem guiada: percorre os dois roteiros simulando as ações e tira prints.
    python tests/smoke_tour.py <pasta com .mpg da câmera> <vídeo .mp4> <croqui .png> <pasta dos prints>"""
import os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt, QTime, QDate, QEvent
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication
from contador_ccv.ui.theme import QSS
from contador_ccv.ui.main_window import MainWindow
from contador_ccv.ui.dialogs import SessionDialog
from contador_ccv.model import Session

CAM, VIDEO, CROQUI, OUT = sys.argv[1:5]
OUT = Path(OUT); OUT.mkdir(exist_ok=True)
app = QApplication(sys.argv); app.setStyle("Fusion"); app.setStyleSheet(QSS)
w = MainWindow(); w.resize(1440, 860); w.show()


def wait(ms=400):
    t = time.time()
    while (time.time() - t) * 1000 < ms:
        app.processEvents(); time.sleep(0.01)


def shot(name, widget=None):
    wait(300)
    (widget or w).grab().save(str(OUT / f"{name}.png"))


def step():
    return w._tour.i if getattr(w, "_tour", None) and w._tour.running else None


def expect(i, what):
    wait(400)
    assert step() == i, f"{what}: esperava passo {i}, está em {step()}"
    print("ok", i, what)


# ---------------- Preparar vídeo ----------------
w.start_tour("video"); shot("v01"); expect(0, "abrir")
w.prepare_video(); expect(1, "janela aberta")
p = w._prep; p.resize(1280, 760); shot("v02", p)
p._add(sorted(str(x) for x in Path(CAM).glob("*.mpg"))); expect(2, "arquivos")
shot("v03", p)
w._tour.confirm_clicked(); expect(3, "ordem")
p.player.setPosition(3000); wait(800); expect(4, "pausou na hora")
shot("v05", p)
p.phone.setTime(QTime(6, 8, 0)); p._sync(); expect(5, "relógio")
w._tour.confirm_clicked(); wait(); assert step() == 5 and w._tour.balloon.hint.isVisible(); shot("v06_aviso", p)
p.date.setDate(QDate(2026, 12, 11))
w._tour.confirm_clicked(); expect(6, "período")
p._show_cut(0); p._show_cut(1); expect(7, "corte")
w._tour.confirm_clicked(); wait(); assert step() == 7; shot("v08_aviso", p)
p.point.setText("Teste - Int. 05"); p.folder.setText(str(OUT))
w._tour.confirm_clicked(); expect(8, "vídeo final")
shot("v09", p)
w._tour.skip(); expect(9, "pular geração")
p.gen_done += 1; expect(10, "conferência")
shot("v11", p)
w._tour.confirm_clicked(); wait(); assert step() is None; print("ok fim vídeo")
p.close()

# ---------------- Preparar contagem ----------------
w.start_tour("contagem"); shot("c01"); expect(0, "nova")
d = SessionDialog(None, w); d.show(); expect(1, "janela dados")
shot("c02", d)
w._tour.confirm_clicked(); expect(2, "seguir dados")
shot("c03", d)
s = Session(project="Teste", intersection=5, survey_date="2026-12-11", start_time="06:15:00",
            video_path=VIDEO, croqui_path=CROQUI)
d.session = s; d.close(); w.set_session(s); expect(3, "começar")
wait(1500); shot("c04")
w._tour.confirm_clicked(); expect(4, "croqui ok")
shot("c05")
w.session.camera.angle += 30; expect(5, "câmera")
w.add_movement = w.add_movement  # o diálogo de movimento é interativo; simula direto
w._tour.confirm_clicked(); wait(); assert step() == 5 and w._tour.balloon.hint.isVisible(); print("ok aviso movimentos")
for c in ("1-2", "2-1"):
    w.session.add_movement(c)
for slot, c in zip("AB", ["1-2", "2-1"]):
    w.session.assign(slot, c)
w.croqui.rebuild(); w._refresh_all()
w._tour.confirm_clicked(); expect(6, "movimentos")
shot("c07")
from contador_ccv.ui.dialogs import KeysDialog
k = KeysDialog(w.store, w.session, w); k.show(); wait(); k.close(); expect(7, "teclas")
w.player.play(); wait(800); expect(8, "play")
w.player.pause()
n0 = len(w.session.events)
w.isActiveWindow = lambda: True
for ch in "QQWU":
    for t in (QEvent.KeyPress, QEvent.KeyRelease):
        app.sendEvent(w, QKeyEvent(t, ord(ch), Qt.NoModifier, ch))
    wait(150)
print("eventos de teste:", len(w.session.events) - n0)
shot("c09")
w._tour.confirm_clicked(); expect(9, "teste zerado")
assert len(w.session.events) == n0, "teste não foi apagado"
shot("c10")
w.session.file_path = str(OUT / "teste.ccv"); w.hdr["Salvar"].click(); expect(10, "salvar")
shot("c11")
w._tour.confirm_clicked(); wait(); assert step() is None
print("TUDO OK")
