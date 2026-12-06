# Screenshots for the website (launch stage 3)

Ten pictures for the Gallery page (`docs/gallery.md`), taken from the FluxPathSim **1.1.1** window on Windows.
Save each as PNG in `website/docs/img/screens/` under the file name given; the site build and the tests look for
exactly these names.

**Before you start**

- Window maximised on a 1920 × 1080 screen (or about 1600 × 1000 if larger), Windows light theme, display scaling
  100-125 %.
- *Run settings* (Operating tab): defaults (21 × 21 grid, 5 positions), *Efficiency and loss maps* on.
- Capture the program window only: **Alt+PrtScn**, then paste into Paint and save as PNG, or use the Snipping Tool
  in *Window* mode. No other windows, file paths or personal folders in view (the title bar shows only the design
  name).
- Keep the mouse pointer off the picture, or on the item being shown.

| # | File name | Design (File > New from template) | What to show |
|---|---|---|---|
| 1 | `design-page.png` | Traction motor (Ref-V, 2004 Prius) | Design page, **Rotor** tab. Geometry pane: View *Full motor*, Colour *Material*. |
| 2 | `cross-section-flux-density.png` | Prius, after Run (F5) | Design page (Ctrl+1), any tab. Geometry pane: View *Modelled sector*, Colour *B at rated point*. |
| 3 | `results-summary.png` | Prius, after Run | Results page, **Summary** tab, scrolled so the design checks with their lights are in view. |
| 4 | `torque-speed.png` | Traction motor, hairpin, double V (Ref-W), after Run | Results page, **Torque-speed** tab. |
| 5 | `flux-maps.png` | Prius, after Run | Results page, **Flux maps** tab. |
| 6 | `efficiency-map.png` | Prius, Run settings *Efficiency and loss maps: Fine*, after Run | Results page, **Losses** tab (loss map and efficiency map side by side). |
| 7 | `mec-network.png` | Prius, after Run | Results page, **MEC network** tab: operating point *rated point*, branches coloured by flux density \|B\|. |
| 8 | `winding-wizard.png` | Traction motor, hairpin (Ref-H) | Winding tab > **Winding wizard...**, then its **Winding diagram** tab. |
| 9 | `compare.png` | Ref-H open; in Compare add the Ref-W template (save it first as a file if Compare asks for one) | Tools > **Compare designs**, after it has run both: the torque-speed plot and the table of quantities. |
| 10 | `sweep.png` | Prius | Tools > **Parameter sweep**: Rotor > *Magnet thickness* over its default range (0.8× to 1.2×, 5 steps); outputs *Rated shaft torque*, *Maximum power*, *Magnet mass*. After it has run. |

If a window is taller than the screen, capture the part named in *What to show*. Pictures may be cropped; keep
them at least 1200 pixels wide so text stays readable.

**Taken 6 Dec 2026** by Claude with computer use on Paul's PC (window about 1900 × 1040 px, captured in native
tiles and stitched; run settings temporarily set to the defaults and the fine map, then restored). To retake one, keep
the same file name.
