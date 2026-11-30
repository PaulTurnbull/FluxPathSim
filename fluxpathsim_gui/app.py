"""Main window (WP22, spec §6 / fig. 2): inputs left, live geometry centre, results right; toolbar, menus and
status bar. Start with ``python -m fluxpathsim_gui`` (or ``fluxpathsim`` after ``pip install -e .[gui]``).

All state and logic live in :class:`fluxpathsim_gui.viewmodel.MainViewModel`; this module wires widgets to it.
Run (worker thread, progress, Cancel), the results tabs and Export report from WP23; Compare designs, the parameter
sweep (Tools menu), the MEC network tab of the Results page and plot export (Save plot / Copy data) from WP24.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_API", "pyside6")          # make Matplotlib use PySide6 even if PyQt is installed

from PySide6 import QtCore, QtGui, QtWidgets       # noqa: E402

from . import prefs as P                             # noqa: E402
from .about import APP_TITLE, version_text           # noqa: E402
from .qt_geometry import GeometryPane                # noqa: E402
from .qt_inputs import InputPane                     # noqa: E402
from .qt_results import ResultsPane, RunWorker       # noqa: E402
from .viewmodel import MainViewModel                 # noqa: E402

Qt = QtCore.Qt
FILE_FILTER = "FluxPathSim designs (*.ipm.json);;All files (*)"
LIGHTS = {"error": "#c62828", "warning": "#b07800"}


class IssuesDock(QtWidgets.QDockWidget):
    """All errors and warnings; double-click goes to the field."""

    def __init__(self, vm, parent=None):
        super().__init__("Errors and warnings", parent)
        self.vm = vm
        self.setObjectName("issues_dock")
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderLabels(["Level", "Where", "Message"])
        self.tree.setRootIsDecorated(False)
        self.tree.setWordWrap(True)
        self.tree.itemDoubleClicked.connect(self._go)
        self.setWidget(self.tree)

    def refresh(self) -> None:
        self.tree.clear()
        rows = self.vm.issue_list()
        if not rows:
            QtWidgets.QTreeWidgetItem(self.tree, ["ok", "", "No errors or warnings."])
        for level, path, where, msg in rows:
            item = QtWidgets.QTreeWidgetItem(self.tree, [level, where, msg])
            item.setData(0, Qt.ItemDataRole.UserRole, path)
            item.setForeground(0, QtGui.QBrush(QtGui.QColor(LIGHTS.get(level, "#4a4a48"))))
            item.setToolTip(2, msg)
        self.tree.resizeColumnToContents(0)
        self.tree.resizeColumnToContents(1)

    def _go(self, item, column) -> None:
        path = item.data(0, Qt.ItemDataRole.UserRole)
        if path:
            self.vm.focus_field(path)


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, prefs: P.Preferences | None = None, prefs_path=None):
        super().__init__()
        self.prefs_path = prefs_path
        self.prefs = prefs if prefs is not None else P.load(prefs_path)
        self.vm = MainViewModel()                      # opens on the traction template (Paul, WP21 review)
        self.vm.apply_preferences(self.prefs)
        icon = Path(__file__).with_name("resources") / "fluxpathsim.png"     # WP27 program icon
        self.setWindowIcon(QtGui.QIcon(str(icon)) if icon.is_file()
                           else self.style().standardIcon(QtWidgets.QStyle.StandardPixmap.SP_DesktopIcon))

        self.inputs = InputPane(self.vm)
        self.inputs.on_wizard = self.open_wizard
        self.geometry_pane = GeometryPane(self.vm)
        self.results = ResultsPane(self.vm, message_fn=lambda t: self.statusBar().showMessage(t, 6000),
                                   start_dir_fn=self._start_dir)
        # Two full-window pages (Paul, CP9): Design = inputs + live cross-section; Results = the results tabs.
        self.splitter = QtWidgets.QSplitter(Qt.Orientation.Horizontal)
        for w in (self.inputs, self.geometry_pane):
            self.splitter.addWidget(w)
        self.splitter.setStretchFactor(0, 2)
        self.splitter.setStretchFactor(1, 3)
        self.pages = QtWidgets.QTabWidget()
        self.pages.setObjectName("pages")
        self.pages.addTab(self.splitter, "Design")
        self.pages.addTab(self.results, "Results")
        self.pages.setStyleSheet("QTabWidget#pages > QTabBar::tab { min-width: 110px; padding: 6px 14px; "
                                 "font-weight: bold; }")
        self.pages.currentChanged.connect(lambda i: self.results.results_changed(mark=False) if i == 1 else None)
        self.setCentralWidget(self.pages)
        self.issues = IssuesDock(self.vm, self)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.issues)
        self.issues.hide()

        self._workers: list = []
        self.compare_dialog = None
        self.femm_dialog = None
        self.dxf_dialog = None
        self.sweep_dialog = None
        self._make_actions()
        self._make_menus_and_toolbar()
        self._make_status_bar()
        self._connect_vm()
        self._restore_window()
        self.refresh_everything()

    # ---- construction -------------------------------------------------------------------------------------
    def _act(self, text, slot, shortcut=None, tip="", icon=None, enabled=True) -> QtGui.QAction:
        a = QtGui.QAction(text, self)
        if icon is not None:
            a.setIcon(self.style().standardIcon(icon))
        if shortcut is not None:
            a.setShortcut(QtGui.QKeySequence(shortcut))
        if tip:
            a.setToolTip(tip)
            a.setStatusTip(tip)
        a.triggered.connect(slot)
        a.setEnabled(enabled)
        return a

    def _make_actions(self) -> None:
        SP = QtWidgets.QStyle.StandardPixmap
        SK = QtGui.QKeySequence.StandardKey
        self.act_new = self._act("&New blank design", self.new_blank, SK.New, "Start an empty design", SP.SP_FileIcon)
        self.act_open = self._act("&Open...", self.open_dialog, SK.Open, "Open an .ipm.json design",
                                  SP.SP_DialogOpenButton)
        self.act_save = self._act("&Save", self.save, SK.Save, "Save the design", SP.SP_DialogSaveButton)
        self.act_save_as = self._act("Save &As...", self.save_as, SK.SaveAs, "Save under a new name")
        self.act_run = self._act("&Run", self.run, "F5", "Compute flux maps and performance (F5)",
                                 SP.SP_MediaPlay, enabled=False)
        self.act_cancel = self._act("&Cancel run", self.cancel_run, "Esc", "Stop the run in progress",
                                    SP.SP_MediaStop, enabled=False)
        self.act_export = self._act("&Export report...", self.export_report, None,
                                    "Save the results as a one-page PDF, JSON or CSV", enabled=False)
        self.act_export_femm = self._act("Export &FEMM model...", self.export_femm, None,
                                         "Write the design as a FEMM 4.2 model at a chosen operating point and rotor "
                                         "angle")
        self.act_export_dxf = self._act("Export &DXF...", self.export_dxf, None,
                                        "Write the lamination outlines (stator, rotor, magnets) as a DXF drawing for "
                                        "CAD or laser cutting")
        self.act_compare = self._act("&Compare designs...", self.open_compare, None,
                                     "Up to four designs on one torque-speed plot and side by side in a table")
        self.act_sweep = self._act("Parameter &sweep...", self.open_sweep, None,
                                   "Run the design over a range of one input and plot chosen results")
        self.act_wizard = self._act("&Winding wizard...", self.open_wizard, None,
                                    "Series turns per phase from turns per coil, parallel paths, layers and pitch")
        self.act_network = self._act("&MEC network", self.show_network, "Ctrl+3",
                                     "The magnetic circuit on the Results page: branch flux, MMF drop and B")
        self.act_page_design = self._act("&Design (inputs and geometry)", lambda: self.pages.setCurrentIndex(0), "Ctrl+1")
        self.act_page_results = self._act("&Results", lambda: self.pages.setCurrentIndex(1), "Ctrl+2")
        self.act_issues = self.issues.toggleViewAction()
        self.act_issues.setText("&Errors and warnings")
        self.act_quit = self._act("E&xit", self.close, SK.Quit)
        self.act_about = self._act("&About", self.about)
        self.template_actions = [self._act(label, lambda checked=False, k=key: self.new_from_template(k))
                                 for key, label in self.vm.templates()]

    def _make_menus_and_toolbar(self) -> None:
        mb = self.menuBar()
        m = mb.addMenu("&File")
        m.addAction(self.act_new)
        tm = m.addMenu("New from &template")
        for a in self.template_actions:
            tm.addAction(a)
        m.addAction(self.act_open)
        self.recent_menu = m.addMenu("Open &recent")
        m.addSeparator()
        m.addAction(self.act_save)
        m.addAction(self.act_save_as)
        m.addSeparator()
        m.addAction(self.act_export)
        m.addAction(self.act_export_femm)
        m.addAction(self.act_export_dxf)
        rm = mb.addMenu("&Run")
        rm.addAction(self.act_run)
        rm.addAction(self.act_cancel)
        m.addSeparator()
        m.addAction(self.act_quit)
        v = mb.addMenu("&View")
        v.addAction(self.act_page_design)
        v.addAction(self.act_page_results)
        v.addAction(self.act_network)
        v.addSeparator()
        v.addAction(self.act_issues)
        t = mb.addMenu("&Tools")
        t.addAction(self.act_wizard)
        t.addAction(self.act_compare)
        t.addAction(self.act_sweep)
        h = mb.addMenu("&Help")
        h.addAction(self.act_about)

        tb = self.addToolBar("Main")
        tb.setObjectName("main_toolbar")
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        new_btn = QtWidgets.QToolButton()
        new_btn.setDefaultAction(self.act_new)
        new_btn.setText("New")
        new_menu = QtWidgets.QMenu(new_btn)
        new_menu.addAction(self.act_new)
        for a in self.template_actions:
            new_menu.addAction(a)
        new_btn.setMenu(new_menu)
        new_btn.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        new_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        tb.addWidget(new_btn)
        for a in (self.act_open, self.act_save, self.act_run, self.act_cancel, self.act_export, self.act_compare,
                  self.act_sweep):
            tb.addAction(a)
        tb.addSeparator()
        tb.addWidget(QtWidgets.QLabel(" Units: "))
        self.unit_box = QtWidgets.QComboBox()
        self.unit_box.addItem("mm", "mm")
        self.unit_box.addItem("inch", "in")
        self.unit_box.setToolTip("Length unit for display and entry; everything else is SI.")
        self.unit_box.activated.connect(lambda i: self.vm.set_length_unit(self.unit_box.itemData(i)))
        tb.addWidget(self.unit_box)

    def _make_status_bar(self) -> None:
        sb = self.statusBar()
        self.validity_btn = QtWidgets.QToolButton()
        self.validity_btn.setAutoRaise(True)
        self.validity_btn.setToolTip("Click to show errors and warnings")
        self.validity_btn.clicked.connect(self.toggle_issues)
        self.cache_label = QtWidgets.QLabel("")
        self.run_label = QtWidgets.QLabel("")
        self.progress = QtWidgets.QProgressBar()
        self.progress.setMaximumWidth(220)
        self.progress.setTextVisible(True)
        self.progress.setVisible(False)
        for w in (self.validity_btn, self.cache_label, self.progress, self.run_label):
            sb.addPermanentWidget(w)

    def _connect_vm(self) -> None:
        vm = self.vm
        vm.on("document", lambda **k: self.inputs.rebuild())
        vm.on("tabs", lambda **k: self.inputs.rebuild())
        vm.on("fields", lambda paths=None, **k: self.inputs.refresh_fields())
        vm.on("derived", lambda **k: self.inputs.refresh_derived())
        vm.on("validation", lambda **k: (self.inputs.refresh_badges(), self.issues.refresh()))
        vm.on("geometry", lambda **k: (self.geometry_pane.schedule(), self.results.design_changed()))
        vm.on("status", lambda **k: (self.refresh_status(), self.results.refresh_banner()))
        vm.on("results", lambda **k: self.on_results())
        vm.on("progress", lambda done=0, total=0, **k: self.on_progress(done, total))
        vm.on("title", lambda **k: self.refresh_title())
        vm.on("run_state", lambda **k: self.refresh_run_state())
        vm.on("units", lambda **k: self.refresh_units())
        vm.on("select", lambda path, tab=None, **k: self.inputs.select(path, tab))
        vm.on("message", self.show_message)
        vm.on("file", self.remember_file)

    def _restore_window(self) -> None:
        p = self.prefs
        if p.window_geometry:
            self.restoreGeometry(QtCore.QByteArray.fromBase64(QtCore.QByteArray(p.window_geometry.encode())))
        else:
            self.resize(1500, 900)
        if p.window_state:
            self.restoreState(QtCore.QByteArray.fromBase64(QtCore.QByteArray(p.window_state.encode())))
        if len(p.splitter_sizes) == 2:
            self.splitter.setSizes(p.splitter_sizes)
        else:
            self.splitter.setSizes([560, 840])
        self.rebuild_recent_menu()

    # ---- refresh ------------------------------------------------------------------------------------------
    def refresh_everything(self) -> None:
        self.inputs.rebuild()
        self.issues.refresh()
        self.refresh_units()
        self.refresh_title()
        self.refresh_status()
        self.refresh_run_state()
        self.geometry_pane.redraw()

    def refresh_title(self) -> None:
        self.setWindowTitle(self.vm.title())

    def refresh_status(self) -> None:
        st = self.vm.status()
        parts = [st.validity]
        if st.n_warnings:
            parts.append(f"{st.n_warnings} warning{'s' if st.n_warnings != 1 else ''}")
        self.validity_btn.setText(", ".join(parts))
        colour = LIGHTS["error"] if st.n_errors else (LIGHTS["warning"] if st.n_warnings else "#2e7d32")
        self.validity_btn.setStyleSheet(f"QToolButton {{ color: {colour}; font-weight: bold; }}")
        self.cache_label.setText(st.cache)
        self.run_label.setText(" | ".join(x for x in (st.run or st.last_run, "results out of date" if st.stale
                                                      else "") if x))

    def refresh_run_state(self) -> None:
        busy = self.vm.run.busy
        self.act_run.setEnabled(self.vm.can_run)
        self.act_run.setToolTip("Compute flux maps and performance (F5)" if self.vm.can_run else
                                ("A run is in progress" if busy else self.vm.doc.run_blocker
                                 or "Fix the errors first (see the status bar)"))
        self.act_cancel.setEnabled(self.vm.can_cancel)
        self.act_export.setEnabled(self.vm.results is not None and not busy)
        self.act_export_femm.setEnabled(self.vm.doc.design is not None)
        self.act_export_dxf.setEnabled(self.vm.doc.design is not None)
        self.progress.setVisible(busy)
        if not busy:
            self.progress.reset()
        self.inputs.refresh_run_settings()

    def on_progress(self, done: int, total: int) -> None:
        if total and done < total:
            self.progress.setRange(0, total)
            self.progress.setValue(done)
            self.progress.setFormat("Flux maps %p%")
        else:                                             # after the maps: indeterminate
            self.progress.setRange(0, 0)

    def on_results(self) -> None:
        self.results.results_changed()
        if self.vm.results is not None and self.vm.run.state.value == "done":
            self.pages.setCurrentIndex(1)                  # a finished run shows its results
        self.refresh_run_state()

    def refresh_units(self) -> None:
        i = self.unit_box.findData(self.vm.length_unit)
        if i >= 0:
            self.unit_box.setCurrentIndex(i)
        self.geometry_pane.schedule()

    def toggle_issues(self) -> None:
        self.issues.setVisible(not self.issues.isVisible())
        if self.issues.isVisible():
            self.issues.refresh()

    # ---- messages and files -------------------------------------------------------------------------------
    def show_message(self, level: str = "info", text: str = "", **kw) -> None:
        if level == "error":
            QtWidgets.QMessageBox.warning(self, APP_TITLE, text)
        else:
            self.statusBar().showMessage(text, 6000)

    def remember_file(self, path=None, **kw) -> None:
        if path:
            self.prefs.add_recent(path)
            self.save_prefs()
            self.rebuild_recent_menu()

    def rebuild_recent_menu(self) -> None:
        self.recent_menu.clear()
        files = self.prefs.existing_recent()
        for f in files:
            a = self.recent_menu.addAction(Path(f).name)
            a.setToolTip(f)
            a.triggered.connect(lambda checked=False, f=f: self.open_path(f))
        self.recent_menu.setEnabled(bool(files))

    def _start_dir(self) -> str:
        if self.vm.doc.path is not None:
            return str(self.vm.doc.path.parent)
        return self.prefs.last_dir or str(Path.home())

    def maybe_save(self) -> bool:
        """Ask to save unsaved changes. Returns False if the user cancelled."""
        if not self.vm.unsaved_changes:
            return True
        B = QtWidgets.QMessageBox.StandardButton
        ans = QtWidgets.QMessageBox.question(
            self, APP_TITLE, f"Save changes to '{self.vm.doc.file_name}'?", B.Save | B.Discard | B.Cancel, B.Save)
        if ans == B.Save:
            return self.save()
        return ans == B.Discard

    # ---- actions ------------------------------------------------------------------------------------------
    def new_blank(self) -> None:
        if self.maybe_save():
            self.vm.new_blank()

    def new_from_template(self, key: str) -> None:
        if self.maybe_save():
            self.vm.new_from_template(key)

    def open_dialog(self) -> None:
        if not self.maybe_save():
            return
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open design", self._start_dir(), FILE_FILTER)
        if path:
            self.vm.open(path)

    def open_path(self, path) -> bool:
        if not self.maybe_save():
            return False
        return self.vm.open(path)

    def save(self) -> bool:
        if self.vm.needs_save_as:
            return self.save_as()
        return self.vm.save() is not None

    def save_as(self) -> bool:
        start = str(Path(self._start_dir()) / f"{self.vm.suggested_file_name()}.ipm.json")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save design as", start, FILE_FILTER)
        if not path:
            return False
        return self.vm.save(path) is not None

    def run(self) -> None:
        job = self.vm.start_run()
        if job is None:
            return
        self.progress.setRange(0, 0)
        self.progress.setFormat("Starting...")
        self.progress.setVisible(True)
        worker = RunWorker(job, self)
        # Bound slots of this window (a QObject in the GUI thread): Qt queues the worker's signals onto the GUI
        # thread, so the view-model and widgets are only ever touched there.
        worker.progressed.connect(self._on_worker_progress)
        worker.done.connect(self._on_worker_done)
        worker.finished.connect(self._reap_workers)
        self._workers.append(worker)
        worker.start()

    @QtCore.Slot(int, int, int)
    def _on_worker_progress(self, job_id: int, done: int, total: int) -> None:
        self.vm.job_progress(job_id, done, total)

    @QtCore.Slot(int, object)
    def _on_worker_done(self, job_id: int, outcome) -> None:
        self.vm.job_finished(job_id, outcome)

    @QtCore.Slot()
    def _reap_workers(self) -> None:
        for w in [w for w in self._workers if w.isFinished()]:
            self._workers.remove(w)
            w.deleteLater()

    def cancel_run(self) -> None:
        self.vm.cancel_run()

    def export_report(self) -> None:
        if self.vm.results is None:
            return
        start = str(Path(self._start_dir()) / f"{self.vm.suggested_file_name()}.pdf")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Export report", start, "PDF report (*.pdf);;JSON results (*.json);;CSV tables (*.csv)")
        if path:
            self.vm.export_report(path)

    def export_femm(self) -> None:
        """File > Export FEMM model... (modal dialog; the export runs on a worker thread)."""
        from .qt_tools import FemmExportDialog
        if self.vm.doc.design is None:
            self.show_message("error", "Fix the design's input errors before exporting a FEMM model.")
            return
        self.femm_dialog = FemmExportDialog(self, self)
        self.femm_dialog.exec()

    def export_dxf(self) -> None:
        """File > Export DXF... (modal dialog; the export is quick and runs directly)."""
        from .qt_tools import DxfExportDialog
        if self.vm.doc.design is None:
            self.show_message("error", "Fix the design's input errors before exporting a DXF.")
            return
        self.dxf_dialog = DxfExportDialog(self, self)
        self.dxf_dialog.exec()

    def open_compare(self) -> None:
        """Compare designs (non-modal). The first time, the current design is added."""
        from .qt_tools import CompareDialog
        if self.compare_dialog is None:
            self.compare_dialog = CompareDialog(self, self)
            if self.vm.doc.design is not None:
                self.compare_dialog.add_current()
        self.compare_dialog.show()
        self.compare_dialog.raise_()

    def open_wizard(self) -> None:
        """Tools > Winding wizard... (modal)."""
        from .qt_tools import WindingWizardDialog
        if self.vm.doc.design is None:
            self.show_message("error", "Fix the design's input errors before using the winding wizard.")
            return
        if self.vm.doc.design.stator.slot_type == "bar":          # WP33
            from .qt_tools import BarWizardDialog
            BarWizardDialog(self, self).exec()
            return
        WindingWizardDialog(self, self).exec()

    def open_sweep(self) -> None:
        from .qt_tools import SweepDialog
        if self.sweep_dialog is None:
            self.sweep_dialog = SweepDialog(self, self)
        else:
            self.sweep_dialog.reload_parameters()
        self.sweep_dialog.show()
        self.sweep_dialog.raise_()

    def show_network(self) -> None:
        """Results page, MEC network tab (View menu, Ctrl+3)."""
        self.pages.setCurrentIndex(1)
        self.results.tabs.setCurrentWidget(self.results.network)
        self.results.network.draw()

    def about(self) -> None:
        QtWidgets.QMessageBox.about(self, f"About {APP_TITLE}", version_text())

    # ---- preferences and close ----------------------------------------------------------------------------
    def save_prefs(self) -> None:
        self.vm.store_preferences(self.prefs)
        self.prefs.window_geometry = bytes(self.saveGeometry().toBase64()).decode()
        self.prefs.window_state = bytes(self.saveState().toBase64()).decode()
        self.prefs.splitter_sizes = [int(s) for s in self.splitter.sizes()]
        P.save(self.prefs, self.prefs_path)

    def closeEvent(self, event) -> None:            # noqa: N802 (Qt name)
        if not self.maybe_save():
            event.ignore()
            return
        self.vm.cancel_run()
        for dlg in (self.compare_dialog, self.sweep_dialog):
            if dlg is not None:
                dlg.close()
        for w in list(self._workers):              # let a cancelled run stop before the window goes (the envelope and
            w.wait(60000)                          # efficiency map after the flux maps cannot be interrupted)
        self.save_prefs()
        event.accept()


def _install_error_dialog() -> None:
    """Show unexpected errors in a dialog (and the console) instead of losing them; the window stays open."""
    import traceback

    def hook(etype, value, tb):
        text = "".join(traceback.format_exception(etype, value, tb))
        if sys.__stderr__ is not None:         # None in the windowed executable (no console)
            sys.__stderr__.write(text)
        box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Critical, APP_TITLE,
                                    f"Unexpected error: {etype.__name__}: {value}")
        box.setDetailedText(text)
        box.exec()
    sys.excepthook = hook


def main(argv=None, splash=None, timer=None) -> int:
    """Start the window. From the launcher, ``splash`` is the start-up splash (closed when the window shows, or
    before a start-up error) and ``timer`` records the stages (WP43)."""
    from . import splash as S

    argv = list(sys.argv if argv is None else argv)
    import matplotlib
    matplotlib.use("QtAgg")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(argv)
    app.setApplicationName(APP_TITLE)
    app.setOrganizationName(APP_TITLE)
    try:
        win = MainWindow()
        if timer is not None:
            timer.mark("window built (template drawn)")
        files = [a for a in argv[1:] if not a.startswith("-")]
        if files:
            S.message(splash, "design")
            win.vm.open(files[0])
            if timer is not None:
                timer.mark("design opened")
    except BaseException:
        S.close(splash)
        raise
    _install_error_dialog()
    win.show()
    S.close(splash, win)
    if timer is not None:
        timer.mark("window shown")
        timer.write()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
