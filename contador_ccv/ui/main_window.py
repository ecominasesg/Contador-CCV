from __future__ import annotations

import sys
import tempfile
import threading
import time
from pathlib import Path, PureWindowsPath

from PySide6.QtCore import Qt, QUrl, QTimer, QEvent, Signal, QObject
from PySide6.QtGui import QKeySequence, QDesktopServices, QAction
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QFileDialog, QMessageBox, QInputDialog, QApplication, QLineEdit, QAbstractSpinBox,
                               QComboBox, QPlainTextEdit, QButtonGroup, QSizePolicy, QStatusBar,
                               QProgressDialog, QMenu)

from .. import __version__, APP_NAME, updater
from ..model import find_moved, Session, Event, CLASSES, CLASS_LABELS, fmt_hm, normalize_code
from ..keys import ProfileStore, config_dir
from ..export_calc import export_session, new_workbook, ExportError
from ..export_log import export_log
from datetime import datetime
from . import theme
from .croqui import CroquiView, CroquiToolbar
from .widgets import Timeline, MovementTable, SlotPanel
from .dialogs import SessionDialog, KeysDialog, IMAGE_FILTER, VIDEO_FILTER

SPEEDS = [0.25, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0, 10.0, 12.0]
SESSION_FILTER = "Contagem CCV (*.ccv);;Todos os arquivos (*)"


class _Signals(QObject):
    update_found = Signal(dict)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1440, 900)
        self.store = ProfileStore()
        self.session = Session()
        self.dirty = False
        self.last_interval = None
        self.sig = _Signals()
        self.sig.update_found.connect(self._show_update)

        # ---------- player ----------
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self); self.audio.setMuted(True)
        self.player.setAudioOutput(self.audio)
        self.video = QVideoWidget()
        self.video.setStyleSheet("background:#000")
        self.video.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.player.setVideoOutput(self.video)
        self.player.positionChanged.connect(self._on_position)
        self.player.durationChanged.connect(self._on_duration)
        self.player.mediaStatusChanged.connect(self._on_media_status)
        self._resume_ms = 0
        self._saved_pos = -1
        self.redo_stack: list = []
        self.player.playbackStateChanged.connect(self._on_state)
        self.player.errorOccurred.connect(lambda *_: self.status.showMessage("Erro no vídeo: " + self.player.errorString()))

        self._build_ui()
        QApplication.instance().installEventFilter(self)

        self.autosave = QTimer(self); self.autosave.setInterval(20000)
        self.autosave.timeout.connect(self._autosave); self.autosave.start()
        threading.Thread(target=lambda: (lambda i: i and self.sig.update_found.emit(i))(updater.check()), daemon=True).start()
        self._refresh_all()
        QTimer.singleShot(1500, self._whats_new)

    # ======================================================================
    # interface
    # ======================================================================
    def _build_ui(self):
        root = QWidget(); root.setObjectName("root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)

        # cabeçalho
        header = QWidget(); header.setObjectName("header"); header.setFixedHeight(52)
        h = QHBoxLayout(header); h.setContentsMargins(20, 0, 20, 0); h.setSpacing(10)
        tb = QVBoxLayout(); tb.setContentsMargins(0, 4, 0, 4); tb.setSpacing(0)
        t = QLabel(APP_NAME); t.setStyleSheet("font-weight:700; font-size:16px"); tb.addWidget(t)
        ver = QPushButton(f"versão {__version__}  ·  novidades"); ver.setFlat(True); ver.setCursor(Qt.PointingHandCursor)
        ver.setFocusPolicy(Qt.NoFocus); ver.setToolTip("Histórico de versões e alterações")
        ver.setStyleSheet(f"QPushButton {{ font-size:11px; color:{theme.MUTED}; border:0; padding:0; text-align:left; }}"
                          f"QPushButton:hover {{ color:{theme.TEXT}; text-decoration: underline; background:transparent; }}")
        ver.clicked.connect(lambda: self.show_changelog())
        tb.addWidget(ver); h.addLayout(tb)
        self.info = QLabel(); self.info.setObjectName("muted"); h.addWidget(self.info, 1)
        self.update_btn = QPushButton(); self.update_btn.setObjectName("update"); self.update_btn.hide(); h.addWidget(self.update_btn)
        self.hdr: dict[str, QPushButton] = {}
        guide = QPushButton("Montagem guiada"); guide.setFocusPolicy(Qt.NoFocus)
        gm = QMenu(guide)
        gm.addAction("Preparar vídeo", lambda: self.start_tour("video"))
        gm.addAction("Preparar contagem", lambda: self.start_tour("contagem"))
        guide.setMenu(gm); h.addWidget(guide); self.hdr["Montagem guiada"] = guide
        self.tour_close = QPushButton("✕ Encerrar montagem"); self.tour_close.setFocusPolicy(Qt.NoFocus)
        self.tour_close.setToolTip("Sai da montagem guiada em qualquer passo")
        self.tour_close.setStyleSheet("QPushButton { border-color:#FFD84D; color:#FFD84D; }")
        self.tour_close.clicked.connect(self.stop_tour); self.tour_close.hide(); h.addWidget(self.tour_close)
        for txt, fn in (("Preparar vídeo", self.prepare_video), ("Nova", self.new_session), ("Abrir", self.open_session), ("Salvar", self.save_session),
                        ("Dados", self.edit_session), ("Log de auditoria", self.export_audit)):
            b = QPushButton(txt); b.clicked.connect(lambda _=False, f=fn: f()); b.setFocusPolicy(Qt.NoFocus); h.addWidget(b)
            self.hdr[txt] = b
        exp = QPushButton("Exportar Calc. CCV"); exp.setObjectName("primary"); exp.clicked.connect(self.export)
        exp.setFocusPolicy(Qt.NoFocus); h.addWidget(exp); self.hdr["Exportar Calc. CCV"] = exp
        v.addWidget(header)

        body = QHBoxLayout(); body.setContentsMargins(0, 0, 0, 0); body.setSpacing(0)
        v.addLayout(body, 1)

        # coluna do vídeo (2/3)
        left = QWidget(); lv = QVBoxLayout(left); lv.setContentsMargins(0, 0, 0, 0); lv.setSpacing(0)
        lv.addWidget(self.video, 1)

        ctrl = QWidget(); self.ctrl_bar = ctrl; ctrl.setFixedHeight(64); ctrl.setStyleSheet(f"border-bottom:1px solid {theme.LINE}")
        c = QHBoxLayout(ctrl); c.setContentsMargins(20, 0, 20, 0); c.setSpacing(10)
        b = QPushButton("−10 s"); b.clicked.connect(lambda: self.skip(-10000)); b.setFocusPolicy(Qt.NoFocus); c.addWidget(b)
        self.play_btn = QPushButton("▶"); self.play_btn.setObjectName("play"); self.play_btn.setFixedSize(44, 44)
        self.play_btn.clicked.connect(self.toggle_play); self.play_btn.setFocusPolicy(Qt.NoFocus); c.addWidget(self.play_btn)
        b = QPushButton("+10 s"); b.clicked.connect(lambda: self.skip(10000)); b.setFocusPolicy(Qt.NoFocus); c.addWidget(b)
        self.speed_group = QButtonGroup(self)
        sp = QHBoxLayout(); sp.setSpacing(2)
        for r in SPEEDS:
            sb = QPushButton(f"{r:g}×".replace(".", ",")); sb.setCheckable(True); sb.setFocusPolicy(Qt.NoFocus)
            sb.setStyleSheet("padding:4px 8px"); self.speed_group.addButton(sb); sp.addWidget(sb)
            sb.clicked.connect(lambda _=False, r=r: self.set_speed(r))
            if r == 1.0:
                sb.setChecked(True)
        c.addLayout(sp)
        c.addSpacing(12)
        self.clock = QLabel("--:--:--"); self.clock.setFont(theme.mono(22, True)); c.addWidget(self.clock)
        self.interval_lbl = QLabel(); self.interval_lbl.setObjectName("muted"); c.addWidget(self.interval_lbl)
        c.addStretch()
        right_info = QVBoxLayout(); right_info.setSpacing(2)
        self.pos_lbl = QLabel(); self.pos_lbl.setFont(theme.mono(13)); self.pos_lbl.setAlignment(Qt.AlignRight)
        self.last_lbl = QLabel(); self.last_lbl.setObjectName("muted"); self.last_lbl.setAlignment(Qt.AlignRight)
        right_info.addWidget(self.pos_lbl); right_info.addWidget(self.last_lbl)
        c.addLayout(right_info)
        lv.addWidget(ctrl)

        tl = QWidget(); tlv = QVBoxLayout(tl); tlv.setContentsMargins(20, 10, 20, 6)
        self.timeline = Timeline(); self.timeline.seek.connect(self.player.setPosition)
        tlv.addWidget(self.timeline)
        lv.addWidget(tl)

        tb = QWidget(); tbv = QVBoxLayout(tb); tbv.setContentsMargins(20, 4, 20, 14); tbv.setSpacing(6)
        row = QHBoxLayout()
        s = QLabel("MOVIMENTOS DA INTERSEÇÃO"); s.setObjectName("section"); row.addWidget(s)
        hint = QLabel("✓ contado em passada anterior"); hint.setObjectName("muted"); row.addWidget(hint)
        row.addStretch()
        self.mode_btn = QPushButton("Mostrar total"); self.mode_btn.setCheckable(True); self.mode_btn.setFocusPolicy(Qt.NoFocus)
        self.mode_btn.toggled.connect(self._toggle_mode); row.addWidget(self.mode_btn)
        tbv.addLayout(row)
        self.table = MovementTable(); tbv.addWidget(self.table)
        lv.addWidget(tb)
        body.addWidget(left, 2)

        # painel direito (1/3)
        panel = QWidget(); panel.setObjectName("panel")
        panel.setStyleSheet(f"QWidget#panel {{ background:{theme.PANEL}; border-left:1px solid {theme.LINE}; }}")
        pv = QVBoxLayout(panel); pv.setContentsMargins(20, 16, 20, 16); pv.setSpacing(10)
        row = QHBoxLayout()
        s = QLabel("MAPA DE MOVIMENTOS · CROQUI"); s.setObjectName("section"); row.addWidget(s); row.addStretch()
        b = QPushButton("+ Movimento"); b.clicked.connect(self.add_movement); b.setFocusPolicy(Qt.NoFocus); row.addWidget(b)
        self.add_mov_btn = b
        b = QPushButton("Trocar vídeo"); b.clicked.connect(self.change_video); b.setFocusPolicy(Qt.NoFocus); row.addWidget(b)
        b.setToolTip("Troca só o vídeo (e a hora do 1º quadro), sem mexer nos outros dados da interseção")
        self.video_btn = b
        b = QPushButton("Trocar imagem"); b.clicked.connect(self.change_croqui); b.setFocusPolicy(Qt.NoFocus); row.addWidget(b)
        self.croqui_img_btn = b
        pv.addLayout(row)
        self.croqui = CroquiView(self.session)
        self.croqui.bus.clicked.connect(lambda _c: self._changed(refresh=True))
        self.croqui.bus.moved.connect(lambda: self._changed(refresh=False))
        self.croqui_bar = CroquiToolbar(self.croqui)
        pv.addWidget(self.croqui_bar)
        pv.addWidget(self.croqui, 1)
        tip = QLabel("Etiquetas: arraste até a origem; clique para escolher slot ou cor. Câmera: puxe a bolinha "
                     "amarela para girar. Figura: roda do mouse aproxima; arrastar o fundo move.")
        tip.setWordWrap(True); tip.setObjectName("muted"); pv.addWidget(tip)
        row = QHBoxLayout()
        s = QLabel("TECLAS · INTERVALO ATUAL"); s.setObjectName("section"); row.addWidget(s); row.addStretch()
        b = QPushButton("Configurar teclas"); b.clicked.connect(self.configure_keys); b.setFocusPolicy(Qt.NoFocus); row.addWidget(b)
        self.keys_btn = b
        pv.addLayout(row)
        self.slots_panel = SlotPanel(); pv.addWidget(self.slots_panel)
        body.addWidget(panel, 1)

        self.status = QStatusBar(); self.setStatusBar(self.status)

    # ======================================================================
    # sessão
    # ======================================================================
    def set_session(self, s: Session):
        self.session = s
        self.croqui.set_session(s)
        self.croqui_bar.sync()
        self.dirty = False
        self._resume_ms = s.last_position_ms
        self._saved_pos = s.last_position_ms
        self.redo_stack = []
        self.set_speed(1.0)
        self._show_last()
        if s.video_path and Path(s.video_path).exists():
            self.player.setSource(QUrl.fromLocalFile(s.video_path))
            self.player.pause()
        elif s.video_path:
            self._locate_video(s)
        self._refresh_all()

    def _locate_video(self, s: Session):
        name = Path(PureWindowsPath(s.video_path).name).name
        r = QMessageBox.question(self, "Vídeo não encontrado",
                                 f"Não encontrei o vídeo “{name}” neste computador.\n\nQuer indicar onde ele está?",
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if r != QMessageBox.Yes:
            return
        p, _ = QFileDialog.getOpenFileName(self, f"Onde está {name}?",
                                           str(Path(s.file_path).parent) if s.file_path else "", VIDEO_FILTER)
        if not p:
            return
        s.video_path = p
        # croqui e planilha: procura também a partir da pasta do vídeo
        for k in ("croqui_path", "calc_path"):
            cur = getattr(s, k)
            if cur and not Path(cur).exists():
                found = find_moved(cur, Path(p).parent)
                if found:
                    setattr(s, k, found)
        self.player.setSource(QUrl.fromLocalFile(p))
        self.player.pause()
        self.croqui.rebuild()
        self.dirty = True

    def show_changelog(self, since: str | None = None):
        from PySide6.QtWidgets import QDialog, QTextBrowser, QDialogButtonBox
        from .. import changelog
        d = QDialog(self)
        d.setWindowTitle("Novidades do Contador CCV" if since else "Histórico de versões")
        d.resize(620, 560)
        v = QVBoxLayout(d)
        head = QLabel(f"Versão instalada: <b>{__version__}</b>" +
                      ("  ·  o que mudou desde a sua versão anterior" if since else ""))
        v.addWidget(head)
        tb = QTextBrowser(); tb.setOpenExternalLinks(True)
        tb.setStyleSheet(f"QTextBrowser {{ background:{theme.INSET}; border:1px solid {theme.BORDER}; "
                         f"border-radius:8px; padding:8px; }}")
        tb.setHtml(changelog.html(since) or changelog.html())
        v.addWidget(tb, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.button(QDialogButtonBox.Close).setText("Fechar")
        if since:
            all_btn = bb.addButton("Ver histórico completo", QDialogButtonBox.ActionRole)
            all_btn.clicked.connect(lambda: tb.setHtml(changelog.html()))
        bb.rejected.connect(d.reject); bb.accepted.connect(d.accept)
        v.addWidget(bb)
        d.exec()

    def _whats_new(self):
        """Mostra as novidades uma vez depois de cada atualização."""
        from PySide6.QtCore import QSettings
        st = QSettings("Ecominas", "ContadorCCV")
        last = st.value("ultima_versao_vista", "")
        st.setValue("ultima_versao_vista", __version__)
        if last and last != __version__:
            self.show_changelog(since=last)

    def start_tour(self, which: str):
        from .tour import Tour
        from . import tour_steps
        old = getattr(self, "_tour", None)
        if old is not None:
            try:
                old.stop()
            except RuntimeError:
                pass
        name, steps = (("Preparar vídeo", tour_steps.video_steps(self)) if which == "video"
                       else ("Preparar contagem", tour_steps.counting_steps(self)))
        self._tour = Tour(name, steps, self)
        self._tour.on_stop = lambda: self.tour_close.hide()
        self.tour_close.show()
        self._tour.start()

    def stop_tour(self):
        t = getattr(self, "_tour", None)
        if t is not None:
            try:
                t.stop()
            except RuntimeError:
                pass
        self._tour = None
        self.tour_close.hide()

    def prepare_video(self):
        from .prep_dialog import PrepDialog
        self._prep = PrepDialog(self)
        self._prep.start_counting.connect(self.new_session_from_video)
        self._prep.show()

    def new_session_from_video(self, video: str, start: str, day: str):
        if not self._confirm_discard():
            return
        h = int(start[:2])
        s = Session(video_path=video, start_time=start, survey_date=day,
                    period="Manhã" if h < 12 else ("Tarde" if 12 <= h < 20 else "Outro"))
        d = SessionDialog(s, self)
        d.setWindowTitle("Nova contagem")
        if d.exec():
            self.set_session(d.session)
            self.dirty = True
            self.save_session(ask=True)

    def new_session(self):
        if not self._confirm_discard():
            return
        d = SessionDialog(None, self)
        if d.exec():
            s = d.session
            self.set_session(s)
            self.dirty = True
            self.save_session(ask=True)

    def edit_session(self):
        old_video = self.session.video_path
        d = SessionDialog(self.session, self)
        if d.exec():
            if self.session.video_path != old_video:
                self.player.setSource(QUrl.fromLocalFile(self.session.video_path))
            self.croqui.rebuild()
            self._changed()

    def open_session(self):
        if not self._confirm_discard():
            return
        p, _ = QFileDialog.getOpenFileName(self, "Abrir contagem", "", SESSION_FILTER)
        if p:
            try:
                self.set_session(Session.load(p))
            except Exception as e:
                QMessageBox.critical(self, "Erro", f"Não consegui abrir o arquivo:\n{e}")

    def save_session(self, ask: bool = False) -> bool:
        path = self.session.file_path
        if ask or not path:
            base = self.session.video_path and str(Path(self.session.video_path).with_suffix(".ccv")) or ""
            path, _ = QFileDialog.getSaveFileName(self, "Salvar contagem", path or base, SESSION_FILTER)
            if not path:
                return False
        self._capture_state()
        self.session.save(path)
        self.dirty = False
        self._saved_pos = self.session.last_position_ms
        self.status.showMessage(f"Contagem salva em {path} (vídeo parado em {_hms(self.session.last_position_ms)})", 5000)
        self._refresh_info()
        return True

    def _capture_state(self):
        """Guarda na sessão a posição e a velocidade atuais do vídeo."""
        if self.player.duration() > 0:
            self.session.last_position_ms = int(self.player.position())
            self.session.playback_rate = float(self.player.playbackRate())

    def _autosave(self):
        moved = self.player.duration() > 0 and abs(int(self.player.position()) - self._saved_pos) > 1000
        if not self.dirty and not moved:
            return
        try:
            self._capture_state()
            self._saved_pos = self.session.last_position_ms
            if self.session.file_path:
                self.session.save(self.session.file_path)
            else:
                p = config_dir() / "autosave.ccv"
                self.session.save(p); self.session.file_path = ""
            self.dirty = False
        except Exception as e:
            self.status.showMessage(f"Falha no salvamento automático: {e}")

    def _confirm_discard(self) -> bool:
        if not self.dirty or not self.session.events:
            return True
        r = QMessageBox.question(self, "Contagem não salva", "Salvar a contagem atual antes?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save_session()
        return r == QMessageBox.Discard

    def closeEvent(self, e):
        if self._confirm_discard():
            # grava onde o vídeo parou, mesmo sem contagens novas
            if self.session.file_path and Path(self.session.file_path).exists():
                try:
                    self._capture_state()
                    self.session.save(self.session.file_path)
                except Exception:
                    pass
            e.accept()
        else:
            e.ignore()

    # ======================================================================
    # croqui / movimentos / teclas
    # ======================================================================
    def change_video(self):
        from .dialogs import ChangeVideoDialog
        was_playing = self.player.playbackState() == QMediaPlayer.PlayingState
        self.player.pause()
        d = ChangeVideoDialog(self.session, self)
        if not d.exec():
            if was_playing:
                self.player.play()
            return
        s = self.session
        old_start = s.start_dt()
        old_name = Path(s.video_path).name if s.video_path else ""
        for e in list(s.events) + list(s.undone):      # registros antigos: guarda de qual vídeo vieram
            if not e.video:
                e.video, e.video_ms = old_name, e.t_ms
        old_clock = s.clock_at(int(self.player.position())) if self.player.duration() > 0 else None
        s.video_path = d.video
        s.start_time = d.start
        if d.keep_clock:
            # mantém cada registro na mesma hora real (o tempo no vídeo novo muda junto com a hora inicial)
            delta = int((old_start - s.start_dt()).total_seconds() * 1000)
            for e in list(s.events) + list(s.undone):
                e.t_ms += delta
        # volta ao mesmo horário real em que estava, se ele existir no vídeo novo
        resume = int((old_clock - s.start_dt()).total_seconds() * 1000) if old_clock else 0
        self._resume_ms = max(resume, 0)
        s.last_position_ms = self._resume_ms
        s.duration_ms = 0
        self.player.setSource(QUrl.fromLocalFile(s.video_path))
        self.player.pause()
        self._changed()
        self.status.showMessage(f"Vídeo trocado: {Path(s.video_path).name}, 1º quadro às {s.start_time}.", 8000)

    def change_croqui(self):
        p, _ = QFileDialog.getOpenFileName(self, "Croqui da interseção", "", IMAGE_FILTER)
        if p:
            self.session.croqui_path = p
            self.croqui.rebuild(); self._changed()

    def add_movement(self):
        t, ok = QInputDialog.getText(self, "Novo movimento", "Movimento (origem-destino), ex.: 2-4\nVários: separe por vírgula")
        if not ok:
            return
        try:
            for part in t.split(","):
                if part.strip():
                    self.session.add_movement(normalize_code(part))
        except ValueError as e:
            QMessageBox.warning(self, "Movimento inválido", str(e)); return
        self.croqui.rebuild(); self._changed()

    def configure_keys(self):
        was_playing = self.player.playbackState() == QMediaPlayer.PlayingState
        self.player.pause()
        KeysDialog(self.store, self.session, self).exec()
        self._refresh_all()
        if was_playing:
            self.player.play()

    # ======================================================================
    # vídeo
    # ======================================================================
    def toggle_play(self):
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def skip(self, ms: int):
        self.player.setPosition(max(0, min(self.player.position() + ms, max(self.player.duration(), 0))))

    def set_speed(self, r: float):
        self.player.setPlaybackRate(r)
        for b in self.speed_group.buttons():
            b.setChecked(b.text() == f"{r:g}×".replace(".", ","))

    def change_speed(self, step: int):
        cur = self.player.playbackRate()
        i = min(range(len(SPEEDS)), key=lambda k: abs(SPEEDS[k] - cur))
        self.set_speed(SPEEDS[max(0, min(len(SPEEDS) - 1, i + step))])

    def _on_state(self, st):
        self.play_btn.setText("❚❚" if st == QMediaPlayer.PlayingState else "▶")

    def _on_media_status(self, st):
        if st in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia) and self._resume_ms > 0:
            ms, self._resume_ms = self._resume_ms, 0
            self.player.setPosition(ms)
            self.set_speed(1.0)
            self.status.showMessage(
                f"Retomando de onde parou: {self.session.clock_at(ms):%H:%M:%S} (vídeo {_hms(ms)})", 8000)

    def _on_duration(self, d):
        if d > 0:
            self.session.duration_ms = int(d)
            self._refresh_all()

    def _on_position(self, pos):
        s = self.session
        self.clock.setText(s.clock_at(pos).strftime("%H:%M:%S"))
        iv = s.interval_start_min(pos)
        self.interval_lbl.setText(f"intervalo {fmt_hm(iv)}–{fmt_hm(iv + 15)}")
        self.pos_lbl.setText(f"vídeo {_hms(pos)} / {_hms(self.player.duration())}")
        self.timeline.set_pos(pos)
        if iv != self.last_interval:
            self.last_interval = iv
            self._refresh_counts()

    # ======================================================================
    # contagem
    # ======================================================================
    def eventFilter(self, obj, ev):
        if ev.type() != QEvent.KeyPress or not self.isActiveWindow():
            return False
        if QApplication.activeModalWidget() is not None:
            return False
        fw = QApplication.focusWidget()
        if isinstance(fw, (QLineEdit, QAbstractSpinBox, QComboBox, QPlainTextEdit)):
            return False
        if ev.isAutoRepeat():
            return True
        seq = QKeySequence(ev.keyCombination()).toString().upper()
        ctrl = {k: v.upper() for k, v in self.store.profile.controls.items()}
        actions = {"play_pause": self.toggle_play, "back": lambda: self.skip(-10000),
                   "forward": lambda: self.skip(10000), "slower": lambda: self.change_speed(-1),
                   "faster": lambda: self.change_speed(1), "undo": self.undo, "redo": self.redo}
        for k, fn in actions.items():
            if seq and seq == ctrl.get(k):
                fn(); return True
        if ev.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
            return False
        text = ev.text().upper()
        if not text.strip():
            return False
        hit = self.store.profile.lookup(text)
        if not hit:
            return False
        slot, cls = hit
        code = self.session.slots.get(slot)
        if not code:
            self.status.showMessage(f"Slot {slot} sem movimento. Clique num movimento do croqui para atribuir.", 4000)
            return True
        if self.session.duration_ms <= 0:
            self.status.showMessage("Abra o vídeo antes de contar.", 4000)
            return True
        pos = int(self.player.position())
        self.session.events.append(Event(pos, code, cls, slot=slot, key=text,
                                         video=Path(self.session.video_path).name, video_ms=pos,
                                         registered_at=datetime.now().isoformat(timespec="seconds"),
                                         counter=self.session.counter_name or self.store.current))
        self.redo_stack.clear()   # registro novo: não há mais o que refazer
        self.slots_panel.flash(slot, CLASSES.index(cls))
        self._show_last()
        self.dirty = True
        self._refresh_counts()
        return True

    def _show_last(self):
        if not self.session.events:
            self.last_lbl.setText("")
            return
        e = self.session.events[-1]
        slot = e.slot or self.session.slot_of(e.mov) or ""
        self.last_lbl.setText(f"Último: {self.session.clock_at(e.t_ms):%H:%M:%S} · {slot} {e.mov} · "
                              f"{CLASS_LABELS[e.cls]} — Ctrl+Z desfaz · Ctrl+Y refaz")

    def undo(self):
        if not self.session.events:
            return
        e = self.session.events.pop()
        e.undone_at = datetime.now().isoformat(timespec="seconds")
        self.session.undone.append(e)
        self.redo_stack.append(e)
        slot = e.slot or self.session.slot_of(e.mov) or ""
        self.last_lbl.setText(f"Desfeito: {self.session.clock_at(e.t_ms):%H:%M:%S} · {slot} {e.mov} · {CLASS_LABELS[e.cls]}")
        self.dirty = True
        self._refresh_counts()

    def redo(self):
        if not self.redo_stack:
            self.status.showMessage("Nada para refazer.", 3000)
            return
        e = self.redo_stack.pop()
        if e in self.session.undone:
            self.session.undone.remove(e)   # o desfazer foi anulado
        e.undone_at = ""
        self.session.events.append(e)
        self._show_last()
        self.last_lbl.setText(self.last_lbl.text().replace("Último:", "Refeito:"))
        self.dirty = True
        self._refresh_counts()

    # ======================================================================
    # exportação
    # ======================================================================
    def export_audit(self):
        if not self.session.events and not self.session.undone:
            QMessageBox.information(self, "Log de auditoria", "Ainda não há registros nesta sessão."); return
        base = Path(self.session.file_path or self.session.video_path or "contagem")
        default = str(base.with_name(base.stem + " - log de contagem.xlsx"))
        path, _ = QFileDialog.getSaveFileName(self, "Salvar log de auditoria", default, "Planilha Excel (*.xlsx)")
        if not path:
            return
        try:
            n = export_log(self.session, path)
        except PermissionError:
            QMessageBox.warning(self, "Arquivo aberto", "Não consegui gravar. Feche o arquivo no Excel e tente de novo."); return
        except Exception as e:
            QMessageBox.critical(self, "Erro", repr(e)); return
        box = QMessageBox(self)
        box.setWindowTitle("Log de auditoria")
        box.setText(f"{n['registros']} registros e {n['desfeitos']} desfeitos gravados.")
        box.setInformativeText(path)
        open_btn = box.addButton("Abrir", QMessageBox.ActionRole)
        box.addButton("OK", QMessageBox.AcceptRole)
        box.exec()
        if box.clickedButton() is open_btn:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def export(self):
        if not self.session.counted_movements():
            QMessageBox.information(self, "Nada para exportar", "Ainda não há contagens nesta sessão."); return
        target = self.session.calc_path if self.session.calc_path and Path(self.session.calc_path).exists() else ""
        if target:
            box = QMessageBox(self)
            box.setWindowTitle("Exportar para o Calc. CCV")
            box.setText(f"Gravar as contagens na planilha\n{Path(target).name}?")
            box.setInformativeText("A planilha é atualizada no próprio arquivo, com as abas novas incluídas.")
            same = box.addButton("Gravar", QMessageBox.AcceptRole)
            other = box.addButton("Escolher outra planilha…", QMessageBox.ActionRole)
            box.addButton("Cancelar", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is other:
                target = ""
            elif box.clickedButton() is not same:
                return
        new_file = False
        start_dir = str(Path(self.session.video_path).parent) if self.session.video_path else ""
        if not target:
            box = QMessageBox(self)
            box.setWindowTitle("Exportar para o Calc. CCV")
            box.setText("Este projeto já tem planilha Calc. CCV?")
            box.setInformativeText("Se ainda não tiver, o programa cria uma nova a partir do modelo da Ecominas, "
                                   "com as capas a completar.")
            pick = box.addButton("Escolher planilha existente…", QMessageBox.AcceptRole)
            create = box.addButton("Criar planilha nova…", QMessageBox.ActionRole)
            box.addButton("Cancelar", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is pick:
                target, _ = QFileDialog.getOpenFileName(
                    self, "Escolha a planilha Calc. CCV do projeto (as abas serão gravadas nela)",
                    start_dir, "Planilha Excel (*.xlsx)")
            elif box.clickedButton() is create:
                base = (self.session.project or "Projeto").strip()
                for ch in '\\/:*?"<>|':
                    base = base.replace(ch, " ")
                target, _ = QFileDialog.getSaveFileName(
                    self, "Salvar a planilha Calc. CCV nova", str(Path(start_dir) / f"{base} - Calc. CCV.xlsx"),
                    "Planilha Excel (*.xlsx)")
                if target and not target.lower().endswith(".xlsx"):
                    target += ".xlsx"
                new_file = bool(target)
            if not target:
                return
        try:
            if new_file:
                res = new_workbook(self.session, target)
            else:
                res = export_session(self.session, target, target, backup=True)
        except PermissionError:
            QMessageBox.warning(self, "Planilha aberta", "Não consegui gravar. Feche a planilha no Excel e tente de novo."); return
        except ExportError as e:
            QMessageBox.warning(self, "Exportação", str(e)); return
        except Exception as e:
            QMessageBox.critical(self, "Erro na exportação", repr(e)); return
        self.session.calc_path = target
        self.dirty = True
        msg = []
        if res["criadas"]:
            msg.append("Abas criadas: " + ", ".join(res["criadas"]))
        if res["atualizadas"]:
            msg.append("Abas atualizadas: " + ", ".join(res["atualizadas"]))
        if res.get("capa") or new_file:
            msg.append("Complete as capas no Excel: os campos marcados “(preencher)” "
                       + ("na CAPA e " if new_file else "") + f"na aba {res.get('capa') or 'da interseção'}"
                       + " (endereço, fotos e croqui da interseção).")
        if res["fora_da_planilha"]:
            msg.append("Intervalos fora de 06:00–22:00 (não gravados): " + ", ".join(res["fora_da_planilha"]))
        box = QMessageBox(self)
        box.setWindowTitle("Exportação concluída")
        box.setText("\n\n".join(msg))
        box.setInformativeText(f"Planilha: {target}")
        open_btn = box.addButton("Abrir planilha", QMessageBox.ActionRole)
        box.addButton("OK", QMessageBox.AcceptRole)
        box.exec()
        if box.clickedButton() is open_btn:
            QDesktopServices.openUrl(QUrl.fromLocalFile(target))

    # ======================================================================
    # atualização da tela
    # ======================================================================
    def _changed(self, refresh: bool = True):
        self.dirty = True
        if refresh:
            self._refresh_all()

    def _current_interval(self) -> int:
        return self.session.interval_start_min(int(self.player.position()))

    def _refresh_counts(self):
        iv = self._current_interval()
        self.table.mode_total = self.mode_btn.isChecked()
        self.table.update_from(self.session, self.store.profile, iv)
        self.slots_panel.update_from(self.session, self.store.profile, iv)
        self.timeline.set_state(self.session, int(self.player.position()))

    def _refresh_info(self):
        s = self.session
        name = Path(s.file_path).name if s.file_path else "não salva"
        video = Path(s.video_path).name if s.video_path else "sem vídeo"
        self.info.setText(f"{s.project or '[Projeto]'} · Interseção {s.intersection:02d} · {s.period} · "
                          f"início {s.start_time} · {video} · {name}")

    def _refresh_all(self):
        self._refresh_info()
        self.croqui.refresh()
        self._refresh_counts()
        self._on_position(int(self.player.position()))

    def _toggle_mode(self, on):
        self.mode_btn.setText("Mostrar intervalo" if on else "Mostrar total")
        self._refresh_counts()

    def _show_update(self, info: dict):
        self.update_info = info
        self.update_btn.setText(f"Atualizar para {info.get('versao')}")
        self.update_btn.setToolTip("Baixa e instala a nova versão; o programa fecha e abre de novo sozinho")
        self.update_btn.show()
        try:
            self.update_btn.clicked.disconnect()
        except (RuntimeError, TypeError):
            pass
        self.update_btn.clicked.connect(self._apply_update)

    def _download_qt(self, url: str, dest: Path, dlg) -> str:
        """Baixa pelo Qt (usa o proxy e os certificados do Windows). Retorna "" se deu certo."""
        from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest, QNetworkReply
        nam = QNetworkAccessManager(self)
        req = QNetworkRequest(QUrl(url))
        req.setAttribute(QNetworkRequest.RedirectPolicyAttribute, QNetworkRequest.NoLessSafeRedirectPolicy)
        req.setRawHeader(b"User-Agent", b"ContadorCCV")
        req.setTransferTimeout(60000)
        tmp = dest.with_suffix(dest.suffix + ".part")
        try:
            fh = open(tmp, "wb")
        except OSError as e:
            return f"não consegui gravar em {tmp}: {e}"
        reply = nam.get(req)
        reply.readyRead.connect(lambda: fh.write(bytes(reply.readAll())))
        reply.downloadProgress.connect(lambda d, t: dlg.setValue(min(int(d * 100 / t), 99) if t > 0 else 0))
        while not reply.isFinished():
            QApplication.processEvents()
            if dlg.wasCanceled():
                reply.abort(); fh.close(); tmp.unlink(missing_ok=True)
                return "cancelado"
            time.sleep(0.02)
        fh.write(bytes(reply.readAll())); fh.close()
        code = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
        if reply.error() != QNetworkReply.NoError or (code and int(code) >= 400):
            msg = f"{reply.errorString()} (HTTP {code})"
            tmp.unlink(missing_ok=True)
            return msg
        if tmp.stat().st_size < 1_000_000:
            tmp.unlink(missing_ok=True)
            return "arquivo baixado incompleto"
        tmp.replace(dest)
        return ""

    def _apply_update(self):
        info = self.update_info
        url = info.get("url", "")
        if sys.platform != "win32" or not url.lower().endswith(".exe"):
            QDesktopServices.openUrl(QUrl(url)); return
        # salva a contagem antes de fechar
        if self.session.events or self.dirty:
            if self.session.file_path:
                self._capture_state(); self.session.save(self.session.file_path); self.dirty = False
            elif not self.save_session():
                return
        was_playing = self.player.playbackState() == QMediaPlayer.PlayingState
        self.player.pause()
        dlg = QProgressDialog(f"Baixando a versão {info.get('versao')}…", "Cancelar", 0, 100, self)
        dlg.setWindowTitle("Atualização"); dlg.setWindowModality(Qt.WindowModal); dlg.setMinimumDuration(0)
        dlg.setValue(0)
        dest = Path(tempfile.gettempdir()) / Path(QUrl(url).path()).name
        err = self._download_qt(url, dest, dlg)
        if err == "cancelado":
            return
        if err:
            # segunda tentativa, por outro caminho de rede
            updater.log(f"Qt falhou ({err}); tentando urllib")
            state = {"done": False, "err": None, "pct": 0}

            def work():
                try:
                    updater.download(url, dest, lambda d, t: state.__setitem__("pct", int(d * 100 / t) if t else 0),
                                     timeout=60)
                except Exception as e:
                    state["err"] = e
                state["done"] = True
            threading.Thread(target=work, daemon=True).start()
            while not state["done"]:
                QApplication.processEvents(); dlg.setValue(min(state["pct"], 99))
                if dlg.wasCanceled():
                    return
                time.sleep(0.05)
            err = f"{err} / {state['err']}" if state["err"] else ""
        dlg.close()
        if err:
            updater.log(f"Falha no download de {url}: {err}")
            page = info.get("pagina") or "https://github.com/ecominasesg/Contador-CCV/releases/latest"
            QMessageBox.warning(self, "Atualização",
                                f"Não consegui baixar a atualização automaticamente.\n\nDetalhe: {err}\n\n"
                                "A página da versão vai abrir no navegador. Baixe o instalador e, se o navegador "
                                "bloquear, abra Downloads → ••• → Manter → Mostrar mais → Manter mesmo assim.\n\n"
                                f"O detalhe do erro ficou salvo em {updater.log_path()}.")
            QDesktopServices.openUrl(QUrl(page))
            if was_playing:
                self.player.play()
            return
        QMessageBox.information(self, "Atualização",
                                "O programa vai fechar, instalar a nova versão e abrir de novo em alguns segundos.")
        updater.run_installer(dest)
        self.dirty = False
        QApplication.quit()


def _hms(ms: int) -> str:
    ms = max(int(ms), 0) // 1000
    return f"{ms // 3600:02d}:{ms % 3600 // 60:02d}:{ms % 60:02d}"
