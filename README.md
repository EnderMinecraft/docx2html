# DocxToHtml — Windows Desktop App

A PySide6 (Qt + Chromium WebEngine) Windows desktop application that converts `.docx` files into high-fidelity HTML, with a **Force No CSS** mode (pure HTML tags + legacy HTML attributes, zero CSS) and bidirectional **Live Preview ↔ Raw HTML** editing.

## Features

- **High-Fidelity OOXML Conversion**: Parses `document.xml`, `styles.xml` (`basedOn` + `docDefaults`), `numbering.xml` (multi-level lists), `theme1.xml` (theme colors & fonts), `footnotes.xml`, `endnotes.xml`, headers/footers, text boxes, hyperlinks, and OMML math equations (converted to native HTML5 `<math>` MathML).
- **Force No CSS Mode**: Strips all `<style>` blocks and `style="..."` attributes, replicating structure and formatting purely with HTML tags (`<h1>`–`<h6>`, `<strong>`, `<em>`, `<u>`, `<s>`, `<sup>`, `<sub>`, `<ul>`, `<ol>`, `<table>`, etc.) and legacy HTML attributes (`border`, `cellpadding`, `align`, `bgcolor`, `<font>`).
- **Image Handling Toggle**:
  - **Base64**: Embeds images directly as `data:` URIs for a single self-contained `.html` file.
  - **`assets/` Folder**: Extracts images to an `assets/` folder next to the saved `.html` file (and renders them live in preview).
- **Interactive Side-by-Side Workspace**:
  - **Live Preview** (`QWebEngineView` / Chromium) with optional **WYSIWYG editing** (`contenteditable`).
  - **Raw HTML Editor** with line numbers and HTML syntax highlighting.
  - **Bidirectional Sync** (on by default, toggleable in the **View** menu).
- **Drag-and-Drop**: Drop any `.docx` file onto the window to convert immediately.

## Running from Source (Windows)

```bat
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

## Building a Standalone Windows `.exe`

Run `build_exe.bat` (or use PyInstaller directly):

```bat
build_exe.bat
```

The packaged app will be created at `dist\DocxToHtml\DocxToHtml.exe`.
