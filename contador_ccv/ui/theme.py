from PySide6.QtGui import QColor, QFont

BG = "#111418"
PANEL = "#161A20"
INSET = "#0F1216"
LINE = "#2A313B"
BORDER = "#3A4350"
TEXT = "#E8ECF1"
MUTED = "#9AA4B2"
DIM = "#5B6573"
OK = "#4CC38A"

SLOT_COLORS = {"A": "#FFD84D", "B": "#2EC4B6", "C": "#B9A6FF", "D": "#A3E635", "E": "#F2F2F2", "F": "#7DD3FC"}
SLOT_TEXT = "#14161A"
# cores das aproximações (iguais às do croqui do relatório)
APPROACH_COLORS = ["#E5484D", "#4C7DFF", "#F2802F", "#D04FD0", "#20B2AA", "#C9A227", "#8E9AAF", "#7F5539"]


def approach_color(origin: int) -> QColor:
    return QColor(APPROACH_COLORS[(origin - 1) % len(APPROACH_COLORS)])


def mono(size: int = 12, bold: bool = False) -> QFont:
    f = QFont("JetBrains Mono")
    f.setStyleHint(QFont.Monospace)
    f.setFamilies(["JetBrains Mono", "Cascadia Mono", "Consolas", "DejaVu Sans Mono", "monospace"])
    f.setPixelSize(size)
    f.setBold(bold)
    return f


QSS = f"""
* {{ font-family: 'Albert Sans', 'Segoe UI', sans-serif; font-size: 13px; color: {TEXT}; }}
QMainWindow, QWidget#root {{ background: {BG}; }}
QWidget#panel {{ background: {PANEL}; }}
QWidget#header {{ background: {PANEL}; border-bottom: 1px solid {LINE}; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#section {{ color: {MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 1px; }}
QPushButton {{ background: transparent; border: 1px solid {BORDER}; border-radius: 6px; padding: 6px 12px; }}
QPushButton:hover {{ background: {LINE}; }}
QPushButton:checked {{ background: {LINE}; border-color: {MUTED}; }}
QPushButton#primary {{ background: {TEXT}; color: {BG}; border: 0; font-weight: 600; }}
QPushButton#primary:hover {{ background: #ffffff; }}
QPushButton#play {{ background: {TEXT}; color: {BG}; border: 0; border-radius: 22px; font-size: 16px; font-weight: 700; }}
QPushButton#update {{ background: #2F5D45; border: 0; }}
QLineEdit, QSpinBox, QTimeEdit, QDateEdit, QComboBox, QPlainTextEdit {{
  background: {INSET}; border: 1px solid {BORDER}; border-radius: 6px; padding: 5px 8px; }}
QComboBox QAbstractItemView {{ background: {INSET}; selection-background-color: {LINE}; }}
QTableWidget {{ background: {INSET}; border: 0; border-radius: 8px; gridline-color: {BG}; }}
QListWidget {{ background: {INSET}; border: 1px solid {BORDER}; border-radius: 6px; }}
QListWidget::item {{ padding: 4px 6px; }}
QListWidget::item:selected {{ background: {LINE}; color: {TEXT}; }}
QProgressBar {{ background: {INSET}; border: 1px solid {BORDER}; border-radius: 6px; text-align: center; height: 20px; }}
QProgressBar::chunk {{ background: #2F7D5B; border-radius: 6px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; }}
QHeaderView::section {{ background: {INSET}; color: {MUTED}; border: 0; padding: 4px; }}
QMenu {{ background: {PANEL}; border: 1px solid {BORDER}; }}
QMenu::item:selected {{ background: {LINE}; }}
QDialog {{ background: {PANEL}; }}
QToolTip {{ background: {PANEL}; color: {TEXT}; border: 1px solid {BORDER}; }}
QStatusBar {{ background: {PANEL}; color: {MUTED}; }}
"""
