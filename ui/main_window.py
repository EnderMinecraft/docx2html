from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QDragEnterEvent, QDropEvent, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QStatusBar,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from converter import ConversionOptions, ConversionResult, StealthOptions, convert_docx_to_html
from converter.media_handler import MediaHandler
from ui.html_editor import HtmlCodeEditor
from ui.preview_pane import HtmlPreviewPane
from ui.stealth_dialog import StealthOptionsDialog


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("DocxToHtml — DOCX to HTML Converter")
        self.resize(1360, 860)
        self.setAcceptDrops(True)

        self._current_docx: Optional[Path] = None
        self._last_result: Optional[ConversionResult] = None
        self._stealth_options = StealthOptions()
        self._temp_preview_dir = Path(tempfile.mkdtemp(prefix="docx2html_preview_"))
        self._syncing_from_editor = False
        self._syncing_from_preview = False

        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(250)
        self._debounce_timer.timeout.connect(self._push_editor_to_preview)

        self._build_ui()
        self._build_menubar()
        self._build_toolbar()
        self._show_welcome()

    def _build_ui(self) -> None:
        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(6, 6, 6, 6)

        self.splitter = QSplitter(Qt.Orientation.Horizontal, central)

        self.preview_pane = HtmlPreviewPane(self.splitter)
        self.html_editor = HtmlCodeEditor(self.splitter)

        self.splitter.addWidget(self.preview_pane)
        self.splitter.addWidget(self.html_editor)
        self.splitter.setSizes([720, 620])

        layout.addWidget(self.splitter)
        self.setCentralWidget(central)

        self.status_bar = QStatusBar(self)
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Drop a .docx file anywhere or click 'Open .docx' to begin.")

        self.html_editor.textChanged.connect(self._on_editor_text_changed)
        self.preview_pane.htmlEdited.connect(self._on_preview_html_edited)

    def _build_menubar(self) -> None:
        menubar = self.menuBar()

        # File menu
        file_menu = menubar.addMenu("&File")

        act_open = QAction("Open .docx...", self)
        act_open.setShortcut(QKeySequence.StandardKey.Open)
        act_open.triggered.connect(self.open_docx_dialog)
        file_menu.addAction(act_open)

        act_reload = QAction("Reconvert Current File", self)
        act_reload.setShortcut(QKeySequence("F5"))
        act_reload.triggered.connect(self.reconvert_current)
        file_menu.addAction(act_reload)

        file_menu.addSeparator()

        act_save = QAction("Save .html...", self)
        act_save.setShortcut(QKeySequence.StandardKey.Save)
        act_save.triggered.connect(self.save_html_dialog)
        file_menu.addAction(act_save)

        act_copy = QAction("Copy Raw HTML", self)
        act_copy.setShortcut(QKeySequence("Ctrl+Shift+C"))
        act_copy.triggered.connect(self.copy_html)
        file_menu.addAction(act_copy)

        file_menu.addSeparator()

        act_exit = QAction("Exit", self)
        act_exit.setShortcut(QKeySequence.StandardKey.Quit)
        act_exit.triggered.connect(self.close)
        file_menu.addAction(act_exit)

        # View menu (includes hideable bidirectional sync & panes)
        view_menu = menubar.addMenu("&View")

        self.act_show_preview = QAction("Show Live Preview", self, checkable=True)
        self.act_show_preview.setChecked(True)
        self.act_show_preview.toggled.connect(self._update_pane_visibility)
        view_menu.addAction(self.act_show_preview)

        self.act_show_editor = QAction("Show Raw HTML Editor", self, checkable=True)
        self.act_show_editor.setChecked(True)
        self.act_show_editor.toggled.connect(self._update_pane_visibility)
        view_menu.addAction(self.act_show_editor)

        view_menu.addSeparator()

        self.act_bidir_sync = QAction("Bidirectional Sync (Preview ↔ Code)", self, checkable=True)
        self.act_bidir_sync.setChecked(True)
        self.act_bidir_sync.toggled.connect(self._on_sync_toggled)
        view_menu.addAction(self.act_bidir_sync)

        self.act_wysiwyg = QAction("Enable WYSIWYG Editing in Preview", self, checkable=True)
        self.act_wysiwyg.setChecked(True)
        self.act_wysiwyg.toggled.connect(self._on_wysiwyg_toggled)
        view_menu.addAction(self.act_wysiwyg)

        # Options menu
        opt_menu = menubar.addMenu("&Options")
        self.act_no_css = QAction("Force No CSS (Pure HTML + Legacy Attributes)", self, checkable=True)
        self.act_no_css.setChecked(False)
        self.act_no_css.toggled.connect(self._on_no_css_menu_toggled)
        opt_menu.addAction(self.act_no_css)

        self.act_stealth_kntt = QAction("Stealth Mode", self, checkable=True)
        self.act_stealth_kntt.setChecked(False)
        self.act_stealth_kntt.toggled.connect(self._on_stealth_menu_toggled)
        opt_menu.addAction(self.act_stealth_kntt)

        act_stealth_opts = QAction("Stealth Mode Options...", self)
        act_stealth_opts.triggered.connect(self.open_stealth_options_dialog)
        opt_menu.addAction(act_stealth_opts)

    def _build_toolbar(self) -> None:
        tb = QToolBar("Main Toolbar", self)
        tb.setMovable(False)
        self.addToolBar(tb)

        btn_open = QAction("Open .docx", self)
        btn_open.triggered.connect(self.open_docx_dialog)
        tb.addAction(btn_open)

        tb.addSeparator()

        self.chk_no_css = QCheckBox("Force No CSS", self)
        self.chk_no_css.setToolTip("Output pure HTML tags & legacy attributes with zero CSS")
        self.chk_no_css.toggled.connect(self._on_no_css_chk_toggled)
        tb.addWidget(self.chk_no_css)

        self.chk_stealth_kntt = QCheckBox("Stealth Mode", self)
        self.chk_stealth_kntt.setToolTip("Format HTML without triggering some very specific organic AI detectors")
        self.chk_stealth_kntt.toggled.connect(self._on_stealth_chk_toggled)
        tb.addWidget(self.chk_stealth_kntt)

        btn_stealth_opts = QAction("Stealth Options...", self)
        btn_stealth_opts.triggered.connect(self.open_stealth_options_dialog)
        tb.addAction(btn_stealth_opts)

        tb.addSeparator()
        tb.addWidget(QLabel(" Images: ", self))

        self.cmb_image_mode = QComboBox(self)
        self.cmb_image_mode.addItem("Embed as Base64", "base64")
        self.cmb_image_mode.addItem("Save to assets/ folder", "assets")
        self.cmb_image_mode.currentIndexChanged.connect(self.reconvert_current)
        tb.addWidget(self.cmb_image_mode)

        tb.addSeparator()

        btn_bold = QAction("B", self)
        btn_bold.setToolTip("Bold (in WYSIWYG Preview)")
        btn_bold.triggered.connect(lambda: self.preview_pane.exec_edit_command("bold"))
        tb.addAction(btn_bold)

        btn_italic = QAction("I", self)
        btn_italic.setToolTip("Italic (in WYSIWYG Preview)")
        btn_italic.triggered.connect(lambda: self.preview_pane.exec_edit_command("italic"))
        tb.addAction(btn_italic)

        btn_underline = QAction("U", self)
        btn_underline.setToolTip("Underline (in WYSIWYG Preview)")
        btn_underline.triggered.connect(lambda: self.preview_pane.exec_edit_command("underline"))
        tb.addAction(btn_underline)

        tb.addSeparator()

        btn_copy = QAction("Copy HTML", self)
        btn_copy.triggered.connect(self.copy_html)
        tb.addAction(btn_copy)

        btn_save = QAction("Save .html", self)
        btn_save.triggered.connect(self.save_html_dialog)
        tb.addAction(btn_save)

    def _show_welcome(self) -> None:
        welcome = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>DocxToHtml</title>
<style>
  body { font-family: "Segoe UI", Calibri, sans-serif; padding: 48px 32px; color: #1f2937; background: #f8fafc; }
  .card { max-width: 560px; margin: 0 auto; background: #fff; padding: 32px; border-radius: 10px; box-shadow: 0 2px 12px rgba(0,0,0,0.06); }
  h1 { margin-top: 0; font-size: 22px; color: #111827; }
  p { line-height: 1.6; color: #4b5563; }
  code { background: #f1f5f9; padding: 2px 6px; border-radius: 4px; }
</style>
</head>
<body>
  <div class="card">
    <h1>DocxToHtml Converter</h1>
    <p>Drag and drop a <code>.docx</code> file anywhere onto this window, or click <strong>Open .docx</strong> in the toolbar.</p>
    <p>Toggle <strong>Force No CSS</strong> for pure HTML tags with legacy attributes, switch between <strong>Base64</strong> and <strong>assets/</strong> image export, and edit either pane live.</p>
  </div>
</body>
</html>
"""
        self._set_editor_and_preview(welcome, base_dir=None)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile() and url.toLocalFile().lower().endswith(".docx"):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        for url in event.mimeData().urls():
            if url.isLocalFile() and url.toLocalFile().lower().endswith(".docx"):
                self.load_docx(Path(url.toLocalFile()))
                event.acceptProposedAction()
                return

    def open_docx_dialog(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, "Open Word Document", "", "Word Documents (*.docx);;All Files (*.*)"
        )
        if path_str:
            self.load_docx(Path(path_str))

    def load_docx(self, path: Path) -> None:
        self._current_docx = path
        self.setWindowTitle(f"DocxToHtml — {path.name}")
        self.reconvert_current()

    def reconvert_current(self) -> None:
        if self._current_docx is None:
            return
        force_no_css = self.chk_no_css.isChecked()
        stealth_kntt = self.chk_stealth_kntt.isChecked()
        img_mode = self.cmb_image_mode.currentData() or "base64"
        opts = ConversionOptions(force_no_css=force_no_css, stealth_kntt=stealth_kntt, stealth_options=self._stealth_options, image_mode=img_mode)

        try:
            result = convert_docx_to_html(self._current_docx, opts)
        except Exception as exc:
            QMessageBox.critical(self, "Conversion Error", f"Failed to convert {self._current_docx.name}:\n{exc}")
            return

        self._last_result = result
        base_dir: Optional[Path] = None
        if img_mode == "assets" and result.assets:
            # Stage assets into temp preview folder so QWebEngineView renders src="assets/..."
            assets_sub = self._temp_preview_dir / "assets"
            if assets_sub.exists():
                shutil.rmtree(assets_sub, ignore_errors=True)
            assets_sub.mkdir(parents=True, exist_ok=True)
            for asset in result.assets.values():
                (assets_sub / asset.filename).write_bytes(asset.data)
            base_dir = self._temp_preview_dir

        self.preview_pane.set_options(
            wysiwyg_enabled=self.act_wysiwyg.isChecked() and self.act_bidir_sync.isChecked(),
            force_no_css=force_no_css,
        )
        self._set_editor_and_preview(result.html, base_dir=base_dir)

        stats = result.stats
        mode_label = ("Stealth KNTT12 + No-CSS" if force_no_css else "Stealth KNTT12") if stealth_kntt else ("No-CSS (Pure HTML)" if force_no_css else "High-Fidelity CSS")
        warn_str = f" | Warnings: {len(result.warnings)}" if result.warnings else ""
        self.status_bar.showMessage(
            f"{self._current_docx.name} | {mode_label} | Images: {img_mode} ({stats.get('images', 0)}) | "
            f"Paragraphs: {stats.get('paragraphs', 0)} | Tables: {stats.get('tables', 0)}{warn_str}"
        )

    def _set_editor_and_preview(self, html_text: str, base_dir: Optional[Path]) -> None:
        self._syncing_from_preview = True
        self.html_editor.blockSignals(True)
        self.html_editor.setPlainText(html_text)
        self.html_editor.blockSignals(False)
        self._syncing_from_preview = False

        self.preview_pane.set_html(html_text, base_dir=base_dir)

    def _on_editor_text_changed(self) -> None:
        if self._syncing_from_preview:
            return
        if not self.act_bidir_sync.isChecked():
            return
        self._debounce_timer.start()

    def _push_editor_to_preview(self) -> None:
        if not self.act_bidir_sync.isChecked():
            return
        self._syncing_from_editor = True
        base_dir = self._temp_preview_dir if (self.cmb_image_mode.currentData() == "assets") else None
        self.preview_pane.set_html(self.html_editor.toPlainText(), base_dir=base_dir)
        self._syncing_from_editor = False

    def _on_preview_html_edited(self, html_text: str) -> None:
        if self._syncing_from_editor or not self.act_bidir_sync.isChecked():
            return
        self._syncing_from_preview = True
        cursor_pos = self.html_editor.textCursor().position()
        self.html_editor.blockSignals(True)
        self.html_editor.setPlainText(html_text)
        self.html_editor.blockSignals(False)
        cursor = self.html_editor.textCursor()
        cursor.setPosition(min(cursor_pos, len(html_text)))
        self.html_editor.setTextCursor(cursor)
        self._syncing_from_preview = False

    def _update_pane_visibility(self) -> None:
        self.preview_pane.setVisible(self.act_show_preview.isChecked())
        self.html_editor.setVisible(self.act_show_editor.isChecked())

    def _on_sync_toggled(self, checked: bool) -> None:
        self.act_wysiwyg.setEnabled(checked)
        self.preview_pane.set_options(
            wysiwyg_enabled=checked and self.act_wysiwyg.isChecked(),
            force_no_css=self.chk_no_css.isChecked(),
        )
        if checked:
            self._push_editor_to_preview()

    def _on_wysiwyg_toggled(self, checked: bool) -> None:
        self.preview_pane.set_options(
            wysiwyg_enabled=checked and self.act_bidir_sync.isChecked(),
            force_no_css=self.chk_no_css.isChecked(),
        )

    def _on_no_css_chk_toggled(self, checked: bool) -> None:
        self.act_no_css.blockSignals(True)
        self.act_no_css.setChecked(checked)
        self.act_no_css.blockSignals(False)
        self.reconvert_current()

    def _on_no_css_menu_toggled(self, checked: bool) -> None:
        self.chk_no_css.blockSignals(True)
        self.chk_no_css.setChecked(checked)
        self.chk_no_css.blockSignals(False)
        self.reconvert_current()

    def _on_stealth_chk_toggled(self, checked: bool) -> None:
        self.act_stealth_kntt.blockSignals(True)
        self.act_stealth_kntt.setChecked(checked)
        self.act_stealth_kntt.blockSignals(False)
        self.reconvert_current()

    def _on_stealth_menu_toggled(self, checked: bool) -> None:
        self.chk_stealth_kntt.blockSignals(True)
        self.chk_stealth_kntt.setChecked(checked)
        self.chk_stealth_kntt.blockSignals(False)
        self.reconvert_current()

    def open_stealth_options_dialog(self) -> None:
        dlg = StealthOptionsDialog(self._stealth_options, self)
        if dlg.exec():
            self._stealth_options = dlg.get_options()
            if not self.chk_stealth_kntt.isChecked():
                self.chk_stealth_kntt.setChecked(True)
            else:
                self.reconvert_current()

    def copy_html(self) -> None:
        QApplication.clipboard().setText(self.html_editor.toPlainText())
        self.status_bar.showMessage("Raw HTML copied to clipboard.", 3000)

    def save_html_dialog(self) -> None:
        default_name = f"{self._current_docx.stem}.html" if self._current_docx else "output.html"
        path_str, _ = QFileDialog.getSaveFileName(
            self, "Save HTML File", default_name, "HTML Files (*.html *.htm);;All Files (*.*)"
        )
        if not path_str:
            return
        out_path = Path(path_str)
        out_path.write_text(self.html_editor.toPlainText(), encoding="utf-8")

        if (self.cmb_image_mode.currentData() == "assets") and self._last_result and self._last_result.assets:
            mh = MediaHandler(mode="assets", assets=self._last_result.assets)
            written = mh.write_assets_to(out_path.parent)
            self.status_bar.showMessage(
                f"Saved {out_path.name} and {len(written)} image(s) to {out_path.parent / 'assets'}", 5000
            )
        else:
            self.status_bar.showMessage(f"Saved {out_path}", 4000)

    def closeEvent(self, event) -> None:
        shutil.rmtree(self._temp_preview_dir, ignore_errors=True)
        super().closeEvent(event)
