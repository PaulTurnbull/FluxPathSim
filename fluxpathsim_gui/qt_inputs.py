"""Input pane (WP22): design name, the five input tabs, derived values with override check boxes, run settings.

A thin Qt layer over :class:`fluxpathsim_gui.viewmodel.MainViewModel`: every widget edit calls the view-model, and the
widgets are refreshed from the view-model's field states when it emits ``fields`` / ``derived`` / ``validation``.
No physics and no validation logic here.
"""

from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from . import row_style as RS
from .run import GRID_CHOICES, N_THETA_CHOICES

Qt = QtCore.Qt

ERROR_COLOUR = "#c62828"
WARNING_COLOUR = "#b07800"
AUTO_STYLE = "QLineEdit { color: #6b6b6b; background: #f1f1ef; }"
ERROR_STYLE = f"QLineEdit, QComboBox {{ border: 1.5px solid {ERROR_COLOUR}; border-radius: 2px; }}"
WARNING_STYLE = f"QLineEdit, QComboBox {{ border: 1.5px solid {WARNING_COLOUR}; border-radius: 2px; }}"
FLASH_STYLE = "QLineEdit, QComboBox { background: #fff3c4; }"
#: drawing aid (Paul, 2026-11-21): an input whose change can fix an error that stops the drawing (the error itself is
#: on another field, shown with ERROR_STYLE): dashed red border on a pale red ground, and a marker on the label
RELATED_COLOUR = "#ad1457"
RELATED_STYLE = (f"QLineEdit, QComboBox {{ border: 1.5px dashed {RELATED_COLOUR}; border-radius: 2px; "
                 "background: #fdecef; }")
RELATED_MARK = f'<span style="color:{RELATED_COLOUR}">\u25b8 </span>'


def _setup_grid(grid) -> None:
    """Input grid columns (WP42, D136): label, field, unit and Override as narrow as their contents, spare width in
    a last empty column, so a label sits next to its field."""
    for col, stretch in enumerate(RS.STRETCH):
        grid.setColumnStretch(col, stretch)
    grid.setHorizontalSpacing(RS.LABEL_GAP_PX)


def _bold_width(label, text: str) -> int:
    """Width of ``text`` in the label's font made bold (0 if it cannot be measured)."""
    try:
        f = QtGui.QFont(label.font())
        f.setBold(True)
        return int(QtGui.QFontMetrics(f).horizontalAdvance(text))
    except (TypeError, ValueError, AttributeError):
        return 0


def _field_width(editor) -> int:
    try:
        return int(editor.sizeHint().width())
    except (TypeError, ValueError, AttributeError):
        return 0


def _clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.deleteLater()


class FieldRow:
    """One input: label, editor (line edit or combo box), unit, optional Override check box, message line."""

    def __init__(self, vm, spec, grid: QtWidgets.QGridLayout, row: int, parent: QtWidgets.QWidget):
        self.vm, self.spec, self.path = vm, spec, spec.path
        self._style = ""
        numeric = spec.kind in ("float", "int", "float_list")        # symbols only where they add something (CP9)
        self._label_text = (f"{spec.label}  <i>{spec.symbol}</i>" if numeric and spec.symbol not in ("-", spec.label)
                            else spec.label)
        self._marked = False
        self.index = row // 2                        # row number on its tab: shading alternates (WP42, D136)
        self.editing = False
        self.band = QtWidgets.QFrame(parent)         # background behind label, field, unit, override and message
        self.band.setObjectName("rowBand")
        self.band.setStyleSheet("QFrame#rowBand { " + RS.band_style(self.index) + " }")
        grid.addWidget(self.band, row, 0, 2, RS.N_COLUMNS)
        self.label = QtWidgets.QLabel(self._label_text, parent)
        self.label.setTextFormat(Qt.TextFormat.RichText)
        self.label.setWordWrap(True)
        self.label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.plain_label = spec.label + ("  " + spec.symbol if numeric and spec.symbol not in ("-", spec.label) else "")
        if spec.kind == "choice":
            self.editor = QtWidgets.QComboBox(parent)
            for value, text in spec.choices:
                self.editor.addItem(text, value)
            self.editor.activated.connect(self._on_choice)
            self.editor.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToContents)   # no clipped text
        else:
            self.editor = QtWidgets.QLineEdit(parent)
            self.editor.textEdited.connect(self._on_text)
            self.editor.editingFinished.connect(self._on_finished)
            if spec.kind in ("float", "int"):
                self.editor.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.editor.setMinimumWidth(90)
        if getattr(spec, "computed", False):         # calculated from other inputs (the air gap, D129)
            self.editor.setReadOnly(True)
            self.editor.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.unit = QtWidgets.QLabel("", parent)
        self.unit.setMinimumWidth(44)
        self.override = None
        if spec.auto:
            self.override = QtWidgets.QCheckBox("Override", parent)
            self.override.setToolTip("Tick to enter your own value; untick to use the derived value.")
            self.override.toggled.connect(self._on_override)
        self.message = QtWidgets.QLabel("", parent)
        self.message.setWordWrap(True)
        self.message.setVisible(False)
        grid.addWidget(self.label, row, 0)
        grid.addWidget(self.editor, row, 1)
        grid.addWidget(self.unit, row, 2)
        if self.override is not None:
            grid.addWidget(self.override, row, 3)
        grid.addWidget(self.message, row + 1, 0, 1, 4)

    # ---- edits -> view-model ----------------------------------------------------------------------------
    def _on_text(self, text: str) -> None:
        self.vm.set_text(self.path, text)

    def _on_finished(self) -> None:
        self.refresh(force=True)

    def _on_choice(self, index: int) -> None:
        self.vm.set_value(self.path, self.editor.itemData(index))

    def _on_override(self, checked: bool) -> None:
        if self.vm.field(self.path).auto == (not checked):
            return                                   # already in that state (refresh set the box)
        self.vm.set_override(self.path, checked)

    # ---- view-model -> widgets --------------------------------------------------------------------------
    def refresh(self, force: bool = False) -> None:
        st = self.vm.field(self.path)
        ed = self.editor
        if isinstance(ed, QtWidgets.QComboBox):
            idx = ed.findText(st.text)
            if idx >= 0 and idx != ed.currentIndex():
                ed.setCurrentIndex(idx)
        elif ed.text() != st.text and (force or not ed.hasFocus()):
            ed.setText(st.text)
        ed.setEnabled(st.enabled)
        self.unit.setText("" if st.unit in ("-", "") else st.unit)
        if self.override is not None:
            ed.setReadOnly(bool(st.auto))
            blocked = self.override.blockSignals(True)
            self.override.setChecked(st.auto is False)
            self.override.blockSignals(blocked)
        related = getattr(st, "blocking", "") == "related"
        hint = getattr(st, "hint", "")
        style = ERROR_STYLE if st.error else (RELATED_STYLE if related else (WARNING_STYLE if st.warnings else ""))
        if st.auto or getattr(self.spec, "computed", False):
            style = AUTO_STYLE + style
        if style != self._style:
            ed.setStyleSheet(style)
            self._style = style
        if related != self._marked:                  # marker on the label of an input that can fix the drawing
            self._marked = related
            self._render_label()
        msg = st.error or "; ".join(st.warnings)
        if st.error:
            lines = [f'<span style="color:{ERROR_COLOUR}; font-size:small">{msg}</span>']
            if hint:                                 # the other inputs that can fix it
                lines.append(f'<span style="color:{RELATED_COLOUR}; font-size:small">{hint}</span>')
            self.message.setText("<br>".join(lines))
        elif related:                                # short line here, the full message in the tooltip
            self.message.setText(f'<span style="color:{RELATED_COLOUR}; font-size:small">'
                                 f'{hint.split(": ", 1)[0]}</span>')
        elif msg:
            self.message.setText(f'<span style="color:{WARNING_COLOUR}; font-size:small">{msg}</span>')
        self.message.setVisible(bool(msg or related))
        tip = self.vm.tooltip(self.path)
        extra = "\n\n".join(t for t in (msg, hint) if t)
        ed.setToolTip(tip + (f"\n\n{extra}" if extra else ""))
        self.label.setToolTip(tip + (f"\n\n{hint}" if related else ""))

    def _render_label(self) -> None:
        self.label.setText(RS.label_html(self._label_text, self.editing, RELATED_MARK if self._marked else ""))

    def set_editing(self, on: bool) -> None:
        """Highlight the row while its field has the keyboard focus (tinted band, bold label; WP42, D136)."""
        on = bool(on)
        if on == self.editing:
            return
        self.editing = on
        self.band.setStyleSheet("QFrame#rowBand { " + RS.band_style(self.index, on) + " }")
        self._render_label()

    def flash(self) -> None:
        """Briefly highlight the editor (after a click on the geometry)."""
        self.editor.setStyleSheet(FLASH_STYLE)

        def restore():
            try:
                self.editor.setStyleSheet(self._style)
            except RuntimeError:                     # the tab was rebuilt meanwhile (widget deleted)
                pass
        QtCore.QTimer.singleShot(1200, restore)


class InputTab(QtWidgets.QScrollArea):
    """One input tab: inputs, then a Derived group (override rows + read-only values)."""

    def __init__(self, vm, tab_spec, parent=None):
        super().__init__(parent)
        self.vm, self.key = vm, tab_spec.key
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        body = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(body)
        self.top = QtWidgets.QHBoxLayout()            # tab-specific buttons (Winding wizard..., D104)
        outer.addLayout(self.top)
        grid = QtWidgets.QGridLayout()
        _setup_grid(grid)
        self.grids = [grid]
        self.rows: dict[str, FieldRow] = {}
        r = 0
        for f in tab_spec.inputs():
            self.rows[f.path] = FieldRow(vm, f, grid, r, body)
            r += 2
        outer.addLayout(grid)

        box = QtWidgets.QGroupBox("Derived values")
        box_layout = QtWidgets.QVBoxLayout(box)
        ogrid = QtWidgets.QGridLayout()
        _setup_grid(ogrid)
        self.grids.append(ogrid)
        r = 0
        for f in tab_spec.overrides():
            self.rows[f.path] = FieldRow(vm, f, ogrid, r, box)
            r += 2
        box_layout.addLayout(ogrid)
        self.derived_grid = QtWidgets.QGridLayout()
        _setup_grid(self.derived_grid)
        self.grids.append(self.derived_grid)
        box_layout.addLayout(self.derived_grid)
        outer.addWidget(box)
        self.extra = QtWidgets.QVBoxLayout()          # run settings on the Operating tab
        outer.addLayout(self.extra)
        outer.addStretch(1)
        self.setWidget(body)

    def refresh_fields(self) -> None:
        for row in self.rows.values():
            row.refresh()

    def refresh_derived(self) -> None:
        _clear_layout(self.derived_grid)
        rows = self.vm.derived_rows(self.key)
        if not rows:
            lbl = QtWidgets.QLabel("<i>Available when the inputs are complete and valid.</i>")
            lbl.setStyleSheet("color: #6b6b6b")
            self.derived_grid.addWidget(lbl, 0, 0, 1, 3)
            return
        for i, (label, value, unit, note) in enumerate(rows):
            band = QtWidgets.QFrame()
            band.setObjectName("rowBand")
            band.setStyleSheet("QFrame#rowBand { " + RS.band_style(i) + " }")
            self.derived_grid.addWidget(band, i, 0, 1, 3)
            a = QtWidgets.QLabel(label)
            a.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            b = QtWidgets.QLabel(value)
            b.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            b.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            c = QtWidgets.QLabel(unit)
            for w in (a, b, c):
                w.setStyleSheet("color: #4a4a48")
                if note:
                    w.setToolTip(note)
            self.derived_grid.addWidget(a, i, 0)
            self.derived_grid.addWidget(b, i, 1)
            self.derived_grid.addWidget(c, i, 2)


class RunSettingsBox(QtWidgets.QGroupBox):
    """Flux-map grid, rotor positions, efficiency map, back-EMF speed (user preferences, not saved in the design)."""

    def __init__(self, vm, parent=None):
        super().__init__("Run settings (saved as your preferences)", parent)
        self.vm = vm
        form = QtWidgets.QFormLayout(self)
        self.grid = QtWidgets.QComboBox()
        for g in GRID_CHOICES:
            self.grid.addItem(f"{g} x {g}", g)
        self.grid.setToolTip("Flux-map grid in id and iq (default 21 x 21; finer is slower).")
        self.theta = QtWidgets.QComboBox()
        for n in N_THETA_CHOICES:
            self.theta.addItem(str(n), n)
        self.theta.setToolTip("Rotor positions averaged over the dq ripple period (odd counts only; default 5).")
        self.spm = QtWidgets.QCheckBox("Small flux map for surface magnets (5 x 7, about 1 s)")
        self.spm.setToolTip("Surface-magnet rotors only: a 5 x 7 grid in place of the grid above (WP36b, D127; within "
                            "0.1 % of 21 x 21 on the Ref-S servo). Interior-magnet rotors always use the grid above.")
        self.eff = QtWidgets.QCheckBox("Efficiency and loss maps")
        self.eff.setToolTip("Efficiency and losses at minimum current over the whole region under the torque-speed "
                            "curve (D135). Coarse: under a second; fine: a few seconds.")
        self.eff_res = QtWidgets.QComboBox()
        self.eff_res.addItem("Coarse (20 x 20)", False)
        self.eff_res.addItem("Fine (50 x 50)", True)
        self.eff_res.setToolTip("Resolution of the efficiency and loss maps (speeds x torque levels).")
        self.emf = QtWidgets.QSpinBox()
        self.emf.setRange(1, 100000)
        self.emf.setSingleStep(500)
        self.emf.setSuffix(" rpm")
        self.emf.setToolTip("Speed at which the no-load back-EMF is reported.")
        form.addRow("Flux-map grid", self.grid)
        form.addRow("Rotor positions", self.theta)
        form.addRow("", self.spm)
        form.addRow("", self.eff)
        form.addRow("Map resolution", self.eff_res)
        form.addRow("Back-EMF speed", self.emf)
        self.grid.activated.connect(lambda i: vm.set_run_setting("grid_points", self.grid.itemData(i)))
        self.theta.activated.connect(lambda i: vm.set_run_setting("n_theta", self.theta.itemData(i)))
        self.spm.toggled.connect(lambda on: vm.set_run_setting("spm_small_map", bool(on)))
        self.eff.toggled.connect(lambda on: vm.set_run_setting("efficiency_map", bool(on)))
        self.eff_res.activated.connect(lambda i: vm.set_run_setting("eff_map_fine", bool(self.eff_res.itemData(i))))
        self.emf.valueChanged.connect(lambda v: vm.set_run_setting("back_emf_rpm", float(v)))
        self.refresh()

    def refresh(self) -> None:
        s = self.vm.run_settings
        for w, val in ((self.grid, s.grid_points), (self.theta, s.n_theta), (self.eff_res, s.eff_map_fine)):
            i = w.findData(val)
            if i >= 0 and i != w.currentIndex():
                w.setCurrentIndex(i)
        for w, setter, val in ((self.spm, "setChecked", s.spm_small_map), (self.eff, "setChecked", s.efficiency_map), (self.emf, "setValue",
                                                                             int(round(s.back_emf_rpm)))):
            blocked = w.blockSignals(True)
            getattr(w, setter)(val)
            w.blockSignals(blocked)


class InputPane(QtWidgets.QWidget):
    """Left pane: design name and description, then the input tabs."""

    def __init__(self, vm, parent=None):
        super().__init__(parent)
        self.vm = vm
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        title = QtWidgets.QLabel("<b>Inputs</b>")
        lay.addWidget(title)
        head = QtWidgets.QGridLayout()
        for col, stretch in enumerate(RS.HEADER_STRETCH):     # Name / Description: the text box takes the width
            head.setColumnStretch(col, stretch)
        self.header_rows = {}
        for i, spec in enumerate(vm.header_fields()[:2]):         # name, description
            self.header_rows[spec.path] = FieldRow(vm, spec, head, 2 * i, self)
        lay.addLayout(head)
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setDocumentMode(True)
        lay.addWidget(self.tabs, 1)
        self.tab_widgets: dict[str, InputTab] = {}
        self.run_box = None
        self.on_wizard = None                       # set by the main window: opens the winding wizard (D104)
        self.wizard_btn = None
        self.rebuild()
        app = QtWidgets.QApplication.instance()
        if app is not None:                          # highlight the row being edited (WP42, D136)
            app.focusChanged.connect(self.focus_changed)

    def rebuild(self) -> None:
        """(Re)create the tabs (new document, rotor topology switch); keeps the current tab."""
        current = self.tabs.currentIndex()
        self.tabs.clear()
        for w in self.tab_widgets.values():
            w.deleteLater()
        self.tab_widgets = {}
        for key, spec in self.vm.tabs().items():
            tab = InputTab(self.vm, spec)
            self.tab_widgets[key] = tab
            self.tabs.addTab(tab, spec.title)
        self.run_box = RunSettingsBox(self.vm)
        self.tab_widgets["operating"].extra.addWidget(self.run_box)
        self.wizard_btn = QtWidgets.QPushButton("Winding wizard...")
        self.wizard_btn.setToolTip("Work out Nph from turns per coil, parallel paths, conductors per slot and the "
                                   "wire; reverse-engineering choices and the winding diagram (also Tools menu).")
        self.wizard_btn.clicked.connect(self.open_wizard)
        self.tab_widgets["winding"].top.addWidget(self.wizard_btn)
        self.tab_widgets["winding"].top.addStretch(1)
        if 0 <= current < self.tabs.count():
            self.tabs.setCurrentIndex(current)
        self.align_columns()
        self.refresh_all()

    def open_wizard(self, *_) -> None:
        if self.on_wizard is not None:
            self.on_wizard()

    def align_columns(self) -> tuple:
        """Same label and field column widths on every tab, so fields do not move when switching tabs; the label
        column fits the longest label in bold, so a highlighted label never wraps (Paul, after D136)."""
        rows = [r for t in self.tab_widgets.values() for r in t.rows.values()]
        lw, fw = RS.column_widths([_bold_width(r.label, r.plain_label) for r in rows],
                                  [_field_width(r.editor) for r in rows])
        self.column_px = (lw, fw)
        for t in self.tab_widgets.values():
            for g in t.grids:
                g.setColumnMinimumWidth(0, lw)
                g.setColumnMinimumWidth(1, fw)
        for r in rows:
            r.label.setMinimumWidth(lw)
            r.label.setMaximumWidth(lw)
            r.label.setWordWrap(_bold_width(r.label, r.plain_label) + RS.LABEL_SPARE_PX > lw)
        return lw, fw

    def all_rows(self) -> list:
        rows = list(self.header_rows.values())
        for tab in self.tab_widgets.values():
            rows += list(tab.rows.values())
        return rows

    def row_of(self, widget):
        """The input row whose field is (or contains) ``widget``, or None."""
        if widget is None:
            return None
        for row in self.all_rows():
            ed = row.editor
            if widget is ed:
                return row
            try:
                if ed.isAncestorOf(widget):
                    return row
            except (RuntimeError, TypeError):        # a deleted widget (tabs rebuilt)
                continue
        return None

    def focus_changed(self, old, new) -> None:
        """Keyboard focus moved: the row being edited is highlighted, the one left is not (WP42, D136)."""
        was, now = self.row_of(old), self.row_of(new)
        if was is not None and was is not now:
            was.set_editing(False)
        if now is not None:
            now.set_editing(True)

    def refresh_all(self) -> None:
        self.refresh_fields()
        self.refresh_derived()
        self.refresh_badges()

    def refresh_fields(self) -> None:
        for row in self.header_rows.values():
            row.refresh()
        for tab in self.tab_widgets.values():
            tab.refresh_fields()

    def refresh_derived(self) -> None:
        for tab in self.tab_widgets.values():
            tab.refresh_derived()

    def refresh_badges(self) -> None:
        style = self.style()
        icons = {"error": style.standardIcon(QtWidgets.QStyle.StandardPixmap.SP_MessageBoxCritical),
                 "warning": style.standardIcon(QtWidgets.QStyle.StandardPixmap.SP_MessageBoxWarning),
                 "hint": style.standardIcon(QtWidgets.QStyle.StandardPixmap.SP_MessageBoxInformation)}
        hint_tip = "Inputs on this tab (marked \u25b8) can fix what stops the drawing"
        for i, key in enumerate(self.tab_widgets):
            level = self.vm.tab_level(key)
            hint = self.vm.tab_hint(key)
            if hint and level != "error":            # a drawing problem matters more than a warning
                level = "hint"
            self.tabs.setTabIcon(i, icons.get(level, QtGui.QIcon()))
            tip = {"error": "This tab has errors", "warning": "This tab has warnings", "hint": hint_tip}.get(level, "")
            if hint and level == "error":
                tip += ".\n" + hint_tip
            self.tabs.setTabToolTip(i, tip)

    def refresh_run_settings(self) -> None:
        if self.run_box is not None:
            self.run_box.refresh()

    def select(self, path: str, tab: str | None) -> None:
        """Show and highlight a field (click on the geometry, double-click in the issues list)."""
        row = self.header_rows.get(path)
        current = self.tabs.currentWidget()
        if row is None and isinstance(current, InputTab) and path in current.rows:
            tab = current.key                        # shown on the open tab too (Dsi and g on the Rotor tab): stay
        if row is None and tab in self.tab_widgets:
            self.tabs.setCurrentWidget(self.tab_widgets[tab])
            row = self.tab_widgets[tab].rows.get(path)
            if row is not None:
                self.tab_widgets[tab].ensureWidgetVisible(row.editor)
        if row is not None:
            row.editor.setFocus(Qt.FocusReason.OtherFocusReason)
            row.flash()
