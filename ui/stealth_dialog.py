from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QVBoxLayout,
)

from converter.kntt_renderer import StealthOptions


class StealthOptionsDialog(QDialog):
    def __init__(self, options: StealthOptions, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Stealth Mode Options (SGK Tin học 12 KNTT)")
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)

        grp = QGroupBox("Stealth Output Features", self)
        grp_layout = QVBoxLayout(grp)

        self.chk_rgb = QCheckBox("Use rgb(R,G,B) instead of hex colors (CSS properties)", grp)
        self.chk_rgb.setChecked(options.use_rgb)
        grp_layout.addWidget(self.chk_rgb)

        self.chk_p_style_color = QCheckBox(
            'Use style="color: ..." on <p> tag instead of <font> tags', grp
        )
        self.chk_p_style_color.setChecked(options.use_p_style_color)
        grp_layout.addWidget(self.chk_p_style_color)

        self.chk_font_family = QCheckBox(
            'Replace <font face="..."> with CSS font-family', grp
        )
        self.chk_font_family.setChecked(options.font_family_over_face)
        grp_layout.addWidget(self.chk_font_family)

        self.chk_strip_base_font = QCheckBox(
            'Strip document base font wrapper (<body style="font-family: ..."> / <font>)', grp
        )
        self.chk_strip_base_font.setChecked(options.strip_doc_base_font)
        grp_layout.addWidget(self.chk_strip_base_font)

        self.chk_strip_font_settings = QCheckBox(
            "Strip all font settings (font-family, font-size, <font face/size> — browser default)",
            grp,
        )
        self.chk_strip_font_settings.setChecked(options.strip_font_settings)
        grp_layout.addWidget(self.chk_strip_font_settings)

        self.chk_strip_alt = QCheckBox('Strip alt="..." attributes from <img> tags', grp)
        self.chk_strip_alt.setChecked(options.strip_alt)
        grp_layout.addWidget(self.chk_strip_alt)

        self.chk_strip_align = QCheckBox('Strip align="..." / text-align attributes', grp)
        self.chk_strip_align.setChecked(options.strip_align)
        grp_layout.addWidget(self.chk_strip_align)

        self.chk_strip_cell_width = QCheckBox('Strip width="..." attributes from table cells (<td> / <th>)', grp)
        self.chk_strip_cell_width.setChecked(options.strip_cell_width)
        grp_layout.addWidget(self.chk_strip_cell_width)

        self.chk_strip_cellpad = QCheckBox(
            'Strip cellpadding="..." and cellspacing="..." from <table>', grp
        )
        self.chk_strip_cellpad.setChecked(options.strip_cellpadding_cellspacing)
        grp_layout.addWidget(self.chk_strip_cellpad)

        self.chk_table_pct = QCheckBox(
            "Convert table width and height to percent (%)", grp
        )
        self.chk_table_pct.setChecked(options.table_width_height_percent)
        grp_layout.addWidget(self.chk_table_pct)

        self.chk_strip_link_color = QCheckBox(
            "Strip color styling from hyperlink (<a>) text", grp
        )
        self.chk_strip_link_color.setChecked(options.strip_link_color)
        grp_layout.addWidget(self.chk_strip_link_color)

        self.chk_kntt_css = QCheckBox(
            "Use SGK Tin học 12 (KNTT) CSS syntax (Bài 13–17: <style>, Box Model, Selectors)",
            grp,
        )
        self.chk_kntt_css.setChecked(options.kntt_css_mode)
        grp_layout.addWidget(self.chk_kntt_css)

        self.chk_randomize = QCheckBox(
            "Randomize tag, attribute, style order, and newlines per export", grp
        )
        self.chk_randomize.setChecked(options.randomize)
        grp_layout.addWidget(self.chk_randomize)

        layout.addWidget(grp)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_options(self) -> StealthOptions:
        return StealthOptions(
            use_rgb=self.chk_rgb.isChecked(),
            randomize=self.chk_randomize.isChecked(),
            use_p_style_color=self.chk_p_style_color.isChecked(),
            font_family_over_face=self.chk_font_family.isChecked(),
            strip_alt=self.chk_strip_alt.isChecked(),
            strip_align=self.chk_strip_align.isChecked(),
            strip_cell_width=self.chk_strip_cell_width.isChecked(),
            strip_doc_base_font=self.chk_strip_base_font.isChecked(),
            strip_cellpadding_cellspacing=self.chk_strip_cellpad.isChecked(),
            table_width_height_percent=self.chk_table_pct.isChecked(),
            strip_link_color=self.chk_strip_link_color.isChecked(),
            kntt_css_mode=self.chk_kntt_css.isChecked(),
            strip_font_settings=self.chk_strip_font_settings.isChecked(),
        )
