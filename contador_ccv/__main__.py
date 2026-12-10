import sys

from PySide6.QtWidgets import QApplication

from . import APP_NAME, __version__
from .ui.theme import QSS
from .ui.main_window import MainWindow
from .model import Session


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    w = MainWindow()
    # abrir um .ccv passado na linha de comando (duplo clique no arquivo)
    if len(sys.argv) > 1 and sys.argv[1].lower().endswith(".ccv"):
        w.set_session(Session.load(sys.argv[1]))
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
