"""How input rows look (WP42, D136, reviewer issue 5): Qt-free rules used by :mod:`fluxpathsim_gui.qt_inputs`.

Each input row is label, field, unit and (where there is one) the Override box, with its message line under it.
Labels are left-aligned. The label column and the field column have the same widths on every tab (the longest label
of any tab, measured in bold so the highlighted label never wraps, and the widest field of any tab), so fields and
units stay in the same place when switching tabs (Paul, after D136: moving boxes are hard for some readers); spare
width goes to the far right. Rows are shaded alternately across label, field, unit and override; the row being
edited gets a tinted band and a bold label. The Name and Description rows at the top keep left-aligned labels and
text boxes that stretch across the pane.
"""

from __future__ import annotations

from html import escape

#: band colours: even rows plain, odd rows shaded; the row being edited tinted
ROW_PLAIN = "transparent"
ROW_SHADE = "#f1efea"
ROW_EDITING = "#fdf0c8"
ROW_EDGE_EDITING = "#e0b84c"

#: grid columns: label, field, unit, Override; a last empty column takes the spare width
N_COLUMNS = 4
STRETCH = (0, 0, 0, 0, 1)
LABEL_ALIGN = "left"
LABEL_GAP_PX = 8                     # space between a label and its field
LABEL_SPARE_PX = 20                  # on top of the longest label in bold (covers the drawing-aid marker too)
LABEL_MAX_PX = 360                   # a label wider than this (in bold) wraps
FIELD_MIN_PX = 110                   # narrowest field column
HEADER_STRETCH = (0, 1)              # Name / Description rows: the text box takes the spare width


def column_widths(label_widths, field_widths) -> tuple[int, int]:
    """Widths of the label and field columns shared by every tab: the longest label (bold, plus spare, capped)
    and the widest field (at least FIELD_MIN_PX)."""
    lw = max([int(w) for w in label_widths if w and w > 0] or [0]) + LABEL_SPARE_PX
    fw = max([int(w) for w in field_widths if w and w > 0] or [0])
    return min(lw, LABEL_MAX_PX), max(fw, FIELD_MIN_PX)


def shaded(index: int) -> bool:
    """Whether the index-th row of a tab (0-based) is shaded."""
    return index % 2 == 1


def band_style(index: int, editing: bool = False) -> str:
    """Style sheet of the band behind a row."""
    if editing:
        return (f"background-color: {ROW_EDITING}; border-left: 3px solid {ROW_EDGE_EDITING}; "
                "border-radius: 2px;")
    return f"background-color: {ROW_SHADE if shaded(index) else ROW_PLAIN}; border: none;"


def label_html(text: str, editing: bool = False, marker: str = "") -> str:
    """Label text (rich text; ``text`` may hold the symbol's <i> markup), bold while the row is edited."""
    body = marker + text
    return f"<b>{body}</b>" if editing else body


def plain(text: str) -> str:
    """Escape plain text for a rich-text label."""
    return escape(text)
