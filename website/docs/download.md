# Download and install

**Version 1.1.1**, released 30 November 2026. Free under the Apache License 2.0.
[What changed](news.md).

## Windows executable (no Python needed)

[Download the latest release](https://github.com/PaulTurnbull/FluxPathSim/releases/latest){ .md-button .md-button--primary }

1. On the release page, download `FluxPathSim-1.1.1-win64.zip` (and `SHA256SUMS.txt` if you want to check it).
2. Unzip it anywhere, for example into `Documents`.
3. Double-click `FluxPathSim\FluxPathSim.exe`. A start-up window appears at once; the first start can take 10-20 s
   while Windows checks the new files, later starts are quicker.
4. If Windows says *Windows protected your PC*, click **More info > Run anyway**. See
   [why Windows warns](#why-windows-warns) below.

Requirements: 64-bit Windows 10 or 11. Nothing else to install.

To check the installation, run `FluxPathSim-console.exe --self-test` from the same folder. It takes about 20 s
and ends with *Self-test passed.*

## With Python (Windows, macOS, Linux)

Python 3.11 or later:

```
pip install "fluxpathsim[gui]"
fluxpathsim
```

`fluxpathsim --self-test` checks the installation. Without `[gui]` you get the engine only, for scripts; the
[user guide, section 11](guide/index.md#11-scripting) shows how to use it.

## From source

The source code is on [GitHub](https://github.com/PaulTurnbull/FluxPathSim). Clone it, then
`pip install -e ".[gui]"` and `python -m fluxpathsim_gui`. On Windows, `SETUP.bat` then `FluxPathSim.bat` do the
same.

## Checking a download

Every release is built by GitHub Actions from the tagged source code, on GitHub's machines, not on anyone's PC.

- **Checksum:** `SHA256SUMS.txt` on the release page lists the SHA-256 of each file. In PowerShell,
  `Get-FileHash FluxPathSim-1.1.1-win64.zip` prints the file's; the two must match.
- **Build provenance:** releases built since the repository became public also carry a signed attestation naming
  the repository, commit and workflow that built each file. With the [GitHub CLI](https://cli.github.com):

```
gh attestation verify FluxPathSim-<version>-win64.zip -R PaulTurnbull/FluxPathSim
```

A file altered after the build fails this check. Versions 1.1.0 and 1.1.1 were built the same way while the
repository was private, so they have checksums only.

## Why Windows warns

The executable is not code-signed, so Windows SmartScreen warns the first time it runs. A signature alone would not
remove the warning for a new program: since 2024 each new file has to build reputation with Microsoft, whatever
the certificate. A Microsoft Store version, which Microsoft signs, is planned. Until then, the checks above or
installing with `pip` are the way to be sure of what you run.

## Getting started

The program opens on the Prius template: press **Run** (F5). *File > New from template* offers five reference
designs, from a 48 V oil pump to a hairpin double-V traction motor. The [user guide](guide/index.md) walks through
the window, every input and every result.
