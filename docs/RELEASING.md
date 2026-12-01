# Making a release

Releases are built by GitHub Actions from a version tag (`.github/workflows/release.yml`, D137), so the files people
download come from the public source on a clean machine and can be checked (README, *Installing and verifying*).
`BUILD_EXE.bat` is for trying a build on your own PC; it is not how releases are made.

## Once: set up PyPI and the approval step

1. **PyPI account.** Create an account at [pypi.org](https://pypi.org) and turn on two-factor authentication
   (required for publishing).
2. **Trusted publisher.** On PyPI: *Your account > Publishing > Add a new pending publisher* (the project does not
   exist yet; the first upload creates it). Enter:
   - PyPI project name: `fluxpathsim`
   - Owner: the GitHub user or organisation that owns the repository
   - Repository name: `FluxPathSim`
   - Workflow name: `release.yml`
   - Environment name: `pypi`

   No password or token is stored anywhere: PyPI checks the identity of that workflow when it uploads.
3. **The `pypi` environment on GitHub.** In the repository: *Settings > Environments > New environment* `pypi`. It
   needs no rules: its name only has to match the trusted publisher on PyPI. Your approval is pressing **Publish**
   on the draft release (step 4 below); nothing goes to PyPI before that. (*Required reviewers* only appears for
   public repositories on GitHub's Free, Pro and Team plans, so it is not used.)
4. **Actions permissions.** *Settings > Actions > General*: allow GitHub Actions, and under *Workflow permissions*
   keep *Read repository contents* (the release job asks for what it needs).

## Each release

1. In the development copy: version in `fluxpathsim/__init__.py`, `pyproject.toml` and `CITATION.cff`; a section
   `## <version>` in `CHANGELOG.md` (it becomes the release notes); tests green; export the public copy
   (`python -m tools.export_release ...`) and commit it in GitHub Desktop.
2. **Tag.** In GitHub Desktop: *History*, right-click the commit, *Create Tag...* `v<version>` (for example
   `v1.1.1`), then *Push origin* (tags are pushed with it). Or on github.com: *Releases > Draft a new release >
   Choose a tag*, type `v1.1.1`, *Create new tag on publish*, but then cancel the draft: the workflow makes its own.
3. **Watch the run** (*Actions > release*). It checks that the tag matches the version, runs the tests, builds the
   wheel, the source archive and the Windows executable (self-tested), writes `SHA256SUMS.txt`, records the
   attestations (only while the repository is public: GitHub offers them to private repositories only on
   Enterprise plans), and creates a **draft** release with the notes from the CHANGELOG. About 15-20 minutes.
4. **Check the draft** (*Releases*): the files and the notes; optionally download the zip and try it (and, once the
   repository is public, `gh attestation verify FluxPathSim-<version>-win64.zip -R <owner>/FluxPathSim`). Press
   **Publish release**.
5. **PyPI.** Publishing starts a second run of the same workflow (*Actions > release*, event "release") that uploads
   the release's wheel and source archive to PyPI. A few minutes later
   `pip install "fluxpathsim[gui]==<version>"` works everywhere. (The first upload creates the PyPI project from the
   pending publisher.)

While the repository is private, its releases are visible only to people with access to it; the PyPI package is
public as soon as it is uploaded.

If a step fails, nothing is published: fix it, delete the tag (GitHub Desktop or *Releases > Tags*), and tag again.
*Actions > release > Run workflow* builds and attests the files without a release, as a rehearsal.

## Later (distribution plan, stages 2-5)

Microsoft Store (removes the SmartScreen warning: the Store signs the package), conda-forge, SignPath Foundation
signing of the GitHub download, and a feasibility study of a browser version. See the 1.1.1 plan.
