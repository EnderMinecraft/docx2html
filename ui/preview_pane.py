from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QUrl, Signal, Slot
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QVBoxLayout, QWidget


_BRIDGE_MARKER_START = "<!-- DOC2HTML_BRIDGE_START -->"
_BRIDGE_MARKER_END = "<!-- DOC2HTML_BRIDGE_END -->"


class _PreviewBridge(QObject):
    html_changed = Signal(str)

    @Slot(str)
    def onHtmlEdited(self, html_text: str) -> None:
        self.html_changed.emit(html_text)


class HtmlPreviewPane(QWidget):
    """
    Live HTML preview powered by Chromium (QWebEngineView).
    Supports optional WYSIWYG contentEditable editing with bidirectional sync
    back to the Raw HTML editor via QWebChannel.
    """

    htmlEdited = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._wysiwyg_enabled = True
        self._force_no_css = False
        self._last_base_dir: Optional[Path] = None

        self.web_view = QWebEngineView(self)
        self._bridge = _PreviewBridge(self)
        self._bridge.html_changed.connect(self._handle_bridge_html)

        self._channel = QWebChannel(self.web_view.page())
        self._channel.registerObject("docBridge", self._bridge)
        self.web_view.page().setWebChannel(self._channel)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.web_view)

    def set_options(self, wysiwyg_enabled: bool, force_no_css: bool) -> None:
        self._wysiwyg_enabled = wysiwyg_enabled
        self._force_no_css = force_no_css
        js = f"if (window.__setDocEditable) window.__setDocEditable({str(wysiwyg_enabled).lower()}, {str(force_no_css).lower()});"
        self.web_view.page().runJavaScript(js)

    def set_html(self, raw_html: str, base_dir: Optional[Path] = None) -> None:
        self._last_base_dir = base_dir
        injected = self._inject_bridge(raw_html)
        if base_dir is not None:
            base_url = QUrl.fromLocalFile(str(base_dir.resolve()) + "/")
        else:
            base_url = QUrl("about:blank")
        self.web_view.setHtml(injected, base_url)

    def exec_edit_command(self, cmd: str, value: str = "") -> None:
        if not self._wysiwyg_enabled:
            return
        safe_cmd = cmd.replace("'", "\\'")
        safe_val = value.replace("'", "\\'")
        js = (
            f"document.execCommand('{safe_cmd}', false, '{safe_val}');"
            "if (window.__emitCleanHtml) window.__emitCleanHtml();"
        )
        self.web_view.page().runJavaScript(js)

    def _inject_bridge(self, raw_html: str) -> str:
        editable_flag = "true" if self._wysiwyg_enabled else "false"
        nocss_flag = "true" if self._force_no_css else "false"
        bridge_script = f"""{_BRIDGE_MARKER_START}
<script src="qrc:///qtwebchannel/qwebchannel.js"></script>
<script>
(function() {{
  let bridge = null;
  let timer = null;
  let editable = {editable_flag};
  let noCss = {nocss_flag};

  function stripBridgeAndClean(docClone) {{
    const body = docClone.querySelector('body');
    if (body) {{
      body.removeAttribute('contenteditable');
    }}
    if (noCss) {{
      docClone.querySelectorAll('[style]').forEach(el => el.removeAttribute('style'));
    }}
    let htmlStr = '<!DOCTYPE html>\\n' + docClone.outerHTML;
    htmlStr = htmlStr.replace(/<!-- DOC2HTML_BRIDGE_START -->[\\s\\S]*?<!-- DOC2HTML_BRIDGE_END -->/g, '');
    return htmlStr.trim() + '\\n';
  }}

  window.__emitCleanHtml = function() {{
    if (!bridge || !editable) return;
    const clone = document.documentElement.cloneNode(true);
    bridge.onHtmlEdited(stripBridgeAndClean(clone));
  }};

  window.__setDocEditable = function(isEd, isNoCss) {{
    editable = !!isEd;
    noCss = !!isNoCss;
    if (document.body) {{
      document.body.contentEditable = editable ? 'true' : 'false';
    }}
  }};

  function init() {{
    if (typeof QWebChannel !== 'undefined' && window.qt && qt.webChannelTransport) {{
      new QWebChannel(qt.webChannelTransport, function(channel) {{
        bridge = channel.objects.docBridge;
      }});
    }}
    if (document.body) {{
      document.body.contentEditable = editable ? 'true' : 'false';
      document.body.addEventListener('input', function() {{
        if (!editable) return;
        clearTimeout(timer);
        timer = setTimeout(window.__emitCleanHtml, 250);
      }});
    }}
  }}

  if (document.readyState === 'loading') {{
    document.addEventListener('DOMContentLoaded', init);
  }} else {{
    init();
  }}
}})();
</script>
{_BRIDGE_MARKER_END}"""

        if "</body>" in raw_html.lower():
            return re.sub(r"</body>", lambda m: bridge_script + "\n" + m.group(0), raw_html, count=1, flags=re.IGNORECASE)
        return raw_html + "\n" + bridge_script

    def _handle_bridge_html(self, html_text: str) -> None:
        cleaned = re.sub(
            rf"{re.escape(_BRIDGE_MARKER_START)}[\s\S]*?{re.escape(_BRIDGE_MARKER_END)}",
            "",
            html_text,
        ).strip() + "\n"
        self.htmlEdited.emit(cleaned)