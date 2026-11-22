# Support

FluxPathSim is a personal open-source project, maintained in spare time. There is **no guaranteed support, response
time or fix**, and no paid support. That said, feedback is genuinely wanted, especially during the reviewer
preview.

- **Questions, ideas, "how do I model ...":** GitHub **Discussions**.
- **Bugs:** a GitHub **Issue** using the bug-report template. Attach the design file (`.ipm.json`), the steps to
  reproduce, what you expected, and the output of `FluxPathSim-console.exe --self-test` (or
  `python -m fluxpathsim_gui --self-test`). Remove anything confidential from a design before attaching it: issues
  are public.
- **Validation data** (a motor with published dimensions and test or FEA results) is the most useful contribution
  of all; open a Discussion first.

Before asking, please check the [user guide](docs/USER_GUIDE.md) (section 13, Troubleshooting) and the
[known limits](docs/THEORY_MANUAL.md) in the theory manual.

Results are engineering estimates without warranty (see `LICENSE`): verify them independently, for example with
the FEMM export, before relying on them for hardware.
