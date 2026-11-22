"""Results pane and run worker (WP23, spec §6.1-6.2).

* :class:`RunWorker` — executes a :class:`fluxpathsim_gui.run.RunJob` on a QThread; progress and the outcome come back
  to the GUI thread through queued signals, so the window never freezes and Cancel works during the flux maps.
* :class:`ResultsPane` — Summary (table of the rated point, envelope, machine parameters and back-EMF, plus design
  checks with coloured lights), Torque-speed, Flux maps, Losses (loss map with a component selector, efficiency map). Plots come from :mod:`fluxpathsim_gui.result_plots` and
  are drawn when their tab is shown (not all at once when a run finishes). An amber banner marks results that no
  longer match the inputs. Every plot has Save plot (PNG / SVG / PDF) and Copy data (CSV) buttons; the MEC network
  view (WP24, ``qt_tools.NetworkTab``) is a permanent tab (Paul, after WP24: one of the most useful views).
"""

from __future__ import annotations

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PySide6 import QtCore, QtGui, QtWidgets

from . import plot_export as X
from . import result_plots as RP

Qt = QtCore.Qt
LIGHT_COLOURS = {"amber": "#b07800", "blue": "#2a78d6", "green": "#2e7d32", "red": "#c62828"}


class RunWorker(QtCore.QThread):
    """Runs one job off the GUI thread."""

    progressed = QtCore.Signal(int, int, int)       # job id, done, total
    done = QtCore.Signal(int, object)               # job id, JobOutcome

    def __init__(self, job, parent=None):
        super().__init__(parent)
        self.job = job

    def run(self) -> None:                          # worker thread
        jid = self.job.job_id
        outcome = self.job.execute(lambda d, t: self.progressed.emit(jid, d, t))
        self.done.emit(jid, outcome)


class PlotTab(QtWidgets.QWidget):
    """A Matplotlib canvas with its toolbar (zoom, pan, save as PNG / SVG / PDF)."""

    def __init__(self, plot_fn, vm, parent=None, data_fn=None, name: str = "plot", message_fn=None,
                 start_dir_fn=None):
        from .qt_tools import PlotButtons

        super().__init__(parent)
        self.plot_fn, self.vm = plot_fn, vm
        self.figure = Figure(figsize=(6, 6), layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.toolbar = NavigationToolbar2QT(self.canvas, self)
        self.buttons = PlotButtons(self.figure, (lambda: data_fn(self.vm.results)) if data_fn else (lambda: ""),
                                   lambda: f"{vm.suggested_file_name()} {name}",
                                   start_dir_fn or (lambda: str(__import__("pathlib").Path.home())), parent=self,
                                   message_fn=message_fn)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(self.toolbar)
        top.addStretch(1)
        top.addWidget(self.buttons)
        lay.addLayout(top)
        lay.addWidget(self.canvas, 1)
        self.needs_draw = True

    def draw(self) -> None:
        try:
            self.plot_fn(self.figure, self.vm.results, stale=self.vm.stale)
        except Exception as e:                      # a plotting problem must not take the window down
            RP._message(self.figure, f"Cannot plot these results:\n{type(e).__name__}: {e}")
        self.canvas.draw_idle()
        self.needs_draw = False


class LossesTab(PlotTab):
    """Loss map with a component selector (total, copper, iron, friction and windage) beside the efficiency map."""

    def __init__(self, vm, parent=None, **kw):
        super().__init__(RP.plot_losses, vm, parent, data_fn=X.data_losses, name="losses", **kw)
        self.component = "total"
        bar = QtWidgets.QHBoxLayout()
        bar.addWidget(QtWidgets.QLabel("Loss shown"))
        self.choice = QtWidgets.QComboBox()
        for key, (label, _) in RP.LOSS_COMPONENTS.items():
            self.choice.addItem(label, key)
        self.choice.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.choice.activated.connect(self._pick)
        bar.addWidget(self.choice)
        bar.addStretch(1)
        self.layout().insertLayout(0, bar)

    def _pick(self, index: int) -> None:
        self.component = self.choice.itemData(index)
        self.draw()

    def draw(self) -> None:
        try:
            RP.plot_losses(self.figure, self.vm.results, stale=self.vm.stale, component=self.component)
        except Exception as e:
            RP._message(self.figure, f"Cannot plot these results:\n{type(e).__name__}: {e}")
        self.canvas.draw_idle()
        self.needs_draw = False


class SummaryTab(QtWidgets.QWidget):
    """Results table on the left, design checks on the right (full-window Results page)."""

    def __init__(self, vm, parent=None):
        super().__init__(parent)
        self.vm = vm
        outer = QtWidgets.QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        left, right = QtWidgets.QWidget(), QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(left)
        lay.setContentsMargins(0, 0, 0, 0)
        rlay = QtWidgets.QVBoxLayout(right)
        rlay.setContentsMargins(8, 0, 0, 0)
        outer.addWidget(left, 3)
        outer.addWidget(right, 2)
        self.table = QtWidgets.QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Quantity", "Value", "Unit"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        lay.addWidget(self.table, 1)
        self.empty = QtWidgets.QLabel("<p style='color:#6b6b6b'>Press <b>Run</b> (F5) to compute the results.</p>")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.empty)
        self.flags_title = QtWidgets.QLabel("<b>Design checks</b>")
        rlay.addWidget(self.flags_title)
        self.flags = QtWidgets.QListWidget()
        self.flags.setWordWrap(True)
        self.flags.setSpacing(4)
        rlay.addWidget(self.flags, 1)
        self.needs_draw = True

    def draw(self) -> None:
        rows = self.vm.summary_rows()
        self.empty.setVisible(not rows)
        self.table.setVisible(bool(rows))
        self.table.setRowCount(len(rows))
        bold = QtGui.QFont()
        bold.setBold(True)
        for i, (label, value, unit) in enumerate(rows):
            items = [QtWidgets.QTableWidgetItem(label), QtWidgets.QTableWidgetItem(value),
                     QtWidgets.QTableWidgetItem("" if unit == "-" else unit)]
            items[1].setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if not value:                                   # section heading
                items[0].setFont(bold)
                items[0].setBackground(QtGui.QBrush(QtGui.QColor("#f1f1ef")))
            for j, it in enumerate(items):
                self.table.setItem(i, j, it)
        self.flags.clear()
        for light, title, msg in self.vm.flag_rows():
            it = QtWidgets.QListWidgetItem(f"●  {title}: {msg}")
            it.setForeground(QtGui.QBrush(QtGui.QColor(LIGHT_COLOURS.get(light, "#1f1f1e"))))
            it.setToolTip(msg)
            self.flags.addItem(it)
        self.flags.setVisible(bool(rows))
        self.flags_title.setVisible(bool(rows))
        self.needs_draw = False


class ResultsPane(QtWidgets.QWidget):
    def __init__(self, vm, parent=None, message_fn=None, start_dir_fn=None):
        super().__init__(parent)
        self.vm = vm
        kw = dict(message_fn=message_fn, start_dir_fn=start_dir_fn)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(QtWidgets.QLabel("<b>Results</b>"))
        self.banner = QtWidgets.QLabel("")
        self.banner.setWordWrap(True)
        self.banner.setStyleSheet("QLabel { background: #fff3c4; color: #5c4400; padding: 4px; }")
        self.banner.setVisible(False)
        lay.addWidget(self.banner)
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setDocumentMode(True)
        self.summary = SummaryTab(vm)
        self.pages = {"Summary": self.summary,
                      "Torque-speed": PlotTab(RP.plot_torque_speed, vm, data_fn=X.data_torque_speed,
                                              name="torque-speed", **kw),
                      "Flux maps": PlotTab(RP.plot_flux_maps, vm, data_fn=X.data_flux_maps, name="flux maps", **kw),
                      "Losses": LossesTab(vm, **kw)}
        from .qt_tools import NetworkTab
        self.network = NetworkTab(vm, message_fn=message_fn)
        self.pages["MEC network"] = self.network
        for name, w in self.pages.items():
            self.tabs.addTab(w, name)
        self.tabs.currentChanged.connect(lambda i: self._draw_current())
        lay.addWidget(self.tabs, 1)

    def design_changed(self) -> None:
        """The design changed: the network view (which needs no run for no load) is redrawn when next shown."""
        self.network.needs_draw = True

    def results_changed(self, mark: bool = True) -> None:
        """New results (or none): every tab is redrawn when next shown; the visible one now."""
        if mark:
            for w in self.pages.values():
                w.needs_draw = True
        self.refresh_banner()
        self._draw_current()

    def refresh_banner(self) -> None:
        stale = self.vm.results is not None and self.vm.stale
        if stale:
            self.banner.setText("These results are out of date: the inputs or run settings changed. Press Run to "
                                "update them.")
        was = self.banner.isVisible()
        self.banner.setVisible(stale)
        if stale != was:                                   # plot titles carry the out-of-date mark too
            for w in self.pages.values():
                w.needs_draw = True
            self._draw_current()

    def _draw_current(self) -> None:
        w = self.tabs.currentWidget()
        if w is not None and getattr(w, "needs_draw", False):
            w.draw()
