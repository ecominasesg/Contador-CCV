"""Janelas: nova sessão e configuração de teclas."""
from __future__ import annotations

from PySide6.QtCore import Qt, QDate, QTime, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QDialog, QFormLayout, QLineEdit, QSpinBox, QDateEdit, QTimeEdit, QComboBox,
                               QHBoxLayout, QVBoxLayout, QPushButton, QFileDialog, QLabel, QDialogButtonBox,
                               QGridLayout, QWidget, QMessageBox, QInputDialog)

from ..model import Session, normalize_code, SLOTS, CLASSES, CLASS_LABELS
from ..keys import KeyProfile, ProfileStore, PRESETS, CONTROL_LABELS
from . import theme
from .widgets import TimeField

VIDEO_FILTER = "Vídeos (*.mp4 *.m4v *.avi *.mov *.mkv *.wmv *.mts *.ts *.asf *.dav);;Todos os arquivos (*)"
IMAGE_FILTER = "Imagens (*.png *.jpg *.jpeg *.bmp);;Todos os arquivos (*)"


def _file_row(edit: QLineEdit, title: str, filt: str, parent) -> QHBoxLayout:
    row = QHBoxLayout()
    row.addWidget(edit, 1)
    b = QPushButton("Escolher…")
    def pick():
        p, _ = QFileDialog.getOpenFileName(parent, title, edit.text(), filt)
        if p:
            edit.setText(p)
    b.clicked.connect(pick)
    row.addWidget(b)
    return row


class SessionDialog(QDialog):
    """Dados da interseção antes de começar a contar."""

    def __init__(self, session: Session | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Nova contagem" if session is None else "Dados da contagem")
        self.setMinimumWidth(560)
        s = session or Session()
        form = QFormLayout(self); self.form = form
        form.setLabelAlignment(Qt.AlignRight)
        self.project = QLineEdit(s.project); form.addRow("Projeto", self.project)
        self.inter = QSpinBox(); self.inter.setRange(1, 99); self.inter.setValue(s.intersection)
        form.addRow("Interseção nº", self.inter)
        self.inter_name = QLineEdit(s.intersection_name); self.inter_name.setPlaceholderText("Ex.: Av. Francisco Firmo de Matos × R. Colorado")
        form.addRow("Descrição", self.inter_name)
        self.date = QDateEdit(); self.date.setCalendarPopup(True); self.date.setDisplayFormat("dd/MM/yyyy")
        self.date.setDate(QDate.fromString(s.survey_date, "yyyy-MM-dd") if s.survey_date else QDate.currentDate())
        form.addRow("Data da filmagem", self.date)
        self.period = QComboBox(); self.period.addItems(["Manhã", "Tarde", "Outro"])
        self.period.setCurrentText(s.period if s.period in ("Manhã", "Tarde") else "Outro")
        form.addRow("Período", self.period)
        self.start = TimeField(QTime.fromString(s.start_time, "HH:mm:ss"))
        self.period.currentTextChanged.connect(self._period_changed)
        form.addRow("Hora do 1º quadro do vídeo", self.start)
        self.video = QLineEdit(s.video_path); form.addRow("Vídeo", _file_row(self.video, "Vídeo da filmagem", VIDEO_FILTER, self))
        self.croqui = QLineEdit(s.croqui_path); form.addRow("Croqui (figura do relatório)", _file_row(self.croqui, "Croqui", IMAGE_FILTER, self))
        self.counter = QLineEdit(s.counter_name); form.addRow("Contador(a)", self.counter)
        self.movs = QLineEdit(", ".join(m.code for m in s.movements))
        self.movs.setPlaceholderText("Ex.: 1-3, 1-4, 2-4, 2-1, 3-1, 3-2, 4-3, 4-2")
        form.addRow("Movimentos (origem-destino)", self.movs)
        hint = QLabel("Os movimentos também podem ser incluídos depois, pelo croqui."); hint.setObjectName("muted")
        form.addRow("", hint)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel); self.buttons = bb
        bb.button(QDialogButtonBox.Ok).setText("Começar" if session is None else "Salvar")
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject)
        form.addRow(bb)
        self.session = s

    def _period_changed(self, t):
        if t == "Manhã":
            self.start.setTime(QTime(6, 0, 0))
        elif t == "Tarde":
            self.start.setTime(QTime(16, 0, 0))

    def _ok(self):
        codes = []
        for part in self.movs.text().replace(";", ",").split(","):
            if part.strip():
                try:
                    codes.append(normalize_code(part))
                except ValueError as e:
                    QMessageBox.warning(self, "Movimento inválido", str(e)); return
        if not self.video.text():
            QMessageBox.warning(self, "Vídeo", "Escolha o arquivo de vídeo."); return
        s = self.session
        s.project = self.project.text().strip()
        s.intersection = self.inter.value()
        s.intersection_name = self.inter_name.text().strip()
        s.survey_date = self.date.date().toString("yyyy-MM-dd")
        s.period = self.period.currentText()
        s.start_time = self.start.time().toString("HH:mm:ss")
        s.video_path = self.video.text()
        s.croqui_path = self.croqui.text()
        s.counter_name = self.counter.text().strip()
        keep = set(codes)
        for m in list(s.movements):
            if m.code not in keep and not any(e.mov == m.code for e in s.events):
                s.remove_movement(m.code)
        for c in codes:
            s.add_movement(c)
        self.accept()


class KeyButton(QPushButton):
    """Clique e pressione a nova tecla."""
    captured = Signal(str)

    def __init__(self, text: str, parent=None):
        super().__init__(text or "·", parent)
        self.value = text
        self.setFont(theme.mono(15, True))
        self.setMinimumHeight(36)
        self.setCheckable(True)
        self.toggled.connect(self._toggled)

    def _toggled(self, on):
        self.setText("Pressione uma tecla…" if on else (self.value or "·"))
        if on:
            self.setFont(theme.mono(11)); self.grabKeyboard()
        else:
            self.setFont(theme.mono(15, True)); self.releaseKeyboard()

    def keyPressEvent(self, e):
        if not self.isChecked():
            return super().keyPressEvent(e)
        if e.key() == Qt.Key_Escape:
            self.setChecked(False); return
        if e.key() in (Qt.Key_Backspace, Qt.Key_Delete):
            self.value = ""
        else:
            t = e.text().upper()
            if not t.strip():
                return
            self.value = t
        self.setChecked(False)
        self.captured.emit(self.value)


class ControlButton(KeyButton):
    def keyPressEvent(self, e):
        if not self.isChecked():
            return QPushButton.keyPressEvent(self, e)
        if e.key() in (Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt, Qt.Key_Meta):
            return
        if e.key() == Qt.Key_Escape:
            self.setChecked(False); return
        self.value = QKeySequence(e.keyCombination()).toString()
        self.setChecked(False)
        self.captured.emit(self.value)


class KeysDialog(QDialog):
    def __init__(self, store: ProfileStore, session: Session | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Configurar teclas")
        self.store = store
        self.session = session
        self.work: dict[str, KeyProfile] = {n: KeyProfile(p.name, {k: list(v) for k, v in p.slots.items()}, dict(p.controls))
                                            for n, p in store.profiles.items()}
        self.cur = store.current
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Perfil"))
        self.combo = QComboBox(); self.combo.addItems(list(self.work)); self.combo.setCurrentText(self.cur)
        self.combo.currentTextChanged.connect(self._switch)
        top.addWidget(self.combo)
        b = QPushButton("Novo perfil"); b.clicked.connect(self._new); top.addWidget(b)
        top.addStretch()
        top.addWidget(QLabel("Padrão:"))
        for name in ("2 movimentos", "4 movimentos", "6 movimentos"):
            pb = QPushButton(name); pb.clicked.connect(lambda _=False, n=name: self._preset(n)); top.addWidget(pb)
        lay.addLayout(top)
        tip = QLabel("Clique numa tecla e pressione a nova. Delete deixa sem tecla; Esc cancela."); tip.setObjectName("muted")
        lay.addWidget(tip)
        self.grid_host = QWidget(); lay.addWidget(self.grid_host)
        self.warn = QLabel(); self.warn.setStyleSheet("color:#FFB4A8;"); lay.addWidget(self.warn)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setText("Salvar teclas")
        bb.accepted.connect(self._save); bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._build()

    @property
    def prof(self) -> KeyProfile:
        return self.work[self.cur]

    def _build(self):
        old = self.grid_host.layout()
        if old:
            QWidget().setLayout(old)  # descarta o layout anterior
        g = QGridLayout(self.grid_host)
        g.addWidget(QLabel("Slot · movimento"), 0, 0)
        for i, c in enumerate(CLASSES):
            g.addWidget(QLabel(CLASS_LABELS[c]), 0, i + 1)
        for r, s in enumerate(SLOTS, start=1):
            code = self.session.slots.get(s) if self.session else None
            lab = QLabel(f"  {s}  {code or ''}")
            lab.setStyleSheet(f"background:{theme.SLOT_COLORS[s]}; color:{theme.SLOT_TEXT}; border-radius:4px; font-weight:700; padding:2px 6px;")
            g.addWidget(lab, r, 0)
            keys = self.prof.slots.setdefault(s, ["", "", "", ""])
            for i in range(4):
                kb = KeyButton(keys[i])
                kb.captured.connect(lambda v, s=s, i=i: self._set(s, i, v))
                g.addWidget(kb, r, i + 1)
        r0 = len(SLOTS) + 1
        sec = QLabel("CONTROLE DO VÍDEO"); sec.setObjectName("section"); g.addWidget(sec, r0, 0, 1, 5)
        for j, (k, label) in enumerate(CONTROL_LABELS.items()):
            rr, cc = r0 + 1 + j // 2, (j % 2) * 2 + 1
            g.addWidget(QLabel(label), rr, cc - 1 if cc == 1 else cc)
            cb = ControlButton(self.prof.controls.get(k, ""))
            cb.captured.connect(lambda v, k=k: self._set_ctrl(k, v))
            g.addWidget(cb, rr, cc if cc == 1 else cc + 1)
        self._check()

    def _set(self, s, i, v):
        self.prof.slots[s][i] = v
        self._check()

    def _set_ctrl(self, k, v):
        self.prof.controls[k] = v

    def _check(self):
        c = self.prof.conflicts()
        ctrl_keys = {v.upper() for v in self.prof.controls.values()}
        for s, keys in self.prof.slots.items():
            for k in keys:
                if k and k.upper() in ctrl_keys:
                    c.append(f"Tecla {k} também é atalho do vídeo")
        self.warn.setText("\n".join(c))

    def _switch(self, name):
        if name in self.work:
            self.cur = name; self._build()

    def _new(self):
        name, ok = QInputDialog.getText(self, "Novo perfil", "Nome do contador:")
        if ok and name.strip():
            name = name.strip()
            self.work[name] = KeyProfile(name)
            self.combo.addItem(name); self.combo.setCurrentText(name)

    def _preset(self, n):
        p = PRESETS[n]
        self.prof.slots = {s: list(p.get(s, ["", "", "", ""])) for s in SLOTS}
        self._build()

    def _save(self):
        if self.prof.conflicts():
            QMessageBox.warning(self, "Teclas repetidas", "Há teclas repetidas. Corrija antes de salvar.")
            return
        self.store.profiles = self.work
        self.store.current = self.cur
        self.store.save()
        self.accept()


class ChangeVideoDialog(QDialog):
    """Troca só o vídeo e a hora do 1º quadro, mantendo interseção, croqui, movimentos e registros.
    Uso típico: a mesma interseção filmada de mais de uma posição, para pegar todos os movimentos."""

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        import re
        from pathlib import Path
        from PySide6.QtWidgets import QCheckBox
        from .widgets import TimeField
        self.setWindowTitle("Trocar vídeo")
        self.setMinimumWidth(580)
        form = QFormLayout(self)
        form.setLabelAlignment(Qt.AlignRight)
        self.path = QLineEdit(session.video_path)
        form.addRow("Vídeo", _file_row(self.path, "Vídeo da outra posição de câmera", VIDEO_FILTER, self))
        self.start_field = TimeField(QTime.fromString(session.start_time, "HH:mm:ss"))
        form.addRow("Hora do 1º quadro", self.start_field)
        hint = QLabel("Vídeos do Preparar vídeo começam no início do corte, que vem no nome "
                      "(ex.: …0600-0900.mp4 → 06:00:00).")
        hint.setObjectName("muted"); hint.setWordWrap(True); form.addRow("", hint)

        def guess(p):
            m = re.search(r"(\d{2})(\d{2})-\d{4}\D*$", Path(p).stem)
            if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
                self.start_field.setTime(QTime(int(m.group(1)), int(m.group(2)), 0))
        self.path.textChanged.connect(guess)

        self.keep = QCheckBox("Manter os registros já feitos no mesmo horário real")
        self.keep.setChecked(True)
        if session.events:
            form.addRow("", self.keep)
            info = QLabel(f"Esta contagem já tem {len(session.events)} registros. Com a opção marcada, cada um "
                          "continua no mesmo intervalo de 15 min, mesmo que o vídeo novo comece em outra hora; "
                          "o log de auditoria continua mostrando de qual vídeo veio cada registro.")
            info.setObjectName("muted"); info.setWordWrap(True); form.addRow("", info)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Trocar")
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject)
        form.addRow(bb)

    def _ok(self):
        from pathlib import Path
        p = self.path.text().strip()
        if not p or not Path(p).exists():
            QMessageBox.warning(self, "Vídeo", "Escolha um arquivo de vídeo que exista."); return
        self.video = p
        self.start = self.start_field.time().toString("HH:mm:ss")
        self.keep_clock = self.keep.isChecked()
        self.accept()
