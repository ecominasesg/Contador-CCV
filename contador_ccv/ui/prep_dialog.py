"""Janela "Preparar vídeo": arquivos da câmera -> período exato de contagem, comprimido."""
from __future__ import annotations

import time
from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, QTime, QDate, QProcess, QSettings, Signal
from PySide6.QtGui import QDesktopServices, QColor
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QVBoxLayout, QGridLayout, QLabel, QPushButton, QListWidget,
                               QListWidgetItem, QFileDialog, QTimeEdit, QDateEdit, QLineEdit, QComboBox,
                               QCheckBox, QProgressBar, QSlider, QMessageBox, QWidget, QApplication, QFrame,
                               QScrollArea)

from .. import __version__
from ..video_prep import (SourceFile, PrepPlan, probe, natural_key, build_command, parse_progress, hms,
                          check_output, describe_check,
                          QUALITY, ffmpeg_path)
from . import theme
from .widgets import TimeField

CAMERA_FILTER = "Vídeos da câmera (*.mpg *.mpeg *.mts *.m2ts *.mp4 *.mov *.avi *.vob *.ts *.mod *.tod);;Todos os arquivos (*)"


def _sec(t: QTime) -> int:
    return t.hour() * 3600 + t.minute() * 60 + t.second()


def _qt(s: float) -> QTime:
    s = int(round(s)) % 86400
    return QTime(s // 3600, s % 3600 // 60, s % 60)


def _mmss(ms: int) -> str:
    s = max(int(ms), 0) // 1000
    return f"{s // 3600:d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def _section(title: str) -> QLabel:
    l = QLabel(title); l.setObjectName("section")
    return l


class PrepDialog(QDialog):
    """Ao terminar, `result_video` e `result_start` ficam preenchidos."""
    start_counting = Signal(str, str, str)   # vídeo, hora de início, data

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Preparar vídeo da filmagem")
        self.resize(1280, 780)
        scr = QApplication.primaryScreen()
        if scr:  # não passar da tela (notebook)
            av = scr.availableGeometry(); self.resize(min(1280, av.width() - 40), min(780, av.height() - 60))
        self.settings = QSettings("Ecominas", "ContadorCCV")
        self.plan = PrepPlan()
        self.proc: QProcess | None = None
        self.out_path = ""
        self.cur = -1
        self.synced = False
        # para a montagem guiada
        self.sync_count = 0
        self.seen_cut: set[int] = set()
        self.gen_done = 0

        root = QHBoxLayout(self)
        # ---------------- pré-visualização ----------------
        left = QVBoxLayout()
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self); self.audio.setMuted(True); self.player.setAudioOutput(self.audio)
        self.video = QVideoWidget(); self.video.setMinimumSize(640, 400); self.video.setStyleSheet("background:#000")
        self.player.setVideoOutput(self.video)
        left.addWidget(self.video, 1)
        self.slider = QSlider(Qt.Horizontal); self.slider.setFocusPolicy(Qt.NoFocus)
        self.slider.sliderMoved.connect(lambda v: self.player.setPosition(v))
        left.addWidget(self.slider)
        ctrl = QHBoxLayout()
        for txt, ms in (("−10 s", -10000), ("−1 s", -1000), ("−1 quadro", -33)):
            b = QPushButton(txt); b.setFocusPolicy(Qt.NoFocus); b.clicked.connect(lambda _=False, m=ms: self._step(m)); ctrl.addWidget(b)
        self.play_btn = QPushButton("▶"); self.play_btn.setFocusPolicy(Qt.NoFocus); self.play_btn.clicked.connect(self._toggle)
        ctrl.addWidget(self.play_btn)
        for txt, ms in (("+1 quadro", 33), ("+1 s", 1000), ("+10 s", 10000)):
            b = QPushButton(txt); b.setFocusPolicy(Qt.NoFocus); b.clicked.connect(lambda _=False, m=ms: self._step(m)); ctrl.addWidget(b)
        speed = QComboBox(); speed.addItems(["1×", "4×", "16×"]); speed.setFocusPolicy(Qt.NoFocus)
        speed.currentTextChanged.connect(lambda t: self.player.setPlaybackRate(float(t[:-1])))
        ctrl.addWidget(speed)
        left.addLayout(ctrl)
        self.pos_lbl = QLabel(); self.pos_lbl.setFont(theme.mono(14, True)); left.addWidget(self.pos_lbl)
        self.player.positionChanged.connect(self._on_pos)
        self.player.durationChanged.connect(lambda d: self.slider.setRange(0, int(d)))
        self.player.playbackStateChanged.connect(
            lambda st: self.play_btn.setText("❚❚" if st == QMediaPlayer.PlayingState else "▶"))
        self.preview_box = QWidget(); self.preview_box.setLayout(left); left.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.preview_box, 3)

        # ---------------- passos ----------------
        panel = QWidget(); panel.setObjectName("panel"); panel.setMinimumWidth(430)
        pv = QVBoxLayout(panel); pv.setSpacing(8)

        pv.addWidget(_section("1 · ARQUIVOS DA CÂMERA (NA ORDEM)"))
        self.listw = QListWidget(); self.listw.setMinimumHeight(70); self.listw.setMaximumHeight(112)  # ~4 linhas, com rolagem
        self.listw.currentRowChanged.connect(self._open_file)
        pv.addWidget(self.listw)
        row = QHBoxLayout()
        for txt, fn in (("Adicionar arquivos…", self._add_files), ("Adicionar pasta…", self._add_folder),
                        ("↑", lambda: self._move(-1)), ("↓", lambda: self._move(1)), ("Remover", self._remove)):
            b = QPushButton(txt); b.clicked.connect(fn); b.setFocusPolicy(Qt.NoFocus); row.addWidget(b)
        self.files_btns = self._box(row); pv.addWidget(self.files_btns)
        self.total_lbl = QLabel(); self.total_lbl.setObjectName("muted"); pv.addWidget(self.total_lbl)

        pv.addWidget(_section("2 · ACERTAR O RELÓGIO PELA HORA FILMADA"))
        tip = QLabel("Pare no quadro em que a hora filmada (celular ou relógio) aparece e digite a hora mostrada."); tip.setWordWrap(True)
        tip.setObjectName("muted"); pv.addWidget(tip)
        row = QHBoxLayout()
        self.phone = TimeField(QTime(5, 45, 0))
        row.addWidget(QLabel("Hora registrada")); row.addWidget(self.phone)
        b = QPushButton("Usar este quadro"); b.clicked.connect(self._sync); row.addWidget(b); row.addStretch()
        self.sync_box = self._box(row); pv.addWidget(self.sync_box)
        self.sync_lbl = QLabel("Relógio ainda não acertado."); self.sync_lbl.setObjectName("muted"); self.sync_lbl.setWordWrap(True)
        pv.addWidget(self.sync_lbl)

        pv.addWidget(_section("3 · PERÍODO DE CONTAGEM"))
        g = QGridLayout()
        self.date = QDateEdit(QDate.currentDate()); self.date.dateChanged.connect(self._default_name); self.date.setCalendarPopup(True); self.date.setDisplayFormat("dd/MM/yyyy")
        self.period = QComboBox(); self.period.addItems(["Manhã", "Tarde", "Outro"])
        self.start = TimeField(QTime(6, 0, 0))
        self.dur = TimeField(QTime(3, 0, 0))
        self.period.currentTextChanged.connect(self._period)
        g.addWidget(QLabel("Data"), 0, 0); g.addWidget(self.date, 0, 1)
        g.addWidget(QLabel("Período"), 0, 2); g.addWidget(self.period, 0, 3)
        g.addWidget(QLabel("Início"), 1, 0); g.addWidget(self.start, 1, 1)
        g.addWidget(QLabel("Duração"), 1, 2); g.addWidget(self.dur, 1, 3)
        self.period_box = self._box(g); pv.addWidget(self.period_box)
        row = QHBoxLayout()
        b = QPushButton("Ver início"); b.clicked.connect(lambda: self._show_cut(0)); row.addWidget(b)
        b = QPushButton("Ver fim"); b.clicked.connect(lambda: self._show_cut(1)); row.addWidget(b); row.addStretch()
        self.cut_box = self._box(row); pv.addWidget(self.cut_box)
        self.cut_lbl = QLabel(); self.cut_lbl.setObjectName("muted"); self.cut_lbl.setWordWrap(True); pv.addWidget(self.cut_lbl)
        for w in (self.start, self.dur):
            w.timeChanged.connect(self._refresh)
            w.timeChanged.connect(self._default_name)

        pv.addWidget(_section("4 · VÍDEO FINAL"))
        g = QGridLayout()
        self.point = QLineEdit(); self.point.setPlaceholderText("Ex.: Radda Hall - Int03")
        self.point.textChanged.connect(self._default_name)
        self.folder = QLineEdit(self.settings.value("prep_folder", str(Path.home() / "Videos")))
        bf = QPushButton("…"); bf.clicked.connect(self._pick_folder)
        self.name = QLineEdit()
        self.quality = QComboBox(); self.quality.addItems(list(QUALITY))
        self.quality.currentTextChanged.connect(self._refresh)
        self.keep_audio = QCheckBox("Manter áudio (mono, leve)")
        g.addWidget(QLabel("Ponto"), 0, 0); g.addWidget(self.point, 0, 1, 1, 2)
        g.addWidget(QLabel("Pasta"), 1, 0); g.addWidget(self.folder, 1, 1); g.addWidget(bf, 1, 2)
        g.addWidget(QLabel("Nome"), 2, 0); g.addWidget(self.name, 2, 1, 1, 2)
        g.addWidget(QLabel("Qualidade"), 3, 0); g.addWidget(self.quality, 3, 1, 1, 2)
        g.addWidget(self.keep_audio, 4, 1, 1, 2)
        self.final_box = self._box(g); pv.addWidget(self.final_box)
        self.q_lbl = QLabel(); self.q_lbl.setObjectName("muted"); self.q_lbl.setWordWrap(True); pv.addWidget(self.q_lbl)

        self.problems = QLabel(); self.problems.setWordWrap(True); self.problems.setStyleSheet("color:#FFB4A8")
        pv.addWidget(self.problems)
        pv.addStretch()
        self.bar = QProgressBar(); self.bar.setRange(0, 1000); self.bar.setTextVisible(True); self.bar.hide()
        pv.addWidget(self.bar)
        self.eta = QLabel(); self.eta.setObjectName("muted"); pv.addWidget(self.eta)
        row = QHBoxLayout(); row.addStretch()
        self.go = QPushButton("Gerar vídeo"); self.go.setObjectName("primary"); self.go.clicked.connect(self._run)
        self.cancel = QPushButton("Cancelar"); self.cancel.clicked.connect(self._cancel); self.cancel.hide()
        close = QPushButton("Fechar"); close.clicked.connect(self.close)
        row.addWidget(self.cancel); row.addWidget(self.go); row.addWidget(close)
        pv.addLayout(row)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); scroll.setWidget(panel)
        scroll.setMinimumWidth(450)
        root.addWidget(scroll, 2)
        self.panel_scroll = scroll

        try:
            ffmpeg_path()
        except FileNotFoundError as e:
            self.problems.setText(str(e))
        self._period("Manhã")
        self._refresh()

    @staticmethod
    def _box(layout) -> QWidget:
        w = QWidget(); layout.setContentsMargins(0, 0, 0, 0); w.setLayout(layout)
        return w

    def running(self) -> bool:
        return self.proc is not None and self.proc.state() != QProcess.NotRunning

    # ---------------- arquivos ----------------
    def _add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Arquivos da câmera", self.settings.value("prep_src", ""), CAMERA_FILTER)
        self._add(paths)

    def _add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Pasta com os vídeos da câmera", self.settings.value("prep_src", ""))
        if d:
            exts = {".mpg", ".mpeg", ".mts", ".m2ts", ".mp4", ".mov", ".avi", ".vob", ".ts", ".mod", ".tod"}
            self._add([str(p) for p in Path(d).iterdir() if p.suffix.lower() in exts])

    def _add(self, paths: list[str]):
        if not paths:
            return
        self.settings.setValue("prep_src", str(Path(paths[0]).parent))
        known = {f.path for f in self.plan.files}
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for p in sorted(paths, key=natural_key):
                if p not in known:
                    self.plan.files.append(probe(p))
        finally:
            QApplication.restoreOverrideCursor()
        self.plan.files.sort(key=lambda f: natural_key(f.path))
        self._fill_list()
        if self.listw.currentRow() < 0 and self.plan.files:
            self.listw.setCurrentRow(0)
        self._default_name()

    def _fill_list(self):
        row = self.listw.currentRow()
        self.listw.blockSignals(True)
        self.listw.clear()
        for f in self.plan.files:
            it = QListWidgetItem(f"{f.name}    {_mmss(f.duration_ms)}" + (f"    ⚠ {f.error}" if f.error else ""))
            if f.error:
                it.setForeground(QColor("#FFB4A8"))
            self.listw.addItem(it)
        self.listw.blockSignals(False)
        if 0 <= row < self.listw.count():
            self.listw.setCurrentRow(row)
        self._refresh()

    def _move(self, d):
        i = self.listw.currentRow()
        j = i + d
        if 0 <= i < len(self.plan.files) and 0 <= j < len(self.plan.files):
            f = self.plan.files
            f[i], f[j] = f[j], f[i]
            self.synced = False
            self._fill_list(); self.listw.setCurrentRow(j)

    def _remove(self):
        i = self.listw.currentRow()
        if 0 <= i < len(self.plan.files):
            del self.plan.files[i]
            self.synced = False
            self._fill_list()

    def _open_file(self, i):
        if 0 <= i < len(self.plan.files):
            self.cur = i
            self.player.setSource(QUrl.fromLocalFile(self.plan.files[i].path))
            self.player.pause()

    # ---------------- player ----------------
    def _toggle(self):
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _step(self, ms):
        self.player.pause()
        self.player.setPosition(max(0, self.player.position() + ms))

    def _global(self) -> int:
        return self.plan.offset_ms(self.cur) + int(self.player.position()) if self.cur >= 0 else 0

    def _on_pos(self, pos):
        if not self.slider.isSliderDown():
            self.slider.setValue(int(pos))
        if self.cur < 0:
            return
        txt = f"{self.plan.files[self.cur].name}  {_mmss(pos)}"
        if self.synced:
            txt += f"   →   hora real {hms(self.plan.clock_at_global(self._global()))}"
        self.pos_lbl.setText(txt)

    def _goto_global(self, g):
        i, p = self.plan.locate(max(g, 0))
        if i != self.cur:
            self.listw.setCurrentRow(i)
        self.player.setPosition(p)

    # ---------------- relógio / período ----------------
    def _sync(self):
        if self.cur < 0:
            QMessageBox.information(self, "Relógio", "Adicione os arquivos e pare no quadro em que a hora filmada aparece."); return
        self.plan.sync_file = self.cur
        self.plan.sync_pos_ms = int(self.player.position())
        self.plan.sync_clock_s = _sec(self.phone.time())
        self.synced = True
        self.sync_count += 1
        self.sync_lbl.setText(f"Acertado: {self.plan.files[self.cur].name} em {_mmss(self.plan.sync_pos_ms)} = "
                              f"{hms(self.plan.sync_clock_s)}.")
        self._refresh()
        self._on_pos(self.player.position())

    def _period(self, t):
        if t == "Manhã":
            self.start.setTime(QTime(6, 0, 0))
        elif t == "Tarde":
            self.start.setTime(QTime(16, 0, 0))
        self._default_name()

    def _show_cut(self, which):
        if not self.synced:
            return
        self.seen_cut.add(which)
        a, b = self.plan.cut()
        self._goto_global(a if which == 0 else b - 1000)

    def _refresh(self, *_):
        self.plan.start_clock_s = _sec(self.start.time())
        self.plan.duration_s = _sec(self.dur.time())
        tot = self.plan.total_ms()
        self.total_lbl.setText(f"{len(self.plan.files)} arquivo(s), {_mmss(tot)} no total." if self.plan.files else "")
        crf_txt = QUALITY[self.quality.currentText()][1]
        self.q_lbl.setText(f"H.264, {crf_txt}. O original em MPEG-2 ocupa cerca de 12 GB por 3 h.")
        probs = [f"{f.name}: {f.error}" for f in self.plan.files if f.error]
        if self.synced and self.plan.files:
            a, b = self.plan.cut()
            i0, p0 = self.plan.locate(max(a, 0)); i1, p1 = self.plan.locate(min(b, tot) - 1)
            self.cut_lbl.setText(f"Corte: de {self.plan.files[i0].name} em {_mmss(p0)} até "
                                 f"{self.plan.files[i1].name} em {_mmss(p1)}.")
            probs = self.plan.problems()
        else:
            self.cut_lbl.setText("")
        self.problems.setText("\n".join(probs))
        self.go.setEnabled(self.synced and bool(self.plan.files) and not any(f.error for f in self.plan.files))

    def _default_name(self, *_):
        s = self.plan.start_clock_s
        e = s + self.plan.duration_s
        pt = self.point.text().strip() or "Filmagem"
        d = self.date.date().toString("yyyy-MM-dd")
        self.name.setText(f"{pt} - {self.period.currentText()} - {d} {hms(s)[:5].replace(':', '')}-{hms(e)[:5].replace(':', '')}.mp4")

    def _pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Pasta do vídeo final", self.folder.text())
        if d:
            self.folder.setText(d)

    # ---------------- geração ----------------
    def _run(self):
        self._refresh()
        if self.plan.problems():
            r = QMessageBox.question(self, "Atenção", "\n".join(self.plan.problems()) +
                                     "\n\nGerar mesmo assim, só com o trecho que existe?",
                                     QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if r != QMessageBox.Yes:
                return
        folder = Path(self.folder.text())
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            QMessageBox.warning(self, "Pasta", str(e)); return
        name = self.name.text().strip() or "filmagem.mp4"
        if not name.lower().endswith(".mp4"):
            name += ".mp4"
        self.out_path = str(folder / name)
        if Path(self.out_path).exists():
            if QMessageBox.question(self, "Arquivo existe", f"{name} já existe. Substituir?") != QMessageBox.Yes:
                return
        self.settings.setValue("prep_folder", str(folder))
        meta = {
            "title": Path(name).stem,
            "comment": (f"Contador CCV {__version__}; início {hms(self.plan.start_clock_s)}; "
                        f"data {self.date.date().toString('dd/MM/yyyy')}; relógio pelo celular "
                        f"{hms(self.plan.sync_clock_s)} em {self.plan.files[self.plan.sync_file].name} "
                        f"{_mmss(self.plan.sync_pos_ms)}; origem: " + ", ".join(f.name for f in self.plan.files)),
        }
        cmd, self._list = build_command(self.plan, self.out_path, self.quality.currentText(),
                                        self.keep_audio.isChecked(), meta)
        self.player.pause()
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.SeparateChannels)
        self.proc.readyReadStandardOutput.connect(self._progress)
        self.proc.finished.connect(self._finished)
        self._err = ""
        self.proc.readyReadStandardError.connect(lambda: setattr(self, "_err", (self._err + bytes(
            self.proc.readAllStandardError()).decode("utf-8", "replace"))[-4000:]))
        self._t0 = time.time()
        a, b = self.plan.cut()
        self._dur_ms = min(b, self.plan.total_ms()) - max(a, 0)
        self.bar.setValue(0); self.bar.show(); self.cancel.show(); self.go.setEnabled(False)
        self.eta.setText("Começando…")
        self.proc.start(cmd[0], cmd[1:])

    def _progress(self):
        data = bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        for line in data.splitlines():
            ms = parse_progress(line.strip())
            if ms is not None and self._dur_ms > 0:
                frac = min(ms / self._dur_ms, 1)
                self.bar.setValue(int(frac * 1000))
                self.bar.setFormat(f"{frac * 100:.0f}%")
                el = time.time() - self._t0
                if frac > 0.01:
                    rest = el * (1 - frac) / frac
                    self.eta.setText(f"Gravado {_mmss(ms)} de {_mmss(self._dur_ms)} · faltam cerca de {int(rest // 60)} min")

    def _cancel(self):
        if self.proc and self.proc.state() != QProcess.NotRunning:
            self.proc.kill()
            self.proc.waitForFinished(3000)
            try:
                Path(self.out_path).unlink(missing_ok=True)
            except OSError:
                pass
            self.eta.setText("Cancelado.")

    def _finished(self, code, status):
        self.cancel.hide(); self.go.setEnabled(True)
        if status != QProcess.NormalExit or code != 0:
            if "Cancelado" not in self.eta.text():
                lines = [l for l in self._err.splitlines() if l.strip()][-6:]
                QMessageBox.warning(self, "Erro ao gerar o vídeo", "O ffmpeg parou com erro:\n\n" + "\n".join(lines))
                self.eta.setText("Erro — veja a mensagem.")
            return
        self.bar.setValue(1000); self.bar.setFormat("100%")
        size = Path(self.out_path).stat().st_size / 1e9
        mins = (time.time() - self._t0) / 60
        self.eta.setText(f"Pronto: {Path(self.out_path).name} ({size:.2f} GB) em {mins:.0f} min.")
        self.eta.setText("Conferindo o vídeo gerado quadro a quadro...")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            chk = check_output(self.out_path)
        finally:
            QApplication.restoreOverrideCursor()
        report = describe_check(chk, self.plan.start_clock_s)
        try:  # relatório ao lado do vídeo, para quem for contar depois
            Path(self.out_path).with_suffix(".conferencia.txt").write_text(
                ("OK — vídeo contínuo.\n" if chk.ok else "ATENÇÃO — vídeo com problema.\n") + report + "\n",
                encoding="utf-8")
        except OSError:
            pass
        self.eta.setText(f"Pronto: {Path(self.out_path).name} ({size:.2f} GB) em {mins:.0f} min." +
                         ("" if chk.ok else " ATENÇÃO: trechos sem imagem."))
        box = QMessageBox(self)
        if chk.ok:
            box.setWindowTitle("Vídeo pronto")
            box.setText(f"{Path(self.out_path).name}\n{size:.2f} GB\n\n{report}")
        else:
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle("Vídeo pronto, mas com falhas")
            box.setText(f"{Path(self.out_path).name}\n\n{report}\n\n"
                        "Nesses trechos o player mostra o último quadro parado. Confira os arquivos da câmera "
                        "antes de mandar para contagem.")
        count = box.addButton("Começar contagem com este vídeo", QMessageBox.AcceptRole)
        folder = box.addButton("Abrir pasta", QMessageBox.ActionRole)
        box.addButton("Fechar", QMessageBox.RejectRole)
        box.exec()
        self.gen_done += 1
        if box.clickedButton() is folder:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self.out_path).parent)))
        elif box.clickedButton() is count:
            self.start_counting.emit(self.out_path, hms(self.plan.start_clock_s), self.date.date().toString("yyyy-MM-dd"))
            self.close()

    def closeEvent(self, e):
        if self.proc and self.proc.state() != QProcess.NotRunning:
            if QMessageBox.question(self, "Gerando vídeo", "O vídeo ainda está sendo gerado. Cancelar?") != QMessageBox.Yes:
                e.ignore(); return
            self._cancel()
        self.player.stop()
        e.accept()
