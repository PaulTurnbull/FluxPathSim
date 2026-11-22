"""Live geometry pane (WP22, spec §6.1): the cross-section to scale, redrawn shortly after each valid edit.

One pole / modelled sector / full motor; colour by material, MEC region, or (after a run) flux density; zoom and pan
from the Matplotlib toolbar (kept across redraws until the view changes); hover names the region and the input that
sets it; click selects that input. Drawing is ``fluxpathsim.geometry.draw.draw_cross_section``.
"""

from __future__ import annotations

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PySide6 import QtCore, QtWidgets

from .geometry_view import GeometryHitTester

VIEW_LABELS = {"pole": "One pole", "sector": "Modelled sector", "full": "Full motor"}
COLOUR_LABELS = {"material": "Material", "regions": "MEC regions", "B_noload": "B at no load",
                 "B_rated": "B at rated point"}
REDRAW_DELAY_MS = 120
PART_NAMES = {"stator": "stator", "rotor": "rotor", "winding": "bars", "": "entry"}
MAX_BLOCKERS = 4


def blockers_html(blockers) -> str:
    """Rich text for the list of what stops the drawing: one line per error, then links to the inputs that can fix
    it (the field the error is on first, in bold). A click on a link selects that input."""
    import html as H
    lines = []
    for part, message, fields in list(blockers)[:MAX_BLOCKERS]:
        what = f"{PART_NAMES.get(part, part).capitalize()} not drawn" if part else "Entry error"
        links = ", ".join((f"<b>{_link(p, sym, tab)}</b>" if k == 0 else _link(p, sym, tab))
                          for k, (p, sym, tab) in enumerate(fields))
        lines.append(f'<span style="color:#c62828"><b>{what}:</b> {H.escape(message)}</span>'
                     + (f"<br>&nbsp;&nbsp;Change: {links}" if links else ""))
    if len(blockers) > MAX_BLOCKERS:
        lines.append(f"... and {len(blockers) - MAX_BLOCKERS} more (View > Errors and warnings)")
    return "<br>".join(lines)


def _link(path: str, symbol: str, tab: str) -> str:
    import html as H
    return f'<a href="{H.escape(path)}">{H.escape(symbol)}</a>{f" ({tab.capitalize()})" if tab else ""}'


class GeometryPane(QtWidgets.QWidget):
    def __init__(self, vm, parent=None):
        super().__init__(parent)
        self.vm = vm
        self.hits = GeometryHitTester()
        self._auto_lims = None
        self._last_view = None
        self.draw_ms = 0.0

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(QtWidgets.QLabel("<b>Geometry</b>"))
        bar = QtWidgets.QHBoxLayout()
        self.view_box = QtWidgets.QComboBox()
        for k, v in VIEW_LABELS.items():
            self.view_box.addItem(v, k)
        self.colour_box = QtWidgets.QComboBox()
        for k, v in COLOUR_LABELS.items():
            self.colour_box.addItem(v, k)
        bar.addWidget(QtWidgets.QLabel("View"))
        bar.addWidget(self.view_box)
        bar.addSpacing(12)
        bar.addWidget(QtWidgets.QLabel("Colour"))
        bar.addWidget(self.colour_box)
        bar.addStretch(1)
        lay.addLayout(bar)

        self.figure = Figure(figsize=(6, 6), layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.canvas.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)
        self.toolbar = NavigationToolbar2QT(self.canvas, self)
        lay.addWidget(self.toolbar)
        lay.addWidget(self.canvas, 1)
        self.note = QtWidgets.QLabel("")
        self.note.setStyleSheet("color: #b07800")
        self.hover = QtWidgets.QLabel(" ")
        self.hover.setStyleSheet("color: #4a4a48")
        # what stops the drawing, with links to the inputs that can fix it (Paul, 2026-11-21)
        self.blockers = QtWidgets.QLabel("")
        self.blockers.setWordWrap(True)
        self.blockers.setTextFormat(QtCore.Qt.TextFormat.RichText)
        self.blockers.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.LinksAccessibleByMouse)
        self.blockers.linkActivated.connect(self.vm.focus_field)
        self.blockers.setVisible(False)
        lay.addWidget(self.note)
        lay.addWidget(self.blockers)
        lay.addWidget(self.hover)

        self.timer = QtCore.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.redraw)
        self.view_box.activated.connect(lambda i: vm.set_geometry_view(self.view_box.itemData(i)))
        self.colour_box.activated.connect(lambda i: vm.set_geometry_colour(self.colour_box.itemData(i)))
        self.canvas.mpl_connect("button_press_event", self.on_click)
        self.canvas.mpl_connect("motion_notify_event", self.on_move)

    # ---- drawing ------------------------------------------------------------------------------------------
    def schedule(self) -> None:
        """Redraw after a short pause (typing does not redraw on every keystroke)."""
        self.timer.start(REDRAW_DELAY_MS)

    def refresh_controls(self) -> None:
        i = self.view_box.findData(self.vm.geometry_view)
        if i >= 0:
            self.view_box.setCurrentIndex(i)
        avail = self.vm.geometry_colours_available()
        model = self.colour_box.model()
        for j in range(self.colour_box.count()):
            item = model.item(j)
            if item is not None:
                item.setEnabled(self.colour_box.itemData(j) in avail)
        i = self.colour_box.findData(self.vm.geometry_colour)
        if i >= 0:
            self.colour_box.setCurrentIndex(i)

    def redraw(self) -> None:
        import time

        from fluxpathsim.geometry.draw import draw_cross_section

        t0 = time.perf_counter()
        self.refresh_controls()
        req = self.vm.geometry()
        keep = None
        if self.figure.axes and self._last_view == req.view and self._auto_lims is not None:
            ax0 = self.figure.axes[0]
            lims = (ax0.get_xlim(), ax0.get_ylim())
            if lims != self._auto_lims:                   # the user zoomed or panned: keep it
                keep = lims
        self.figure.clear()
        ax = self.figure.add_subplot(1, 1, 1)
        self.note.setText(req.note)
        html = blockers_html(getattr(req, "blockers", ()))
        self.blockers.setText(html)
        self.blockers.setVisible(bool(html))
        if req.design is None:
            ax.set_axis_off()
            ax.text(0.5, 0.5, req.note or "Nothing to draw.", ha="center", va="center", transform=ax.transAxes,
                    color="#6b6b6b")
            self.hits.update(None)
        else:
            try:
                draw_cross_section(req.design, view=req.view, ax=ax, color_by=req.color_by, B=req.B)
                self.hits.update(req.design)
            except Exception as e:                        # a drawing problem must not take the window down
                ax.clear()
                ax.set_axis_off()
                ax.text(0.5, 0.5, f"Cannot draw this geometry:\n{e}", ha="center", va="center",
                        transform=ax.transAxes, color="#c62828", wrap=True)
                self.hits.update(None)
        missing = [PART_NAMES[p] for p in ("stator", "rotor", "winding")
                   if any(b[0] == p for b in getattr(req, "blockers", ()))]
        if missing and req.design is not None:
            ax.text(0.5, 0.01, f"{' and '.join(missing).capitalize()} not drawn - see the list below the drawing",
                    ha="center", va="bottom", transform=ax.transAxes, color="#c62828", fontsize=9)
        self._auto_lims = (ax.get_xlim(), ax.get_ylim())
        if keep is not None:
            ax.set_xlim(*keep[0])
            ax.set_ylim(*keep[1])
        self._last_view = req.view
        self.canvas.draw_idle()
        self.draw_ms = (time.perf_counter() - t0) * 1e3

    # ---- mouse --------------------------------------------------------------------------------------------
    def _navigating(self) -> bool:
        return bool(getattr(self.toolbar, "mode", ""))      # zoom or pan active

    def on_move(self, event) -> None:
        if event.inaxes is None:
            self.hover.setText(" ")
            return
        self.hover.setText(self.vm.region_info(self.hits.hit(event.xdata, event.ydata)) or " ")

    def on_click(self, event) -> None:
        if event.inaxes is None or self._navigating() or getattr(event, "button", 1) != 1:
            return
        key = self.hits.hit(event.xdata, event.ydata)
        if key:
            self.vm.select_region(key)
