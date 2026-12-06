# About

## The author

Dr. Paul F. Turnbull spent 17 years as Technical Specialist for Electric Drive Development at General Motors,
after holding similar roles at Ford and Visteon. He is now an independent consultant who occasionally works with
Munro & Associates on specific projects, and has appeared on the MunroLive YouTube channel.

Paul created FluxPathSim as a tool for permanent magnet motor developers, and for anyone curious about how these
motors work. The best way to learn about motors is to see for yourself how performance changes as you vary the
dimensions and parameters.

## How it was made

Paul conceived, specified and directed FluxPathSim, reviewed every stage and ran the finite-element validation.
Most of the code and documentation was written by Anthropic's Claude AI model working under his direction, through
a sequence of planned work packages and checkpoints. Every design decision, and who made it, is recorded in
[DECISIONS.md](https://github.com/PaulTurnbull/FluxPathSim/blob/main/DECISIONS.md).

## Acknowledgements

- **Roy Schultz** (Ford, GE), whose advice led FluxPathSim to the mesh (loop-flux) formulation for its nonlinear
  solver. In the mid-1990s he found that nodal (scalar-potential) magnetic equivalent circuits become stiff near
  saturation and that some solvers fail to converge, an observation that predates the published comparisons.
- **Oak Ridge National Laboratory**, for the published reports on the 2004 Prius motor used for the Prius reference
  design.
- **David Meeker**, for [FEMM](https://www.femm.info), used for every validation run.
- The work stands on the shoulders of the giants of electric machines, among them Charles Steinmetz and
  Philip L. Alger.

## Licence

FluxPathSim is free and open source under the
[Apache License 2.0](https://github.com/PaulTurnbull/FluxPathSim/blob/main/LICENSE): you may use, modify and
redistribute it, commercially or not, provided you keep the copyright and licence notices. It comes **without
warranty**: results are estimates, to be verified independently before they are relied on for hardware, safety or
commercial decisions. Third-party components are listed in
[THIRD_PARTY_NOTICES.md](https://github.com/PaulTurnbull/FluxPathSim/blob/main/THIRD_PARTY_NOTICES.md).

Copyright © 2026 Paul F. Turnbull. FluxPathSim is not affiliated with Toyota or the maker of any motor used as a
benchmark.

## Contact

hello@fluxpathsim.com. Bug reports and questions are best on
[GitHub](https://github.com/PaulTurnbull/FluxPathSim/issues), where others can find the answers.
