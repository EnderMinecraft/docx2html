from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("DocxToHtml")
    app.setStyle("Fusion")

    win = MainWindow()
    win.show()

    # Optional CLI argument: open a .docx directly
    if len(sys.argv) > 1:
        candidate = Path(sys.argv[1])
        if candidate.exists() and candidate.suffix.lower() == ".docx":
            win.load_docx(candidate)

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
