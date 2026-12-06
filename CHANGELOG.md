# Changelog

Version numbers follow `MAJOR.MINOR.PATCH`. D-numbers refer to `DECISIONS.md`.

## Unreleased (1.1.2)

- **PyPI page** (D138): a short description of its own (`packaging/PYPI_README.md`), with no pictures or links into
  the repository, and project links to the website, documentation, source, issues, changelog and support page.
- **Documentation** (D138): theory manual brought to 1.1.1 (efficiency-map solver, speed table, start-up times);
  signing and verification status in the user guide and README; the manuals are also published on fluxpathsim.com.
- **Website** (D139): fluxpathsim.com, built from `website/` in this repository (Zensical, GitHub Pages); the user
  guide shows the bar-slot and double-V parameter sketches.

## 1.1.1 — 2026-12 (reviewer fixes)

Fixes from the feedback of the 1.1.0 reviewers.

- **Efficiency and loss maps** (D135): the colour now fills the whole region under the torque-speed curve (the
  torque levels follow each speed's envelope and the speeds start at standstill; below 50 % efficiency, towards zero
  torque or speed, is shown in grey). A new solver treats each speed's points together: a coarse 20 x 20 map takes
  under a second (was about 20 s for 30 x 30), a fine 50 x 50 map a few seconds, with efficiency within 0.04
  points of the previous point-by-point search. The maps are computed by default (*Efficiency and loss maps* in
  the run settings, with *Coarse* / *Fine*); the design's *Speed points on envelope* sets the torque-speed curve
  only.
- **MEC network view**: a branch that crosses the edge of the modelled sector is drawn as two pieces ending at the
  sector edges, instead of a line through the region that is not modelled.
- **Input rows** (D136): fields and units stay in the same place on every tab (one label width and one field
  width for all tabs), rows are shaded alternately, and the row being edited is highlighted with a bold label that
  never wraps to a second line.
- **Start-up splash**: a window with the name, version and a status line appears as soon as the program starts
  (the Windows executable shows an image even before Python starts); `--startup-timing` writes the time of each
  start-up stage to `startup_timing.txt` in the settings folder.
- **Verifiable releases** (D137): releases are built by GitHub Actions from the tagged source, with SHA-256
  checksums (and signed build-provenance attestations once the repository is public), and published to PyPI
  (`pip install "fluxpathsim[gui]"`) when the draft release is published. See the README, *Installing and
  verifying*.
- Design check on the rotor surface speed at maximum speed (D133): a warning above 100 m/s (fillets in the magnet
  slots and a structural FEA recommended against fatigue) and above 120 m/s (risk of structural failure, structural
  FEA required). A rule of thumb until a stress model is added.
- Golden-guard tolerance for search-located envelope currents and efficiencies (D134, from a CI run on Python 3.11).

## 1.1.0 — 2026-11 (reviewer preview)

First public release, to a small group of reviewers, under the name **FluxPathSim** (developed as IPM-MEC;
renamed in D131, website https://fluxpathsim.com). Version 1.0 was never released separately; its content is
included here.

**Model (v1, validated at CP11, D90)**
- Nonlinear MEC of the smallest repeating machine sector, solved by a mesh (loop-flux) Newton method; flux maps
  λd, λq (id, iq) averaged over rotor positions; MTPA, flux weakening, MTPV, efficiency and loss maps.
- Bar ("I") and V rotors with segmented magnet faces (D83) and no air-gap permeance over the bridge spans (D89).
- Round-wire distributed and tooth-coil windings, AWG wire selection, end-winding leakage.

**Added in 1.1**
- Bar (hairpin) windings: parallel-sided slots with tapered teeth, 1-6 hairpin layers, hairpin end turns and
  end-winding leakage, Dowell AC resistance in the voltage equation and losses, generated connection scheme and
  winding diagram (D108-D117).
- Double-V rotors (D120-D124) and surface-magnet rotors with optional sleeve (D125), with a fast small flux map
  and an id = 0 control option (D127).
- Export to FEMM (`.fem`, full machine, any operating point; D96) and DXF lamination outlines (D99).
- Winding wizard for round wire and bars, with back-EMF targets and the winding diagram; active-part masses
  (D101-D104).
- Input entry: drawing-critical inputs first, every geometry error names and highlights the inputs that can fix it
  (D128); rotor outer diameter entered and air gap calculated (D129).
- FEMM validation of the new features: hairpin V-rotor motor 13 / 13, Ref-W double V 17 / 17, Ref-S surface
  magnets on the MTPA stage, all within the CP11 accuracy statement.
- Self-test extended to surface-magnet and double-V runs and to FEMM and DXF export.

**Known gaps:** see `docs/THEORY_MANUAL.md` §9.3-9.4. The ±20 % robustness sweep of every input (WP26) is still to
be done; outer-rotor machines are postponed (D128).
