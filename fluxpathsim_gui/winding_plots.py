"""Winding drawings for the winding wizard (WP30 part 2, D104; Paul at CP-C). Qt-free Matplotlib.

- :func:`draw_slot_star`: the star of slots. Each slot's coil-side phasor at its electrical angle p x 2 pi k / Q,
  coloured by the phase of its first conductor position (dashed: return side), with the slot number.
- :func:`draw_slot_diagram`: the developed winding over one repeating section (at least two pole pitches): each slot's
  conductor positions coloured by phase (+ go side, hatched - return side), and above the slots the coils of every
  phase as arcs from their go slot to their return slot (coil span = the coil pitch), with the series / parallel
  connection of a phase written underneath.
- :func:`draw_hairpin_diagram` (WP33, D106, D117): a bar (hairpin) winding with both ends, one phase over the whole
  machine: the slots' bars side by side (position 0, nearest the opening, on the left of each slot), the crown end
  above (standard pins, special pins, the I-pin leads) and the weld end below (every weld, all of one span per hairpin
  layer: the twist is the same for every leg of a position), coloured by parallel path.
- :func:`draw_winding`: the star of slots with the developed or the hairpin diagram on one figure (the wizard's
  "Winding diagram" tab).
"""

from __future__ import annotations

import math

import numpy as np

from fluxpathsim.model import machine_sector
from fluxpathsim.winding import PHASES

PHASE_COLORS = ("#2a78d6", "#eb6834", "#1baf7a")     # as docs/winding_layout.png (dataviz categorical 1-3)
PATH_COLORS = ("#3d3c39", "#8e5bd0", "#c9478a", "#2a9fb0", "#b5651d", "#7a8a12", "#d4a017", "#5b7fa6")   # not the phase colours
INK, INK2, GRID = "#0b0b0b", "#52514e", "#e4e3df"


def slots_shown(lay) -> int:
    """Slots drawn in the developed diagram: one repeating section, at least two pole pitches, at most Q."""
    sec = machine_sector(lay.Q, lay.poles)
    n = sec.slots * (2 if sec.antiperiodic else 1)
    two_poles = math.ceil(2 * lay.Q / lay.poles)
    return int(min(lay.Q, max(n, two_poles, 6)))


def _slot_phase(lay, k: int, pos: int):
    for m in range(3):
        if lay.C[m, k, pos]:
            return m, int(lay.C[m, k, pos])
    return None, 0


def star_spokes(lay) -> list:
    """Spokes of the star of slots: (electrical angle in degrees, phase index, sign of the first conductor position,
    slot numbers from 1) for every distinct angle; slots on one spoke share an angle exactly."""
    ang = np.degrees(lay.slot_angles()) % 360
    spokes = {}
    for k in range(lay.Q):
        m, sgn = _slot_phase(lay, k, 0)
        if m is None:
            continue
        key = round(float(ang[k]), 6) % 360
        spokes.setdefault(key, [m, sgn, []])[2].append(k + 1)
    return [(a, m, sgn, slots) for a, (m, sgn, slots) in sorted(spokes.items())]


def draw_slot_star(ax, lay) -> None:
    """Star of slots (fundamental): one arrow per spoke at the slots' electrical angle, coloured by the phase of the
    first conductor position (dashed = return side), labelled with its slot numbers."""
    sp = star_spokes(lay)
    small = len(sp) > 18
    for a_deg, m, sgn, slots in sp:
        a = math.radians(a_deg)
        x, y = math.cos(a), math.sin(a)
        ax.plot([0, x], [0, y], color=PHASE_COLORS[m], lw=1.3, ls="-" if sgn > 0 else (0, (3, 2)),
                solid_capstyle="round")
        ax.plot([x], [y], marker="o", ms=3, color=PHASE_COLORS[m])
        lab = ",".join(str(k) for k in slots[:4]) + ("..." if len(slots) > 4 else "")
        ax.text(1.17 * x, 1.17 * y, f"{'+' if sgn > 0 else '-'}{PHASES[m]}\n{lab}", fontsize=5.5 if small else 6.5,
                color=INK2, ha="center", va="center", linespacing=0.95)
    ax.set_xlim(-1.45, 1.45)
    ax.set_ylim(-1.4, 1.4)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title("Star of slots (electrical angle; slot numbers)", fontsize=8.5, color=INK, loc="left")


def draw_slot_diagram(ax, lay, Nc: int = 1, a: int = 1) -> None:
    """Developed winding: conductor positions per slot and the coils as arcs (go slot -> return slot)."""
    from matplotlib.patches import Arc, Rectangle
    n = slots_shown(lay)
    P = lay.positions
    for k in range(n):
        for pos in range(P):
            m, sgn = _slot_phase(lay, k, pos)
            if m is None:
                continue
            if lay.arrangement == "side":        # position 0 (go side) beside the coil's tooth: the right half
                x, y, w, h = k + (P - 1 - pos) / P, 0, 1 / P, 1
            else:
                x, y, w, h = k, (P - 1 - pos) / P, 1, 1 / P
            ax.add_patch(Rectangle((x + 0.06, y + 0.04), w - 0.12, h - 0.08, fc=PHASE_COLORS[m], ec=INK2, lw=0.5,
                                   hatch=None if sgn > 0 else "////", alpha=1.0 if sgn > 0 else 0.75))
            ax.text(x + w / 2, y + h / 2, f"{'+' if sgn > 0 else '-'}{PHASES[m]}", ha="center", va="center",
                    fontsize=6.5 if n > 24 else 7.5, color="white", weight="bold")
    for k in range(1, n):
        ax.plot([k, k], [0, 1], color=INK2, lw=0.9)
    # coils as arcs above the slots: from the go side (centre of slot g) to the return side (centre of slot r)
    top = 1.0
    hmax = 0.0
    for m in range(3):
        for g, r in lay.coil_slots[m]:
            g, r = g % lay.Q, r % lay.Q
            fwd = (r - g) % lay.Q
            span = min(fwd, lay.Q - fwd) or lay.Q          # the coil's short way round (= the coil pitch)
            x0 = (g if fwd <= lay.Q - fwd else r) + 0.5
            if lay.arrangement == "side":             # tooth coil: from the right half to the next slot's left half
                x0, span = x0 + 0.25, span - 0.5
            h = 0.25 + 0.06 * min(span, 12)
            # a coil starting near the end of the machine wraps round: draw it shifted by -Q too, so it enters the
            # shown section from the left edge (Paul, D105); arcs are clipped at both edges
            for x in (x0, x0 - lay.Q):
                if x >= n or x + span <= 0:
                    continue
                hmax = max(hmax, h)
                ax.add_patch(Arc((x + span / 2, top), span, 2 * h, theta1=0, theta2=180, color=PHASE_COLORS[m],
                                 lw=1.0, alpha=0.9, clip_on=True))
    ax.set_xlim(0, n)
    ax.set_ylim(0, top + hmax + 0.12)
    ax.set_xticks(np.arange(n) + 0.5, [str(k + 1) for k in range(n)], fontsize=6.5)
    ax.set_yticks([])
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.set_xlabel("slot", fontsize=7.5, color=INK2)
    cpp = lay.coils_per_phase
    if lay.arrangement == "hairpin":           # D108: hairpin layers = rows of hairpins, 2 bars per slot each
        what = f"{lay.layers} hairpin layer{'s' if lay.layers > 1 else ''}, {2 * lay.layers} bars per slot"
    else:
        what = f"{lay.positions} coil side{'s' if lay.positions > 1 else ''} per slot"
    ax.set_title(f"Developed winding, slots 1-{n} of {lay.Q} ({what}, pitch {lay.pitch}; hatched = "
                 f"return side; arcs = coils)\n"
                 f"Each phase: {cpp} coils of {Nc} turns; {a} parallel path{'s' if a > 1 else ''} of "
                 f"{cpp // a if a else cpp} coils in series, Nph = {cpp * Nc // a if a else '-'}",
                 fontsize=8.5, color=INK, loc="left")


def bar_x(lay, slot: int, pos: int) -> float:
    """x of a bar in the hairpin diagram: slot k spans [k, k + 1], its bars side by side, position 0 on the left."""
    n = lay.positions
    return slot + 0.15 + 0.7 * (pos + 0.5) / n


def _short(x1: float, x2: float, Q: int) -> tuple[float, float]:
    """x2 moved by +-Q so that x1 -> x2 is the short way round."""
    d = (x2 - x1 + Q / 2) % Q - Q / 2
    return x1, x1 + d


def _clipped(ax, xs, ys, Q, **kw):
    """Draw a polyline that may run off either edge, also shifted by -Q / +Q (wrap round, D105)."""
    xs = np.asarray(xs, float)
    for sh in (0.0, -Q, Q):
        x = xs + sh
        if x.max() < 0 or x.min() > Q:
            continue
        ax.plot(x, ys, clip_on=True, **kw)


def draw_hairpin_diagram(ax, scheme, phase: int = 0) -> None:
    """Both ends of a hairpin winding for one phase (WP33, D106, D117). Bars of the phase in its colour (solid + bar,
    dashed - bar), other phases' bars grey. Crown end above: standard pins as thin arcs, special pins (steps, layer
    changes, the jumper) as thick dashed arcs with a letter, I-pin leads as stubs labelled A1.. / N. Weld end below:
    every weld as a V (all legs of a position twisted alike, so every V of a hairpin layer has the same span)."""
    from matplotlib.patches import Rectangle
    lay = scheme.layout
    Q, n, L = lay.Q, lay.positions, lay.layers
    col_ph = PHASE_COLORS[phase]
    for k in range(Q):                                           # slot outlines (active length: y 0..1)
        ax.add_patch(Rectangle((k + 0.1, 0), 0.8, 1, fc="#f4f3ef", ec=GRID, lw=0.5, zorder=0))
        for pos in range(n):
            m, sgn = _slot_phase(lay, k, pos)
            x = bar_x(lay, k, pos)
            mine = m == phase
            ax.plot([x, x], [0.02, 0.98], color=col_ph if mine else "#c9c8c3", lw=0.9 if mine else 0.5,
                    ls="-" if sgn > 0 or not mine else (0, (2, 1.5)), zorder=1)
    lw = 0.8 if Q * n > 300 else 1.1
    t = np.linspace(0, math.pi, 25)
    letter = {"step": "S", "layer change": "L", "jumper": "J"}
    for c in scheme.of(phase):
        pc = PATH_COLORS[c.path % len(PATH_COLORS)]
        if c.kind in ("pin", "special"):
            (s1, p1), (s2, p2) = c.a, c.b
            x1, x2 = _short(bar_x(lay, s1, p1), bar_x(lay, s2, p2), Q)
            h = 0.15 + 0.45 * (min(p1, p2) // 2 + 1) / (L + 1) + (0.12 if c.kind == "special" else 0.0)
            xs = 0.5 * (x1 + x2) - 0.5 * (x2 - x1) * np.cos(t)
            ys = 1.0 + h * np.sin(t)
            if c.kind == "pin":
                _clipped(ax, xs, ys, Q, color=pc, lw=lw, alpha=0.8, zorder=2)
            else:
                _clipped(ax, xs, ys, Q, color=pc, lw=lw + 1.0, ls=(0, (3, 1.5)), zorder=3)
                xm = (0.5 * (x1 + x2)) % Q
                ax.text(xm, 1.0 + h + 0.03, letter.get(c.note, "X"), color=pc, fontsize=6, ha="center",
                        va="bottom", weight="bold", zorder=4)
        elif c.kind == "weld":
            (s1, p1), (s2, p2) = c.a, c.b
            x1, x2 = _short(bar_x(lay, s1, p1), bar_x(lay, s2, p2), Q)
            xm = 0.5 * (x1 + x2)
            d = -(0.15 + 0.6 * (min(p1, p2) // 2 + 1) / (L + 1))
            _clipped(ax, [x1, xm, x2], [0, d, 0], Q, color=pc, lw=lw, alpha=0.85, zorder=2)
            _clipped(ax, [xm], [d], Q, color=pc, marker="o", ms=2.0, lw=0, zorder=3)
        elif c.kind in ("lead", "neutral"):
            s1, p1 = c.a
            x1 = bar_x(lay, s1, p1)
            yt = 1.95 if c.kind == "lead" else 1.85
            ax.plot([x1, x1], [1.0, yt], color=pc, lw=lw + 0.8, zorder=4)
            lab = f"{PHASES[phase]}{c.path + 1}" if c.kind == "lead" else "N"
            ax.text(x1, yt + 0.03 + 0.07 * (c.path % 4), lab, color=pc, fontsize=6.5, ha="center", va="bottom",
                    weight="bold")
    ax.axhline(0, color=INK2, lw=0.5)
    ax.axhline(1, color=INK2, lw=0.5)
    ax.text(-0.3, 1.4, "crown end", rotation=90, fontsize=7, color=INK2, ha="right", va="center")
    ax.text(-0.3, -0.4, "weld end", rotation=90, fontsize=7, color=INK2, ha="right", va="center")
    ax.set_xlim(-0.6, Q + 0.6)
    ax.set_ylim(-0.95, 2.35)
    step = 1 if Q <= 36 else (3 if Q <= 72 else 6)
    ax.set_xticks(np.arange(0, Q, step) + 0.5, [str(k + 1) for k in range(0, Q, step)], fontsize=6.5)
    ax.set_yticks([])
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    ax.set_xlabel("slot", fontsize=7.5, color=INK2)
    cnt = scheme.counts(phase)
    per = len(scheme.paths[phase][0])
    shapes = len(scheme.special_pins(phase))
    tw = abs(scheme.weld_span) / 2
    ax.set_title(f"Phase {PHASES[phase]}, both ends: {L} hairpin layer{'s' if L > 1 else ''} ({n} bars per slot), "
                 f"pitch {lay.pitch}; {scheme.a} parallel path{'s' if scheme.a > 1 else ''} of {per} weld pairs "
                 f"(colours){'' if scheme.balanced else ' - PATHS UNBALANCED'}\n"
                 f"Crown end: {cnt['pin']} standard pins (span {lay.pitch}), {cnt['special']} special pins (dashed: "
                 f"S step {cnt['step']}, L layer change {cnt['layer change']}, J jumper {cnt['jumper']}; "
                 f"{shapes} shape{'s' if shapes != 1 else ''}), {cnt['I-pin']} I-pins (leads "
                 f"{PHASES[phase]}1-{PHASES[phase]}{scheme.a}, star ends N)\n"
                 f"Weld end: {cnt['weld']} welds, every leg twisted {tw:g} slots (weld span "
                 f"{abs(scheme.weld_span)}). A generated scheme, not a manufacturer's.",
                 fontsize=7.6, color=INK, loc="left")


def draw_winding(fig, lay, Nc: int = 1, a: int = 1, phase: int = 0) -> None:
    """Star of slots (left) and developed winding (right) on ``fig`` (cleared first); for a bar (hairpin) winding
    the right-hand diagram shows both ends of one phase (D106)."""
    fig.clear()
    hairpin = lay.arrangement == "hairpin"
    gs = fig.add_gridspec(1, 2, width_ratios=[1, 3.4 if hairpin else 2.6], wspace=0.06 if hairpin else 0.08,
                          left=0.01, right=0.99, top=0.80 if hairpin else 0.84, bottom=0.14)
    draw_slot_star(fig.add_subplot(gs[0]), lay)
    ax = fig.add_subplot(gs[1])
    if hairpin:
        from fluxpathsim.winding import hairpin_scheme
        try:
            sch = hairpin_scheme(lay, a)
        except ValueError as e:
            ax.axis("off")
            ax.text(0.5, 0.5, str(e), ha="center", va="center", fontsize=8, color=INK2, transform=ax.transAxes)
            return
        draw_hairpin_diagram(ax, sch, phase)
    else:
        draw_slot_diagram(ax, lay, Nc, a)
