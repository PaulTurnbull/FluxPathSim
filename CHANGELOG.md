# Changelog

Version numbers follow `MAJOR.MINOR.PATCH`. D-numbers refer to `DECISIONS.md`.

## Unreleased

- Design check on the rotor surface speed at maximum speed (D133): a warning above 100 m/s (fillets in the magnet
  slots and a structural FEA recommended against fatigue) and above 120 m/s (risk of structural failure, structural
  FEA required). A rule of thumb until a stress model is added.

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
