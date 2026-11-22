"""Advanced views and tools (WP24, spec §6.1-6.2), Qt widgets over the Qt-free modules:

* :class:`PlotButtons` — "Save plot..." (PNG / SVG / PDF) and "Copy data" (CSV to the clipboard) for any canvas.
* :class:`NetworkTab` — MEC network view (``network_view``): point (incl. any envelope point by speed), rotor
  position, colouring; hover a branch for its flux, MMF drop and flux density. A permanent Results tab.
* :class:`CompareDialog` — up to four designs (the one being edited and saved files) on one torque-speed plot,
  the summary side by side and the inputs that differ (``compare``).
* :class:`SweepDialog` — one input over a range, chosen outputs plotted (``sweep``; ``api.sweep``).
* :class:`TaskWorker` — runs a compare or sweep job on a QThread; results come back through queued signals.
"""

from __future__ import annotations

from pathlib import Path

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PySide6 import QtCore, QtGui, QtWidgets

from . import compare as C
from . import plot_export as X
from . import sweep as S
from .network_view import COLOURINGS, POINTS, NetworkView, envelope_points
from .quantities import DEFAULT_SWEEP_OUTPUTS, QUANTITIES, label_with_unit

Qt = QtCore.Qt


class TaskWorker(QtCore.QThread):
    """Runs ``job.execute(progress)`` off the GUI thread (compare and sweep jobs)."""

    progressed = QtCore.Signal(int, int)
    done = QtCore.Signal(object)

    def __init__(self, job, parent=None):
        super().__init__(parent)
        self.job = job

    def run(self) -> None:                          # worker thread
        out = self.job.execute(lambda d, t: self.progressed.emit(d, t))
        self.done.emit(out)


def copy_text(text: str) -> None:
    QtWidgets.QApplication.clipboard().setText(text)


class PlotButtons(QtWidgets.QWidget):
    """Save plot and Copy data buttons for a figure. ``data_fn()`` returns CSV text ('' when there is none)."""

    def __init__(self, figure, data_fn, name_fn=lambda: "plot", start_dir_fn=lambda: str(Path.home()), parent=None,
                 message_fn=None):
        super().__init__(parent)
        self.figure, self.data_fn, self.name_fn, self.start_dir_fn = figure, data_fn, name_fn, start_dir_fn
        self.message_fn = message_fn
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.save_btn = QtWidgets.QPushButton("Save plot...")
        self.save_btn.setToolTip("Save this plot as a PNG or SVG image, or a PDF")
        self.copy_btn = QtWidgets.QPushButton("Copy data")
        self.copy_btn.setToolTip("Copy the numbers behind this plot (CSV) to the clipboard, to paste into a spreadsheet")
        self.save_btn.clicked.connect(self.save_plot)
        self.copy_btn.clicked.connect(self.copy_data)
        lay.addWidget(self.save_btn)
        lay.addWidget(self.copy_btn)

    def _say(self, text: str) -> None:
        if self.message_fn is not None:
            self.message_fn(text)

    def save_plot(self, path=None):
        if path is None:
            start = str(Path(self.start_dir_fn()) / f"{self.name_fn()}.png")
            path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save plot", start, X.FILE_FILTER)
            if not path:
                return None
        try:
            out = X.save_figure(self.figure, path)
        except (OSError, ValueError) as e:
            QtWidgets.QMessageBox.warning(self, "Save plot", f"Could not save the plot: {e}")
            return None
        self._say(f"Saved {Path(out).name}.")
        return out

    def copy_data(self) -> str:
        text = self.data_fn() or ""
        if text:
            copy_text(text)
            self._say(f"Copied {text.count(chr(10)) - 1} rows to the clipboard.")
        else:
            self._say("No data to copy for this plot.")
        return text


def _canvas(parent):
    fig = Figure(figsize=(6, 6), layout="constrained")
    canvas = FigureCanvasQTAgg(fig)
    toolbar = NavigationToolbar2QT(canvas, parent)
    return fig, canvas, toolbar


# ---------------------------------------------------------------------------
# MEC network view
# ---------------------------------------------------------------------------

class NetworkTab(QtWidgets.QWidget):
    def __init__(self, vm, parent=None, message_fn=None):
        super().__init__(parent)
        self.vm = vm
        self.view = NetworkView()
        self.needs_draw = True
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        bar = QtWidgets.QHBoxLayout()
        self.point_box = QtWidgets.QComboBox()
        self.speed_box = QtWidgets.QComboBox()
        self.speed_box.setMaxVisibleItems(30)
        self.speed_box.setToolTip("Envelope point: maximum torque at this speed (MTPA, flux weakening or MTPV)")
        self.pos_box = QtWidgets.QComboBox()
        self.colour_box = QtWidgets.QComboBox()
        for k, v in COLOURINGS.items():
            self.colour_box.addItem(v, k)
        for w, label in ((self.point_box, "Point"), (self.speed_box, "Speed"), (self.pos_box, "Rotor position"),
                         (self.colour_box, "Colour")):
            bar.addWidget(QtWidgets.QLabel(label))
            w.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToContents)
            bar.addWidget(w)
            bar.addSpacing(10)
        bar.addStretch(1)
        self.figure, self.canvas, self.toolbar = _canvas(self)
        self.buttons = PlotButtons(self.figure, lambda: self.view.snapshot.csv_text() if self.view.snapshot else "",
                                   lambda: "mec_network", parent=self, message_fn=message_fn)
        bar.addWidget(self.buttons)
        lay.addLayout(bar)
        lay.addWidget(self.toolbar)
        lay.addWidget(self.canvas, 1)
        self.info = QtWidgets.QLabel(" ")
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color: #4a4a48")
        self.hover = QtWidgets.QLabel("Hover a branch for its flux, MMF drop and flux density.")
        self.hover.setStyleSheet("color: #1f1f1e")
        self.hover.setWordWrap(True)
        lay.addWidget(self.info)
        lay.addWidget(self.hover)
        self.point_box.activated.connect(self._pick_point)
        self.speed_box.activated.connect(self._pick_speed)
        self.pos_box.activated.connect(self._pick_position)
        self.colour_box.activated.connect(self._pick_colour)
        self.canvas.mpl_connect("motion_notify_event", self.on_move)

    def _results(self):
        return None if self.vm.stale else self.vm.results

    def _pick_point(self, i: int) -> None:
        self.view.point = self.point_box.itemData(i)
        self.draw()

    def _pick_speed(self, i: int) -> None:
        self.view.envelope_index = self.speed_box.itemData(i)
        self.draw()

    def _pick_position(self, i: int) -> None:
        self.view.position = self.pos_box.itemData(i)
        self.draw()

    def _pick_colour(self, i: int) -> None:
        self.view.colour = self.colour_box.itemData(i)
        self.draw(resolve=False)

    def _refresh_controls(self) -> None:
        self.point_box.clear()
        for k in self.view.points_available(self._results()):
            self.point_box.addItem(POINTS[k], k)
        self.point_box.setCurrentIndex(max(0, self.point_box.findData(self.view.point)))
        self.speed_box.clear()
        for k, text in envelope_points(self._results()):
            self.speed_box.addItem(text, k)
        s0 = self.view.snapshot
        if s0 is not None and s0.point == "envelope":
            from .network_view import default_envelope_index
            k = self.view.envelope_index if self.view.envelope_index is not None else \
                default_envelope_index(self._results())
            self.speed_box.setCurrentIndex(max(0, self.speed_box.findData(k)))
        self.speed_box.setEnabled(self.view.point == "envelope")
        self.pos_box.clear()
        s = self.view.snapshot
        if s is not None:
            for k, text in enumerate(self.view.positions_text()):
                self.pos_box.addItem(text, k)
            self.pos_box.setCurrentIndex(s.position_index)
        self.colour_box.setCurrentIndex(max(0, self.colour_box.findData(self.view.colour)))

    def draw(self, resolve: bool = True) -> None:
        if resolve:
            self.view.update(self.vm.doc.design, self.vm.results, self.vm.stale)
        try:
            self.view.draw(self.figure)
        except Exception as e:                      # a drawing problem must not take the window down
            from .result_plots import _message
            _message(self.figure, f"Cannot draw the network:\n{type(e).__name__}: {e}")
        self._refresh_controls()
        s = self.view.snapshot
        self.info.setText(s.info_text() if s is not None else (self.view.error or " "))
        self.canvas.draw_idle()
        self.needs_draw = False

    def on_move(self, event) -> None:
        if event.inaxes is None:
            return
        ax = event.inaxes
        x0, x1 = ax.get_xlim()
        text = self.view.hover(event.xdata, event.ydata, tol_mm=abs(x1 - x0) / 120)
        if text:
            self.hover.setText(text)


# ---------------------------------------------------------------------------
# Compare designs
# ---------------------------------------------------------------------------

def _fill_table(table, headers, rows) -> None:
    table.clear()
    table.setColumnCount(2 + len(headers))
    table.setHorizontalHeaderLabels(["Quantity", "Unit"] + list(headers))
    table.setRowCount(len(rows))
    for i, (label, unit, vals) in enumerate(rows):
        items = [QtWidgets.QTableWidgetItem(label), QtWidgets.QTableWidgetItem(unit)]
        for v in vals:
            it = QtWidgets.QTableWidgetItem(v)
            it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            items.append(it)
        for j, it in enumerate(items):
            table.setItem(i, j, it)
    table.resizeColumnsToContents()


def _table():
    t = QtWidgets.QTableWidget(0, 2)
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
    return t


class CompareDialog(QtWidgets.QDialog):
    """Non-modal: stays open beside the main window."""

    def __init__(self, main, parent=None):
        super().__init__(parent)
        self.main = main                            # MainWindow (vm, start directory, status messages)
        self.vm = main.vm
        self.cset = C.CompareSet()
        self.worker = None
        self.job = None
        self.setWindowTitle("Compare designs")
        self.resize(1200, 800)
        outer = QtWidgets.QHBoxLayout(self)
        left = QtWidgets.QVBoxLayout()
        left.addWidget(QtWidgets.QLabel(f"<b>Designs</b> (up to {C.MAX_DESIGNS})"))
        self.list = QtWidgets.QListWidget()
        left.addWidget(self.list, 1)
        self.add_current_btn = QtWidgets.QPushButton("Add the current design")
        self.add_file_btn = QtWidgets.QPushButton("Add saved designs...")
        self.remove_btn = QtWidgets.QPushButton("Remove")
        self.run_btn = QtWidgets.QPushButton("Run comparison")
        self.cancel_btn = QtWidgets.QPushButton("Cancel")
        self.progress = QtWidgets.QProgressBar()
        self.progress.setVisible(False)
        for w in (self.add_current_btn, self.add_file_btn, self.remove_btn, self.run_btn, self.cancel_btn,
                  self.progress):
            left.addWidget(w)
        note = QtWidgets.QLabel("Runs use the run settings of the Operating tab (without the efficiency map); "
                                "flux maps already computed are reused.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #6b6b6b")
        left.addWidget(note)
        lw = QtWidgets.QWidget()
        lw.setLayout(left)
        lw.setMaximumWidth(320)
        outer.addWidget(lw)
        self.tabs = QtWidgets.QTabWidget()
        plot = QtWidgets.QWidget()
        pl = QtWidgets.QVBoxLayout(plot)
        self.figure, self.canvas, self.toolbar = _canvas(plot)
        self.buttons = PlotButtons(self.figure, lambda: self.cset.csv_text(self.vm.length_unit),
                                   lambda: "compare_designs", self.main._start_dir, parent=plot,
                                   message_fn=self.main.statusBar().showMessage)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(self.toolbar)
        top.addStretch(1)
        top.addWidget(self.buttons)
        pl.addLayout(top)
        pl.addWidget(self.canvas, 1)
        self.table = _table()
        self.diff = _table()
        self.tabs.addTab(plot, "Torque-speed")
        self.tabs.addTab(self.table, "Summary")
        self.tabs.addTab(self.diff, "Inputs that differ")
        outer.addWidget(self.tabs, 1)
        self.add_current_btn.clicked.connect(self.add_current)
        self.add_file_btn.clicked.connect(self.add_files)
        self.remove_btn.clicked.connect(self.remove_selected)
        self.run_btn.clicked.connect(self.run)
        self.cancel_btn.clicked.connect(self.cancel)
        self.refresh()

    def _error(self, text: str) -> None:
        QtWidgets.QMessageBox.warning(self, "Compare designs", text)

    def add_current(self) -> None:
        vm = self.vm
        res = vm.results if (vm.results is not None and not vm.stale) else None
        try:
            self.cset.add_design(vm.doc.design, "current design", res)
        except C.CompareError as e:
            self._error(str(e))
        self.refresh()

    def add_files(self, paths=None) -> None:
        if paths is None:
            paths, _ = QtWidgets.QFileDialog.getOpenFileNames(self, "Add saved designs", self.main._start_dir(),
                                                              "FluxPathSim designs (*.ipm.json);;All files (*)")
        for p in paths or []:
            try:
                self.cset.add_file(p)
            except C.CompareError as e:
                self._error(str(e))
                break
        self.refresh()

    def remove_selected(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self.cset.entries) and self.worker is None:
            self.cset.remove(row)
        self.refresh()

    def run(self) -> None:
        if self.worker is not None:
            return
        self.job = self.cset.job(self.vm.run_settings)
        if self.job is None:
            self.refresh()
            return
        self.progress.setRange(0, len(self.job.designs))
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.worker = TaskWorker(self.job, self)
        self.worker.progressed.connect(self._on_progress)
        self.worker.done.connect(self._on_done)
        self.worker.start()
        self.refresh()

    def cancel(self) -> None:
        if self.job is not None:
            self.job.cancel()

    @QtCore.Slot(int, int)
    def _on_progress(self, done: int, total: int) -> None:
        self.progress.setRange(0, max(total, 1))
        self.progress.setValue(done)

    @QtCore.Slot(object)
    def _on_done(self, outcome) -> None:
        self.cset.apply(outcome)
        if self.worker is not None:
            self.worker.wait()
            self.worker.deleteLater()
        self.worker = self.job = None
        self.progress.setVisible(False)
        self.refresh()

    def refresh(self) -> None:
        busy = self.worker is not None
        self.list.clear()
        for e in self.cset.entries:
            state = "results" if e.results is not None else ("not run: " + e.error if e.error else "to run")
            it = QtWidgets.QListWidgetItem(f"{e.label}\n   {Path(e.source).name if e.source != 'current design' else e.source}"
                                           f" - {state}")
            it.setToolTip(e.error or e.source)
            self.list.addItem(it)
        self.add_current_btn.setEnabled(not busy and not self.cset.full and self.vm.doc.design is not None)
        self.add_file_btn.setEnabled(not busy and not self.cset.full)
        self.remove_btn.setEnabled(not busy and bool(self.cset.entries))
        self.run_btn.setEnabled(not busy and bool(self.cset.needs_run()))
        self.cancel_btn.setEnabled(busy)
        C.plot_compare(self.figure, self.cset)
        self.canvas.draw_idle()
        _fill_table(self.table, self.cset.headers(), self.cset.table_rows())
        _fill_table(self.diff, self.cset.headers(), self.cset.difference_rows(self.vm.length_unit))

    def closeEvent(self, event) -> None:            # noqa: N802
        self.cancel()
        if self.worker is not None:
            self.worker.wait(60000)
        event.accept()


# ---------------------------------------------------------------------------
# 1-D sweep
# ---------------------------------------------------------------------------

class SweepDialog(QtWidgets.QDialog):
    def __init__(self, main, parent=None):
        super().__init__(parent)
        self.main, self.vm = main, main.vm
        self.result = None
        self.param = None
        self.worker = self.job = None
        self.setWindowTitle("Parameter sweep")
        self.resize(1100, 760)
        outer = QtWidgets.QHBoxLayout(self)
        form = QtWidgets.QFormLayout()
        self.group_box = QtWidgets.QComboBox()
        self.param_box = QtWidgets.QComboBox()
        self.param_box.setMaxVisibleItems(30)
        self.start = QtWidgets.QLineEdit()
        self.stop = QtWidgets.QLineEdit()
        self.steps = QtWidgets.QSpinBox()
        self.steps.setRange(2, S.MAX_STEPS)
        self.steps.setValue(5)
        self.out_boxes = [QtWidgets.QComboBox() for _ in range(3)]
        for k, box in enumerate(self.out_boxes):
            if k:
                box.addItem("(none)", None)
            for key in QUANTITIES:
                box.addItem(label_with_unit(key), key)
        self.out_boxes[0].setCurrentIndex(self.out_boxes[0].findData(DEFAULT_SWEEP_OUTPUTS[0]))
        self.out_boxes[1].setCurrentIndex(self.out_boxes[1].findData(DEFAULT_SWEEP_OUTPUTS[1]))
        self.out_boxes[2].setCurrentIndex(self.out_boxes[2].findData(DEFAULT_SWEEP_OUTPUTS[2]))
        form.addRow("Group", self.group_box)
        form.addRow("Input", self.param_box)
        form.addRow("From", self.start)
        form.addRow("To", self.stop)
        form.addRow("Steps", self.steps)
        for k, box in enumerate(self.out_boxes):
            form.addRow(f"Output {k + 1}", box)
        self.run_btn = QtWidgets.QPushButton("Run sweep")
        self.cancel_btn = QtWidgets.QPushButton("Cancel")
        self.progress = QtWidgets.QProgressBar()
        self.progress.setVisible(False)
        self.note = QtWidgets.QLabel("Each value is a full run with the run settings of the Operating tab (without the "
                                     "efficiency map). Operating and loss inputs reuse the flux maps (about 2 s a "
                                     "point); geometry, winding and material inputs compute new maps (about 8-10 s a "
                                     "point at the default 21 x 21 grid). Values that give an invalid geometry are "
                                     "listed under the plot.")
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color: #6b6b6b")
        self.msg = QtWidgets.QLabel("")
        self.msg.setWordWrap(True)
        self.msg.setStyleSheet("color: #c62828")
        side = QtWidgets.QVBoxLayout()
        side.addLayout(form)
        for w in (self.run_btn, self.cancel_btn, self.progress, self.msg, self.note):
            side.addWidget(w)
        side.addStretch(1)
        sw = QtWidgets.QWidget()
        sw.setLayout(side)
        sw.setMaximumWidth(360)
        outer.addWidget(sw)
        right = QtWidgets.QVBoxLayout()
        self.figure, self.canvas, self.toolbar = _canvas(self)
        self.buttons = PlotButtons(self.figure, self.csv, lambda: "sweep", self.main._start_dir, parent=self,
                                   message_fn=self.main.statusBar().showMessage)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(self.toolbar)
        top.addStretch(1)
        top.addWidget(self.buttons)
        right.addLayout(top)
        right.addWidget(self.canvas, 1)
        outer.addLayout(right, 1)
        self.group_box.activated.connect(lambda i: self._fill_inputs())
        self.param_box.activated.connect(self._param_changed)
        for box in self.out_boxes:
            box.activated.connect(lambda i: self.redraw())
        self.run_btn.clicked.connect(self.run)
        self.cancel_btn.clicked.connect(self.cancel)
        self.reload_parameters()

    def reload_parameters(self) -> None:
        """Inputs of the current design by tab (call when the dialog is shown again). Opens on the rotor magnet
        placement inputs (Paul: the stator is fixed early; magnet depth, V angle and fill are tuned)."""
        cur = self.param_box.currentData()
        plist = S.sweep_parameters(self.vm.doc, self.vm.length_unit)
        self.params = {p.path: p for p in plist}
        self.groups = S.sweep_groups(plist)
        if cur not in self.params:
            cur = next((k for k in S.DEFAULT_PARAMETERS if k in self.params), plist[0].path if plist else None)
        self.group_box.clear()
        for g in self.groups:
            self.group_box.addItem(g, g)
        if cur is not None:
            self.group_box.setCurrentIndex(max(0, self.group_box.findData(self.params[cur].group)))
        self._fill_inputs(cur)
        self.refresh_state()

    def _fill_inputs(self, select=None) -> None:
        g = self.group_box.currentData()
        self.param_box.clear()
        for p in self.groups.get(g, []):
            self.param_box.addItem(p.title(), p.path)
        i = self.param_box.findData(select) if select else 0
        self.param_box.setCurrentIndex(max(0, i))
        self._param_changed(self.param_box.currentIndex())

    def _param_changed(self, i: int) -> None:
        p = self.params.get(self.param_box.itemData(i))
        if p is None:
            return
        if p.current is not None:
            lo, hi = (p.current * 0.8, p.current * 1.2) if p.kind == "float" else (p.current - 2, p.current + 2)
            from .units import fmt_number
            self.start.setText(fmt_number(lo, 4) if p.kind == "float" else str(int(lo)))
            self.stop.setText(fmt_number(hi, 4) if p.kind == "float" else str(int(hi)))

    def outputs(self) -> list:
        return [b.currentData() for b in self.out_boxes if b.currentData()]

    def csv(self) -> str:
        if self.result is None or self.param is None:
            return ""
        return S.csv_text(self.result, self.param, None, self.vm.length_unit)

    def redraw(self) -> None:
        S.plot_sweep(self.figure, self.result, self.param, self.outputs(), self.vm.length_unit, self.vm.doc.name)
        self.canvas.draw_idle()

    def refresh_state(self) -> None:
        busy = self.worker is not None
        self.run_btn.setEnabled(not busy and self.vm.doc.design is not None and not self.vm.run.busy)
        self.cancel_btn.setEnabled(busy)
        self.param_box.setEnabled(not busy)
        self.group_box.setEnabled(not busy)
        if self.vm.doc.design is None:
            self.msg.setText("The design has entry errors; fix them before sweeping.")

    def run(self) -> None:
        if self.worker is not None:
            return
        p = self.params.get(self.param_box.currentData())
        try:
            vals = S.sweep_values(p, float(self.start.text()), float(self.stop.text()), self.steps.value(),
                                  self.vm.length_unit)
        except (TypeError, ValueError) as e:
            self.msg.setText(str(e) if "could not convert" not in str(e) else "Enter numbers for From and To.")
            return
        self.msg.setText("")
        self.param = p
        self.job = S.SweepJob(self.vm.doc.design.model_copy(deep=True), p, vals, self.vm.run_settings,
                              self.vm.length_unit)
        self.progress.setRange(0, len(vals))
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.worker = TaskWorker(self.job, self)
        self.worker.progressed.connect(self._on_progress)
        self.worker.done.connect(self._on_done)
        self.worker.start()
        self.refresh_state()

    def cancel(self) -> None:
        if self.job is not None:
            self.job.cancel()

    @QtCore.Slot(int, int)
    def _on_progress(self, done: int, total: int) -> None:
        self.progress.setValue(done)

    @QtCore.Slot(object)
    def _on_done(self, outcome) -> None:
        self.result = outcome.result
        if outcome.status == "cancelled":
            self.msg.setText(f"Cancelled after {len(self.result.values)} of {len(self.job.values)} values.")
        if self.worker is not None:
            self.worker.wait()
            self.worker.deleteLater()
        self.worker = self.job = None
        self.progress.setVisible(False)
        self.redraw()
        self.refresh_state()

    def closeEvent(self, event) -> None:            # noqa: N802
        self.cancel()
        if self.worker is not None:
            self.worker.wait(60000)
        event.accept()


# ---------------------------------------------------------------------------
# File > Export FEMM model... (WP29)
# ---------------------------------------------------------------------------

class FemmExportDialog(QtWidgets.QDialog):
    """Modal: operating point, currents (A rms), rotor angle, mesh, file; the export runs on a worker thread."""

    def __init__(self, main, parent=None):
        from . import femm_export as FX
        super().__init__(parent)
        self.FX = FX
        self.main = main
        self.vm = main.vm
        self.form = FX.FemmExportForm()
        self.worker = None
        self.outcome = None
        self.setWindowTitle("Export FEMM model")
        lay = QtWidgets.QVBoxLayout(self)
        f = QtWidgets.QFormLayout()
        self.point_box = QtWidgets.QComboBox()
        for key, label in FX.POINT_CHOICES:
            self.point_box.addItem(label, key)
        self.point_note = QtWidgets.QLabel("")
        self.point_note.setStyleSheet("color: #6b6b6b")
        f.addRow("Operating point", self.point_box)
        f.addRow("", self.point_note)
        self.mode_box = QtWidgets.QComboBox()
        self.mode_box.addItem("id and iq", "dq")
        self.mode_box.addItem("I and gamma (angle from the q-axis)", "polar")
        f.addRow("Currents given as", self.mode_box)
        self.id_edit, self.iq_edit = QtWidgets.QLineEdit("0"), QtWidgets.QLineEdit("0")
        self.I_edit, self.gamma_edit = QtWidgets.QLineEdit("0"), QtWidgets.QLineEdit("0")
        f.addRow("id (A rms)", self.id_edit)
        f.addRow("iq (A rms)", self.iq_edit)
        f.addRow("I (A rms)", self.I_edit)
        f.addRow("gamma (deg)", self.gamma_edit)
        self.angle_edit = QtWidgets.QLineEdit("")
        self.angle_edit.setPlaceholderText("default: d-axis on phase A")
        f.addRow("Rotor angle (deg, mechanical)", self.angle_edit)
        self.mesh_box = QtWidgets.QComboBox()
        for key, label in FX.MESH_CHOICES:
            self.mesh_box.addItem(label, key)
        self.mesh_box.setCurrentIndex([k for k, _ in FX.MESH_CHOICES].index(self.form.mesh))
        f.addRow("Mesh", self.mesh_box)
        row = QtWidgets.QHBoxLayout()
        self.path_edit = QtWidgets.QLineEdit("")
        self.browse_btn = QtWidgets.QPushButton("Browse...")
        row.addWidget(self.path_edit, 1)
        row.addWidget(self.browse_btn)
        f.addRow("File", row)
        lay.addLayout(f)
        self.error_label = QtWidgets.QLabel("")
        self.error_label.setStyleSheet("color: #b3261e")
        self.error_label.setWordWrap(True)
        lay.addWidget(self.error_label)
        note = QtWidgets.QLabel("Full machine for FEMM 4.2: open the file and Analyze. A side note "
                                "(.export.txt) next to it gives the currents, the rotor angle, how to read flux "
                                "linkage and torque, and the MEC's values at the same point.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #6b6b6b")
        lay.addWidget(note)
        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setVisible(False)
        lay.addWidget(self.progress)
        btns = QtWidgets.QDialogButtonBox()
        self.export_btn = btns.addButton("Export", QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        self.close_btn = btns.addButton("Close", QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
        lay.addWidget(btns)
        self.point_box.currentIndexChanged.connect(self._changed)
        self.mode_box.currentIndexChanged.connect(self._changed)
        self.browse_btn.clicked.connect(self.browse)
        self.export_btn.clicked.connect(self.export)
        self.close_btn.clicked.connect(self.reject)
        self.reset_path()
        self._changed()

    def reset_path(self) -> None:
        self.path_edit.setText(self.FX.suggested_path(self.main._start_dir(), self.vm.suggested_file_name(),
                                                      self.form.point))

    def _read(self) -> None:
        def text(w, old):
            t = w.text()
            return t if isinstance(t, str) else old

        def data(box, old):
            d = box.currentData()
            return d if isinstance(d, str) and d else old
        fm = self.form
        fm.point = data(self.point_box, fm.point)
        fm.current_mode = data(self.mode_box, fm.current_mode)
        fm.id_text, fm.iq_text = text(self.id_edit, fm.id_text), text(self.iq_edit, fm.iq_text)
        fm.I_text, fm.gamma_text = text(self.I_edit, fm.I_text), text(self.gamma_edit, fm.gamma_text)
        fm.angle_text = text(self.angle_edit, fm.angle_text)
        fm.mesh = data(self.mesh_box, fm.mesh)
        fm.path = text(self.path_edit, fm.path)

    def set_form(self, **values) -> None:
        """Set choices programmatically (tests, scripting): updates the widgets and the form."""
        widgets = {"id_text": self.id_edit, "iq_text": self.iq_edit, "I_text": self.I_edit,
                   "gamma_text": self.gamma_edit, "angle_text": self.angle_edit, "path": self.path_edit}
        boxes = {"point": self.point_box, "current_mode": self.mode_box, "mesh": self.mesh_box}
        old_point = self.form.point
        for k, v in values.items():
            setattr(self.form, k, v)
            if k in widgets:
                widgets[k].setText(str(v))
            elif k in boxes:
                i = boxes[k].findData(v)
                if isinstance(i, int) and i >= 0:
                    boxes[k].setCurrentIndex(i)
        self._changed(old_point=old_point)

    def _changed(self, *_, old_point=None):
        from .run import flux_maps_cached
        old_point = old_point or self.form.point
        self._read()
        fm = self.form
        if fm.point != old_point:                    # the suggested file name follows the point
            new = self.FX.retarget_path(fm.path, old_point, fm.point)
            if new != fm.path:
                fm.path = new
                self.path_edit.setText(new)
        have = self.vm.results is not None and not self.vm.stale
        design = self.vm.doc.design
        cached = design is not None and flux_maps_cached(design, self.vm.run_settings)
        self.point_note.setText(fm.point_note(fm.point, have, cached))
        cur = fm.currents_enabled()
        self.mode_box.setEnabled(cur)
        for e in (self.id_edit, self.iq_edit):
            e.setEnabled(cur and fm.current_mode == "dq")
        for e in (self.I_edit, self.gamma_edit):
            e.setEnabled(cur and fm.current_mode == "polar")
        self.export_btn.setEnabled(self.worker is None and design is not None)

    def browse(self) -> None:
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export FEMM model", self.path_edit.text(),
                                                        "FEMM magnetics model (*.fem)")
        if path:
            self.path_edit.setText(path)

    def export(self) -> None:
        if self.worker is not None:
            return
        self._read()
        have = self.vm.results is not None and not self.vm.stale
        job = self.form.job(self.vm.doc.design, self.vm.run_settings, self.vm.results if have else None)
        if job is None:
            self.error_label.setText("  ".join(f"{k}: {v}" for k, v in self.form.errors.items()))
            return
        self.error_label.setText("")
        self.progress.setVisible(True)
        self.worker = TaskWorker(job, self)
        self.worker.progressed.connect(self._on_progress)
        self.worker.done.connect(self._on_done)
        self.worker.start()
        self._changed()

    @QtCore.Slot(int, int)
    def _on_progress(self, done: int, total: int) -> None:
        pass

    @QtCore.Slot(object)
    def _on_done(self, outcome) -> None:
        self.outcome = outcome
        if self.worker is not None:
            self.worker.wait()
            self.worker.deleteLater()
        self.worker = None
        self.progress.setVisible(False)
        level, text = self.FX.outcome_message(outcome)
        if level == "error":
            self.error_label.setText(text)
        else:
            self.error_label.setText("")
            self.main.statusBar().showMessage(text, 10000)
        self._changed()

    def closeEvent(self, event) -> None:            # noqa: N802
        if self.worker is not None:
            self.worker.wait(120000)
        event.accept()


# ---------------------------------------------------------------------------
# File > Export DXF... (WP29b)
# ---------------------------------------------------------------------------

class DxfExportDialog(QtWidgets.QDialog):
    """Modal: parts, full machine or one segment, rotor angle, file. The export takes well under a second, so it
    runs directly (no worker thread)."""

    def __init__(self, main, parent=None):
        from . import dxf_export as DX
        super().__init__(parent)
        self.DX = DX
        self.main = main
        self.vm = main.vm
        self.form = DX.DxfExportForm()
        self.outcome = None
        self.setWindowTitle("Export DXF")
        lay = QtWidgets.QVBoxLayout(self)
        f = QtWidgets.QFormLayout()
        box = QtWidgets.QVBoxLayout()
        self.part_checks = {}
        for key, label in DX.PART_CHOICES:
            cb = QtWidgets.QCheckBox(label)
            cb.setChecked(key in self.form.parts)
            cb.toggled.connect(self._changed)
            box.addWidget(cb)
            self.part_checks[key] = cb
        f.addRow("Parts", box)
        self.view_box = QtWidgets.QComboBox()
        for key, label in DX.VIEW_CHOICES:
            self.view_box.addItem(label, key)
        f.addRow("View", self.view_box)
        self.angle_edit = QtWidgets.QLineEdit(self.form.angle_text)
        f.addRow("Rotor angle (deg, mechanical)", self.angle_edit)
        row = QtWidgets.QHBoxLayout()
        self.path_edit = QtWidgets.QLineEdit("")
        self.browse_btn = QtWidgets.QPushButton("Browse...")
        row.addWidget(self.path_edit, 1)
        row.addWidget(self.browse_btn)
        f.addRow("File", row)
        lay.addLayout(f)
        self.error_label = QtWidgets.QLabel("")
        self.error_label.setStyleSheet("color: #b3261e")
        self.error_label.setWordWrap(True)
        lay.addWidget(self.error_label)
        note = QtWidgets.QLabel("Lamination outlines in mm, 1:1, as lines and true arcs on separate layers, for CAD "
                                "and laser or waterjet cutting. The outline is the magnetic design as modelled: add "
                                "radii, keyway, interlocks and cutting allowances in CAD. A side note (.dxf.txt) lists "
                                "the layers and key dimensions.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #6b6b6b")
        lay.addWidget(note)
        btns = QtWidgets.QDialogButtonBox()
        self.export_btn = btns.addButton("Export", QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        self.close_btn = btns.addButton("Close", QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
        lay.addWidget(btns)
        self.view_box.currentIndexChanged.connect(self._changed)
        self.browse_btn.clicked.connect(self.browse)
        self.export_btn.clicked.connect(self.export)
        self.close_btn.clicked.connect(self.reject)
        self.path_edit.setText(DX.suggested_path(self.main._start_dir(), self.vm.suggested_file_name(),
                                                 self.form.view))
        self._changed()

    def _read(self) -> None:
        fm = self.form
        t = self.angle_edit.text()
        fm.angle_text = t if isinstance(t, str) else fm.angle_text
        t = self.path_edit.text()
        fm.path = t if isinstance(t, str) else fm.path
        d = self.view_box.currentData()
        fm.view = d if isinstance(d, str) and d else fm.view
        for key, cb in self.part_checks.items():
            c = cb.isChecked()
            if isinstance(c, bool):
                (fm.parts.add if c else fm.parts.discard)(key)

    def set_form(self, **values) -> None:
        """Set choices programmatically (tests, scripting): updates the widgets and the form."""
        old_view = self.form.view
        for k, v in values.items():
            setattr(self.form, k, set(v) if k == "parts" else v)
            if k == "angle_text":
                self.angle_edit.setText(str(v))
            elif k == "path":
                self.path_edit.setText(str(v))
            elif k == "view":
                i = self.view_box.findData(v)
                if isinstance(i, int) and i >= 0:
                    self.view_box.setCurrentIndex(i)
            elif k == "parts":
                for key, cb in self.part_checks.items():
                    cb.setChecked(key in self.form.parts)
        self._changed(old_view=old_view)

    def _changed(self, *_, old_view=None):
        old_view = old_view or self.form.view
        self._read()
        fm = self.form
        if fm.view != old_view:                       # the suggested file name follows the view
            new = self.DX.retarget_path(fm.path, old_view, fm.view)
            if new != fm.path:
                fm.path = new
                self.path_edit.setText(new)
        self.export_btn.setEnabled(self.vm.doc.design is not None and bool(fm.parts))

    def browse(self) -> None:
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export DXF", self.path_edit.text(),
                                                        "DXF drawing (*.dxf)")
        if path:
            self.path_edit.setText(path)

    def export(self) -> None:
        self._read()
        job = self.form.job(self.vm.doc.design)
        if job is None:
            self.error_label.setText("  ".join(f"{k}: {v}" for k, v in self.form.errors.items()))
            return
        self.outcome = job.execute()
        level, text = self.DX.outcome_message(self.outcome)
        if level == "error":
            self.error_label.setText(text)
        else:
            self.error_label.setText("")
            self.main.statusBar().showMessage(text, 10000)


# ---------------------------------------------------------------------------
# Tools > Winding wizard... (WP30)
# ---------------------------------------------------------------------------

def fit_dialog(dlg) -> None:
    """Size a dialog to its contents without asking the window system for less than the layout needs (D123).

    ``adjustSize()`` takes the size hint, which for word-wrapped labels is their unwrapped shape; at the final width
    the wrapped text needs more height, Windows enlarges the window and Qt logs "QWindowsWindow::setGeometry: Unable
    to set geometry ...". Here the height is the layout's height for the chosen width, and both are capped to the
    screen's available area."""
    lay = dlg.layout()
    lay.activate()
    dlg.adjustSize()
    w, h = int(dlg.width()), int(dlg.height())
    try:
        if lay.hasHeightForWidth():
            h = max(h, int(lay.totalHeightForWidth(w)))
        h = max(h, int(lay.totalMinimumSize().height()))
        scr = dlg.screen()
        if scr is not None:
            g = scr.availableGeometry()
            w, h = min(w, int(g.width())), min(h, int(g.height()) - 40)      # 40: room for the title bar
    except (AttributeError, TypeError):                 # headless stand-ins in the tests
        pass
    dlg.resize(w, h)


class WindingWizardDialog(QtWidgets.QDialog):
    """Layers, coil pitch, turns per coil (or conductors per slot), parallel paths, the wire as wound and an optional
    back-EMF target -> Nph and the winding's derived values, live. Two tabs below: the valid choices (the same Nph
    with other (Nc, a), re-centred on a back-EMF target if one is given; and the same conductors per slot with other a,
    for reverse engineering, D103) and the winding diagram (star of slots and developed winding, D104). Apply writes
    the winding and the wire overrides to the design. The inputs live in ``self.state`` (tests set it directly)."""

    SAME_NPH_COLS = ("Nc", "a", "Nph", "z", "Ke (V/krpm)")
    SAME_Z_COLS = ("z", "Nc", "a", "Nph", "Torque/A, EMF/rpm x", "Ke (V/krpm)", "J at Imax (A/mm2 rms)", "Rs (mOhm)")

    def __init__(self, main, parent=None):
        from . import winding_wizard as WZ
        super().__init__(parent)
        self.WZ = WZ
        self.main = main
        self.vm = main.vm
        self.design = self.vm.doc.design
        self.poles = self.design.winding.poles
        r0 = WZ.from_design(self.design)
        self.result = r0
        self.state = {"layers": r0.layers, "pitch": None if r0.pitch_auto else r0.pitch, "Nc": r0.Nc, "a": r0.a,
                      "wire_awg": r0.wire_awg, "wire_strands": r0.wire_strands, "ke_target": None}
        self._psi_cache = {}
        self._options, self._z_options, self._z_key = [], [], None
        self._target_Nph = float("nan")
        self.setWindowTitle("Winding wizard")
        RO = QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers
        lay = QtWidgets.QVBoxLayout(self)
        top = QtWidgets.QHBoxLayout()
        f = QtWidgets.QFormLayout()
        self.layers_box = QtWidgets.QComboBox()
        self.layers_box.addItem("1 (single layer)", 1)
        self.layers_box.addItem("2 (double layer)", 2)
        self.pitch_edit = QtWidgets.QLineEdit("" if r0.pitch_auto else str(r0.pitch))
        self.pitch_edit.setPlaceholderText("default")
        self.nc_edit = QtWidgets.QLineEdit(str(r0.Nc))
        self.z_edit = QtWidgets.QLineEdit(str(r0.conductors_per_slot))
        self.z_edit.setToolTip("Conductors per slot, as counted in a slot (strands in hand count once). "
                               "Sets Nc = z / conductor positions.")
        self.a_edit = QtWidgets.QLineEdit(str(r0.a))
        self.awg_edit = QtWidgets.QLineEdit("" if r0.wire_awg is None else f"{r0.wire_awg:g}")
        self.awg_edit.setPlaceholderText("auto from kfill")
        self.awg_edit.setToolTip("Wire size of one strand, whole or half AWG (10-40). Empty: chosen from the fill "
                                 "factor. Entered, the wire is used as given and kfill becomes a check.")
        self.strands_edit = QtWidgets.QLineEdit("" if r0.wire_strands is None else str(r0.wire_strands))
        self.strands_edit.setPlaceholderText("auto from kfill")
        self.strands_edit.setToolTip("Strands in hand per conductor (turn). Empty: chosen from the fill factor.")
        self.ke_edit = QtWidgets.QLineEdit("")
        self.ke_edit.setPlaceholderText("none")
        self.ke_edit.setToolTip("Optional back-EMF constant to aim for: line-line rms volts per 1000 rpm "
                                "(fundamental). The same-Nph table is centred on the Nph that meets it.")
        f.addRow("Coil sides per slot", self.layers_box)
        f.addRow("Coil pitch y (slots)", self.pitch_edit)
        f.addRow("Turns per coil Nc", self.nc_edit)
        f.addRow("or conductors per slot z", self.z_edit)
        f.addRow("Parallel paths a", self.a_edit)
        f.addRow("Wire size per strand (AWG)", self.awg_edit)
        f.addRow("Strands in hand", self.strands_edit)
        f.addRow("Back-EMF target (V LL rms / krpm)", self.ke_edit)
        top.addLayout(f)
        self.table = QtWidgets.QTableWidget(0, 2)
        self.table.horizontalHeader().setVisible(False)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(RO)
        self.table.setWordWrap(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        top.addWidget(self.table, 1)
        lay.addLayout(top)
        self.msg = QtWidgets.QLabel("")
        self.msg.setWordWrap(True)
        lay.addWidget(self.msg)

        self.tabs = QtWidgets.QTabWidget()
        choices = QtWidgets.QWidget()
        bottom = QtWidgets.QHBoxLayout(choices)
        self.g1 = QtWidgets.QGroupBox("Same series turns per phase Nph (double-click to use)")
        v1 = QtWidgets.QVBoxLayout(self.g1)
        self.opts = QtWidgets.QTableWidget(0, len(self.SAME_NPH_COLS))
        self.opts.setHorizontalHeaderLabels(list(self.SAME_NPH_COLS))
        v1.addWidget(self.opts)
        g2 = QtWidgets.QGroupBox("Same conductors per slot z, different Nph: reverse engineering (double-click to use)")
        v2 = QtWidgets.QVBoxLayout(g2)
        self.zopts = QtWidgets.QTableWidget(0, len(self.SAME_Z_COLS))
        self.zopts.setHorizontalHeaderLabels(list(self.SAME_Z_COLS))
        v2.addWidget(self.zopts)
        hint = QtWidgets.QLabel(
            "Nph = Q z / (6 a). At the same phase current, torque per amp and back-EMF per rpm scale with Nph and the "
            "base speed roughly with 1 / Nph, so these choices give very different torque-speed curves: compare Ke with "
            "a measured back-EMF. If you counted wires in a slot, strands in hand count as one conductor. J above "
            f"{WZ.J_SHORT_TIME_A_MM2:g} A/mm2 rms (red) is a few-seconds rating. Ke: MEC no-load estimate.")
        hint.setWordWrap(True)
        v2.addWidget(hint)
        for t in (self.opts, self.zopts):
            t.verticalHeader().setVisible(False)
            t.setEditTriggers(RO)
            t.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
            t.horizontalHeader().setStretchLastSection(True)
        bottom.addWidget(self.g1)
        bottom.addWidget(g2, 1)
        self.tabs.addTab(choices, "Choices")
        self.fig = Figure(figsize=(10, 3.6))
        self.canvas = FigureCanvasQTAgg(self.fig)
        self.canvas.setMinimumHeight(300)
        self.tabs.addTab(self.canvas, "Winding diagram")
        lay.addWidget(self.tabs, 1)

        btns = QtWidgets.QDialogButtonBox()
        self.apply_btn = btns.addButton("Apply", QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        self.close_btn = btns.addButton("Close", QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
        lay.addWidget(btns)
        self.layers_box.setCurrentIndex(0 if r0.layers == 1 else 1)
        self.layers_box.currentIndexChanged.connect(self._layers_changed)
        self.pitch_edit.textChanged.connect(lambda t: self._text_changed("pitch", t))
        self.nc_edit.textChanged.connect(lambda t: self._text_changed("Nc", t))
        self.a_edit.textChanged.connect(lambda t: self._text_changed("a", t))
        self.awg_edit.textChanged.connect(lambda t: self._text_changed("wire_awg", t))
        self.strands_edit.textChanged.connect(lambda t: self._text_changed("wire_strands", t))
        self.ke_edit.textChanged.connect(lambda t: self._text_changed("ke_target", t))
        self.z_edit.textChanged.connect(self.z_changed)
        self.tabs.currentChanged.connect(lambda *_: self._draw())
        self.opts.cellDoubleClicked.connect(self.use_option)
        self.zopts.cellDoubleClicked.connect(self.use_z_option)
        self.apply_btn.clicked.connect(self.apply)
        self.close_btn.clicked.connect(self.reject)
        self._bad = None
        self.refresh()
        self._fit_size()

    # ---- inputs -------------------------------------------------------------------------------------------
    PARSE = {"pitch": ("int", True), "Nc": ("int", False), "a": ("int", False), "wire_awg": ("float", True),
             "wire_strands": ("int", True), "ke_target": ("float", True)}

    def _text_changed(self, key: str, text) -> None:
        """A line edit changed: parse into the state (blank = None where allowed) and refresh."""
        kind, blank_ok = self.PARSE[key]
        t = text.strip() if isinstance(text, str) else ""
        if not t:
            if blank_ok:
                self._bad = None
                self.set_values(**{key: None})
            else:
                self._invalid(f"Enter a whole number for {key}.")
            return
        try:
            v = int(t) if kind == "int" else float(t)
        except ValueError:
            self._invalid(f"'{t}' is not a {'whole ' if kind == 'int' else ''}number.")
            return
        self._bad = None
        self.set_values(**{key: v})

    def _invalid(self, text: str) -> None:
        self._bad = text
        self.msg.setStyleSheet("color: #b3261e")
        self.msg.setText(text)
        self.apply_btn.setEnabled(False)

    def _layers_changed(self, *_) -> None:
        d = self.layers_box.currentData()
        if d in (1, 2):
            self.set_values(layers=d)

    def set_values(self, **kw) -> None:
        """Set inputs (layers, pitch, Nc, a, wire_awg, wire_strands, ke_target) and refresh; used by the widgets,
        the option tables and the tests."""
        for k, v in kw.items():
            if k not in self.state:
                raise KeyError(k)
            self.state[k] = v
        self.refresh()

    def _sync_widget(self, w, text: str) -> None:
        """Show a value in a line edit without re-triggering its handler."""
        if not w.hasFocus():
            w.blockSignals(True)
            w.setText(text)
            w.blockSignals(False)

    # ---- computation ---------------------------------------------------------------------------------------
    def psi_unit(self, layers, pitch):
        """MEC no-load flux linkage per turn per coil for a layout, cached (about 0.2 s the first time)."""
        key = (layers, pitch)
        if key not in self._psi_cache:
            self._psi_cache[key] = self.WZ.psi_per_turn(self.design, layers, pitch)
        return self._psi_cache[key]

    def refresh(self, *_) -> None:
        st = self.state
        layers, pitch = st["layers"], st["pitch"]
        psi = self.psi_unit(layers, pitch)
        r = self.WZ.evaluate(self.design, layers, pitch, st["Nc"], st["a"], st["wire_awg"], st["wire_strands"],
                             psi_unit=psi)
        self.result = r
        rows = self.WZ.summary_rows(r, float(self.design.operating.Imax_A), self.poles)
        self._target_Nph = float("nan")
        if st["ke_target"] is not None and r.coils_per_phase:
            self._target_Nph = self.WZ.nph_for_target(st["ke_target"], psi, self.poles, r.coils_per_phase)
            rows.append(("Nph for the back-EMF target", "-" if self._target_Nph != self._target_Nph
                         else f"{self._target_Nph:.1f}"))
        self.table.setRowCount(len(rows))
        red = QtGui.QColor("#b3261e")
        for i, (k, v) in enumerate(rows):
            self.table.setItem(i, 0, QtWidgets.QTableWidgetItem(k))
            item = QtWidgets.QTableWidgetItem(v)
            if k.startswith("Current density") and r.J_rms > self.WZ.J_SHORT_TIME_A_MM2:
                item.setForeground(red)
            self.table.setItem(i, 1, item)
        self.msg.setStyleSheet("color: #b3261e" if r.errors else "color: #8a5a00")
        self.msg.setText("\n".join(r.errors or r.warnings))
        if r.conductors_per_slot:
            self._sync_widget(self.z_edit, str(r.conductors_per_slot))
        self._sync_widget(self.nc_edit, str(r.Nc))
        self._sync_widget(self.a_edit, str(r.a))
        target = self._target_Nph if self._target_Nph == self._target_Nph else None
        self.g1.setTitle("Nearest the back-EMF target (double-click to use)" if target else
                         "Same series turns per phase Nph (double-click to use)")
        self._options = self.WZ.options(self.design, layers, pitch, target_Nph=target, psi_unit=psi)
        self.opts.setRowCount(len(self._options))
        for i, o in enumerate(self._options):
            cells = (str(o["Nc"]), str(o["a"]), str(o["Nph"]), str(o["z"]), self._fmt(o["Ke"], "{:.4g}"))
            for j, text in enumerate(cells):
                self.opts.setItem(i, j, QtWidgets.QTableWidgetItem(text))
        self._fill_same_z(layers, pitch, r, psi)
        self._fit_table(self.table)
        self._fit_table(self.opts, rows_shown=10)
        self._fit_table(self.zopts, rows_shown=10)
        self.apply_btn.setEnabled(r.ok and self._bad is None)
        self._draw()

    @staticmethod
    def _fmt(v, spec: str) -> str:
        return "-" if v is None or not isinstance(v, (int, float)) or v != v else spec.format(v)

    def _fill_same_z(self, layers, pitch, r, psi) -> None:
        """The reverse-engineering table around the current z; recomputed only when its inputs change."""
        st = self.state
        z = r.conductors_per_slot or None
        key = (layers, pitch, z, st["wire_awg"], st["wire_strands"])
        if key != self._z_key:
            self._z_key = key
            self._z_options = (self.WZ.same_z_options(self.design, layers, pitch, z, wire_awg=st["wire_awg"],
                                                      wire_strands=st["wire_strands"], psi_unit=psi) if z else [])
        self.zopts.setRowCount(len(self._z_options))
        red = QtGui.QColor("#b3261e")
        for i, o in enumerate(self._z_options):
            ratio = o["Nph"] / r.Nph if r.Nph else float("nan")
            cells = (str(o["z"]), str(o["Nc"]), str(o["a"]), str(o["Nph"]), self._fmt(ratio, "{:.3g}"),
                     self._fmt(o["Ke"], "{:.4g}"), f"{o['J']:.1f}",
                     "override" if o["Rs"] is None else f"{o['Rs'] * 1e3:.4g}")
            for j, text in enumerate(cells):
                item = QtWidgets.QTableWidgetItem(text)
                if j == 6 and o["J"] > self.WZ.J_SHORT_TIME_A_MM2:
                    item.setForeground(red)
                if o["Nc"] == r.Nc and o["a"] == r.a:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                self.zopts.setItem(i, j, item)

    def _draw(self) -> None:
        """Draw the winding diagram when its tab is shown (about 0.1-0.3 s)."""
        if self.tabs.currentIndex() != 1:
            return
        from fluxpathsim.winding import build_layout
        from . import winding_plots as WP
        r = self.result
        try:
            lay = build_layout(self.design.stator.Q, self.poles, r.layers, r.pitch)
        except ValueError:
            self.fig.clear()
        else:
            WP.draw_winding(self.fig, lay, r.Nc, r.a)
        self.canvas.draw_idle()

    @staticmethod
    def _fit_table(t, rows_shown=None) -> None:
        """Columns wide enough for their text and headers; the table's minimum size shows every column (and
        ``rows_shown`` rows, all if None) without scrolling."""
        t.resizeColumnsToContents()
        cols = int(t.columnCount())
        w = sum(int(t.columnWidth(c)) for c in range(cols)) + 2 * int(t.frameWidth()) + 4
        vh = t.verticalHeader()                         # isHidden, not isVisible: the dialog is not shown yet
        if not vh.isHidden():
            w += int(vh.sizeHint().width())
        n = int(t.rowCount()) if rows_shown is None else min(int(rows_shown), int(t.rowCount()))
        h = sum(int(t.rowHeight(r)) for r in range(n)) + 2 * int(t.frameWidth()) + 4
        hh = t.horizontalHeader()
        if not hh.isHidden():
            h += int(hh.sizeHint().height())
        if rows_shown is not None and int(t.rowCount()) > n:
            w += int(t.verticalScrollBar().sizeHint().width())
        t.setMinimumWidth(w)
        t.setMinimumHeight(h)

    def _fit_size(self) -> None:
        """Size the dialog to its contents, so no parameter name or value is cut off (Paul, D103; D123)."""
        fit_dialog(self)

    # ---- actions -------------------------------------------------------------------------------------------
    def z_changed(self, text=None) -> None:
        """Conductors per slot typed: set Nc = z / positions when z fits the layers, else explain."""
        t = self.z_edit.text() if text is None else text
        t = t.strip() if isinstance(t, str) else ""
        if t.isdigit():
            self.set_z(int(t))

    def set_z(self, z: int) -> None:
        Nc, err = self.WZ.nc_from_z(self.design, self.state["layers"], self.state["pitch"], z)
        if err:
            self._invalid(err)
            return
        self._bad = None
        self.set_values(Nc=Nc)

    def use_option(self, row: int, _col: int = 0) -> None:
        if 0 <= row < len(self._options):
            o = self._options[row]
            self.set_values(Nc=o["Nc"], a=o["a"])

    def use_z_option(self, row: int, _col: int = 0) -> None:
        if 0 <= row < len(self._z_options):
            o = self._z_options[row]
            self.set_values(Nc=o["Nc"], a=o["a"])

    def apply(self) -> None:
        if not self.result.ok or self._bad is not None:
            return
        self.WZ.apply(self.vm, self.result)
        r = self.result
        self.main.statusBar().showMessage(f"Winding set: Nph = {r.Nph} ({r.coils_per_phase} coils per phase x {r.Nc} "
                                          f"turns / {r.a} paths), wire {r.wire}.", 10000)
        self.accept()


class BarWizardDialog(QtWidgets.QDialog):
    """Winding wizard for bar (hairpin) windings (WP33): hairpin layers, coil pitch, parallel paths and the bar size
    (empty = fills the slot), with an optional back-EMF target -> z, Nph, bar, fill, J, Rs, the AC factor at base and
    maximum speed and the paths of the generated connection, live. Tabs: the valid (layers, a) choices and the
    winding diagram with both ends (D106). Apply writes hairpin layers, pitch, a and the bar size (Nph follows).
    The inputs live in ``self.state`` (tests set it directly)."""

    COLS = ("Layers", "z", "a", "Nph", "Bar (mm)", "J at Imax (A/mm2 rms)", "Rs (mOhm)", "AC at nmax", "Paths",
            "Special pins (shapes)", "Ke (V/krpm)")

    def __init__(self, main, parent=None):
        from . import winding_wizard as WZ
        from fluxpathsim.winding import MAX_HAIRPIN_LAYERS
        super().__init__(parent)
        self.WZ = WZ
        self.main = main
        self.vm = main.vm
        self.design = self.vm.doc.design
        self.poles = self.design.winding.poles
        w = self.design.winding
        self.base_ref = self._base_ref()
        self.state = {"layers": w.hairpin_layers, "pitch": w.coil_pitch_slots, "a": w.a,
                      "bar_w": w.bar_width_mm, "bar_h": w.bar_height_mm, "ke_target": None}
        self._psi_cache = {}
        self._options = []
        self._target_Nph = float("nan")
        self._bad = None
        self.setWindowTitle("Winding wizard - bar (hairpin) winding")
        RO = QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers
        lay = QtWidgets.QVBoxLayout(self)
        top = QtWidgets.QHBoxLayout()
        f = QtWidgets.QFormLayout()
        self.layers_box = QtWidgets.QComboBox()
        for L in range(1, MAX_HAIRPIN_LAYERS + 1):
            self.layers_box.addItem(f"{L} ({2 * L} bars per slot)", L)
        self.pitch_edit = QtWidgets.QLineEdit("" if w.coil_pitch_slots is None else str(w.coil_pitch_slots))
        self.pitch_edit.setPlaceholderText("full pitch")
        self.a_edit = QtWidgets.QLineEdit(str(w.a))
        self.bw_edit = QtWidgets.QLineEdit("" if w.bar_width_mm is None else f"{w.bar_width_mm:g}")
        self.bw_edit.setPlaceholderText("fills the slot")
        self.bh_edit = QtWidgets.QLineEdit("" if w.bar_height_mm is None else f"{w.bar_height_mm:g}")
        self.bh_edit.setPlaceholderText("fills the slot")
        self.ke_edit = QtWidgets.QLineEdit("")
        self.ke_edit.setPlaceholderText("none")
        self.ke_edit.setToolTip("Optional back-EMF constant to aim for: line-line rms volts per 1000 rpm "
                                "(fundamental). The choices table is centred on the Nph that meets it.")
        f.addRow("Hairpin layers", self.layers_box)
        f.addRow("Coil pitch y (slots)", self.pitch_edit)
        f.addRow("Parallel paths a", self.a_edit)
        f.addRow("Bar width, copper (mm)", self.bw_edit)
        f.addRow("Bar height, copper (mm)", self.bh_edit)
        f.addRow("Back-EMF target (V LL rms / krpm)", self.ke_edit)
        top.addLayout(f)
        self.table = QtWidgets.QTableWidget(0, 2)
        self.table.horizontalHeader().setVisible(False)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(RO)
        self.table.setWordWrap(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        top.addWidget(self.table, 1)
        lay.addLayout(top)
        self.msg = QtWidgets.QLabel("")
        self.msg.setWordWrap(True)
        lay.addWidget(self.msg)
        self.tabs = QtWidgets.QTabWidget()
        choices = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(choices)
        self.g1 = QtWidgets.QGroupBox("Hairpin layers and parallel paths nearest the design's Nph (double-click to use)")
        v1 = QtWidgets.QVBoxLayout(self.g1)
        self.opts = QtWidgets.QTableWidget(0, len(self.COLS))
        self.opts.setHorizontalHeaderLabels(list(self.COLS))
        self.opts.verticalHeader().setVisible(False)
        self.opts.setEditTriggers(RO)
        self.opts.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.opts.horizontalHeader().setStretchLastSection(True)
        v1.addWidget(self.opts)
        hint = QtWidgets.QLabel(
            "One turn per hairpin: z = 2 x layers, Nph = Q x layers / (3 a). More, thinner bars lower the AC factor "
            "(skin and proximity effect, WP32) at the cost of fill. Paths: whether the generated wave connection "
            "gives every path the same EMF; special pins: the crown-end pins of another span or layer pair it needs "
            f"per phase (every leg of a position twisted alike). J above {WZ.J_SHORT_TIME_A_MM2:g} A/mm2 rms (red) is a few-seconds "
            "rating. Ke: MEC no-load estimate.")
        hint.setWordWrap(True)
        v1.addWidget(hint)
        v.addWidget(self.g1)
        self.tabs.addTab(choices, "Choices")
        self.fig = Figure(figsize=(12, 3.8))
        self.canvas = FigureCanvasQTAgg(self.fig)
        self.canvas.setMinimumHeight(320)
        self.tabs.addTab(self.canvas, "Winding diagram (both ends)")
        lay.addWidget(self.tabs, 1)
        btns = QtWidgets.QDialogButtonBox()
        self.apply_btn = btns.addButton("Apply", QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        self.close_btn = btns.addButton("Close", QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
        lay.addWidget(btns)
        self.layers_box.setCurrentIndex(max(0, int(w.hairpin_layers) - 1))
        self.layers_box.currentIndexChanged.connect(self._layers_changed)
        self.pitch_edit.textChanged.connect(lambda t: self._text_changed("pitch", t))
        self.a_edit.textChanged.connect(lambda t: self._text_changed("a", t))
        self.bw_edit.textChanged.connect(lambda t: self._text_changed("bar_w", t))
        self.bh_edit.textChanged.connect(lambda t: self._text_changed("bar_h", t))
        self.ke_edit.textChanged.connect(lambda t: self._text_changed("ke_target", t))
        self.tabs.currentChanged.connect(lambda *_: self._draw())
        self.opts.cellDoubleClicked.connect(self.use_option)
        self.apply_btn.clicked.connect(self.apply)
        self.close_btn.clicked.connect(self.reject)
        self.refresh()
        fit_dialog(self)

    def _base_ref(self):
        """(base speed, Nph) of the last run when it is up to date, else None (the wizard then estimates n0)."""
        try:
            res = self.vm.results
            if res is None or self.vm.stale:
                return None
            return float(res.envelope.base_speed_rpm), float(self.design.winding.Nph)
        except Exception:
            return None

    PARSE = {"pitch": ("int", True), "a": ("int", False), "bar_w": ("float", True), "bar_h": ("float", True),
             "ke_target": ("float", True)}

    def _text_changed(self, key: str, text) -> None:
        kind, blank_ok = self.PARSE[key]
        t = text.strip() if isinstance(text, str) else ""
        if not t:
            if blank_ok:
                self._bad = None
                self.set_values(**{key: None})
            else:
                self._invalid(f"Enter a whole number for {key}.")
            return
        try:
            v = int(t) if kind == "int" else float(t)
        except ValueError:
            self._invalid(f"'{t}' is not a {'whole ' if kind == 'int' else ''}number.")
            return
        self._bad = None
        self.set_values(**{key: v})

    def _invalid(self, text: str) -> None:
        self._bad = text
        self.msg.setStyleSheet("color: #b3261e")
        self.msg.setText(text)
        self.apply_btn.setEnabled(False)

    def _layers_changed(self, *_) -> None:
        d = self.layers_box.currentData()
        if isinstance(d, int):
            self.set_values(layers=d)

    def set_values(self, **kw) -> None:
        for k, v in kw.items():
            if k not in self.state:
                raise KeyError(k)
            self.state[k] = v
        self.refresh()

    def psi_unit(self, pitch):
        if pitch not in self._psi_cache:
            self._psi_cache[pitch] = self.WZ.bar_psi_per_turn(self.design, pitch)
        return self._psi_cache[pitch]

    def refresh(self, *_) -> None:
        st = self.state
        psi = self.psi_unit(st["pitch"])
        r = self.WZ.evaluate_bar(self.design, st["layers"], st["pitch"], st["a"], st["bar_w"], st["bar_h"],
                                 psi_unit=psi, base_ref=self.base_ref)
        self.result = r
        rows = self.WZ.bar_summary_rows(r, float(self.design.operating.Imax_A), self.poles)
        self._target_Nph = float("nan")
        if st["ke_target"] is not None:
            self._target_Nph = self.WZ.nph_for_target(st["ke_target"], psi, self.poles, self.design.stator.Q // 3)
            rows.append(("Nph for the back-EMF target", "-" if self._target_Nph != self._target_Nph
                         else f"{self._target_Nph:.1f}"))
        self.table.setRowCount(len(rows))
        red = QtGui.QColor("#b3261e")
        for i, (k, val) in enumerate(rows):
            self.table.setItem(i, 0, QtWidgets.QTableWidgetItem(k))
            item = QtWidgets.QTableWidgetItem(val)
            if (k.startswith("Current density") and r.J_rms > self.WZ.J_SHORT_TIME_A_MM2) or "UNEQUAL" in str(val):
                item.setForeground(red)
            self.table.setItem(i, 1, item)
        self.msg.setStyleSheet("color: #b3261e" if r.errors else "color: #8a5a00")
        self.msg.setText("\n".join(r.errors or r.warnings))
        target = self._target_Nph if self._target_Nph == self._target_Nph else None
        self.g1.setTitle("Nearest the back-EMF target (double-click to use)" if target else
                         "Hairpin layers and parallel paths nearest the design's Nph (double-click to use)")
        self._options = self.WZ.bar_options(self.design, st["pitch"], target_Nph=target, psi_unit=psi,
                                            bar_width_mm=st["bar_w"], bar_height_mm=st["bar_h"])
        self.opts.setRowCount(len(self._options))
        fmt = WindingWizardDialog._fmt
        for i, o in enumerate(self._options):
            cells = (str(o["L"]), str(o["z"]), str(o["a"]), str(o["Nph"]), o["bar"], f"{o['J']:.1f}",
                     "override" if o["Rs"] is None else f"{o['Rs'] * 1e3:.4g}", fmt(o["ac_max"], "{:.3f}"),
                     "equal" if o["balanced"] else ("UNEQUAL" if o["balanced"] is False else "-"),
                     f"{o['special']} ({o['shapes']})", fmt(o["Ke"], "{:.4g}"))
            for j, text in enumerate(cells):
                item = QtWidgets.QTableWidgetItem(text)
                if (j == 5 and o["J"] > self.WZ.J_SHORT_TIME_A_MM2) or (j == 8 and o["balanced"] is False):
                    item.setForeground(red)
                if o["L"] == r.layers and o["a"] == r.a:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                self.opts.setItem(i, j, item)
        WindingWizardDialog._fit_table(self.table)
        WindingWizardDialog._fit_table(self.opts, rows_shown=10)
        self.apply_btn.setEnabled(r.ok and self._bad is None)
        self._draw()

    def _draw(self) -> None:
        if self.tabs.currentIndex() != 1:
            return
        from fluxpathsim.winding import build_layout
        from . import winding_plots as WP
        r = self.result
        try:
            lay = build_layout(self.design.stator.Q, self.poles, r.layers, r.pitch, bar=True)
        except ValueError:
            self.fig.clear()
        else:
            WP.draw_winding(self.fig, lay, 1, r.a)
        self.canvas.draw_idle()

    def use_option(self, row: int, _col: int = 0) -> None:
        if 0 <= row < len(self._options):
            o = self._options[row]
            self.set_values(layers=o["L"], a=o["a"])
            self.layers_box.blockSignals(True)
            self.layers_box.setCurrentIndex(o["L"] - 1)
            self.layers_box.blockSignals(False)

    def apply(self) -> None:
        if not self.result.ok or self._bad is not None:
            return
        self.WZ.apply_bar(self.vm, self.result)
        r = self.result
        self.main.statusBar().showMessage(f"Bar winding set: {r.layers} hairpin layers, a = {r.a}, Nph = {r.Nph}, "
                                          f"bars {r.bar_size}.", 10000)
        self.accept()
