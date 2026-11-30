"""WP42 (D136, reviewer issue 5): input labels sit next to their fields (right-aligned, narrow columns, spare width at
the far right), rows are shaded alternately, and the row being edited is highlighted with a bold label. The rules
are Qt-free (``row_style``); the Qt layer is smoke-tested on the fake Qt here and judged by eye on a real screen."""

import sys

import pytest

from fluxpathsim_gui import row_style as RS


def test_columns_put_spare_width_at_the_far_right():
    assert RS.STRETCH == (0, 0, 0, 0, 1) and RS.N_COLUMNS == 4
    assert len(RS.STRETCH) == RS.N_COLUMNS + 1 and 0 < RS.LABEL_GAP_PX <= 12


def test_labels_left_aligned_and_header_text_boxes_stretch():
    """Paul after D136: left-aligned labels; Name and Description keep wide text boxes."""
    assert RS.LABEL_ALIGN == "left" and RS.HEADER_STRETCH == (0, 1)


def test_shared_column_widths_fit_the_longest_bold_label():
    """One label width and one field width for every tab, so fields do not move between tabs; the label column
    is the longest label measured in bold plus spare, so highlighting never wraps it."""
    lw, fw = RS.column_widths([120, 233, 180], [90, 140, 101])
    assert lw == 233 + RS.LABEL_SPARE_PX and fw == 140
    assert RS.column_widths([10_000], [0]) == (RS.LABEL_MAX_PX, RS.FIELD_MIN_PX)
    assert RS.column_widths([], []) == (RS.LABEL_SPARE_PX, RS.FIELD_MIN_PX)
    assert RS.LABEL_SPARE_PX >= 8


def test_rows_alternate_and_the_edited_row_stands_out():
    assert [RS.shaded(i) for i in range(4)] == [False, True, False, True]
    assert RS.ROW_SHADE in RS.band_style(1) and RS.ROW_PLAIN in RS.band_style(0)
    for i in range(3):
        st = RS.band_style(i, editing=True)
        assert RS.ROW_EDITING in st and RS.ROW_EDGE_EDITING in st
    assert len({RS.ROW_PLAIN, RS.ROW_SHADE, RS.ROW_EDITING}) == 3


def test_label_is_bold_only_while_edited():
    t = "Stator outer diameter  <i>Dso</i>"
    assert RS.label_html(t) == t
    assert RS.label_html(t, editing=True) == f"<b>{t}</b>"
    assert RS.label_html(t, True, "> ").startswith("<b>> ") and RS.plain("a<b") == "a&lt;b"


@pytest.fixture
def fake_qt(monkeypatch):
    from tests import _fake_qt
    _fake_qt.install(monkeypatch)
    gui = [m for m in sys.modules if m.startswith("fluxpathsim_gui.qt_") or m == "fluxpathsim_gui.app"]
    for m in gui:
        sys.modules.pop(m, None)
    yield
    for m in [m for m in sys.modules if m.startswith("fluxpathsim_gui.qt_") or m == "fluxpathsim_gui.app"]:
        sys.modules.pop(m, None)


def test_field_rows_track_the_edited_row(fake_qt):
    from fluxpathsim_gui import qt_inputs as Q
    from fluxpathsim_gui.viewmodel import MainViewModel

    vm = MainViewModel()
    pane = Q.InputPane(vm)
    rows = pane.all_rows()
    assert len(rows) > 20
    tab_rows = list(pane.tab_widgets["stator"].rows.values())
    assert [r.index for r in tab_rows[:3]] == [0, 1, 2]
    a, b = tab_rows[0], tab_rows[1]
    pane.focus_changed(None, a.editor)
    assert a.editing and not b.editing
    pane.focus_changed(a.editor, b.editor)
    assert b.editing and not a.editing
    pane.focus_changed(b.editor, None)
    assert not any(r.editing for r in rows)
    lw, fw = pane.align_columns()                         # the fake Qt measures nothing: the floor values
    assert (lw, fw) == pane.column_px and fw >= RS.FIELD_MIN_PX
    assert all(r.plain_label for r in rows)
