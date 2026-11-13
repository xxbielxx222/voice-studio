import ctypes
import sys
from pathlib import Path

# Aberto pelo atalho (pythonw) não existe console: stdout/stderr vêm vazios e bibliotecas que
# mostram barra de progresso quebram. Tudo vai para data/app.log, que também serve para suporte.
if sys.stdout is None or sys.stderr is None:
    _log_dir = Path(__file__).resolve().parent / "data"
    _log_dir.mkdir(exist_ok=True)
    _log_file = _log_dir / "app.log"
    if _log_file.exists() and _log_file.stat().st_size > 2_000_000:
        _log_file.unlink()
    sys.stdout = sys.stderr = open(_log_file, "a", buffering=1, encoding="utf-8", errors="replace")

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from voicestudio import APP_NAME, ROOT
from voicestudio.ui import MainWindow


def main() -> int:
    if sys.platform == "win32":  # sem isso a barra de tarefas mostra o ícone do Python
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("voicestudio.app")
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(QIcon(str(ROOT / "assets" / "logo.ico")))
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
