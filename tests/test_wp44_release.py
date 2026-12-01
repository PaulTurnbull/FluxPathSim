"""WP44 (D137, reviewer issue 6, distribution stage 1): releases built by GitHub Actions from the tagged source,
with checksums, signed build-provenance attestations, a draft release for Paul and PyPI trusted publishing behind
an approval; release notes from the CHANGELOG; the README explains how to verify a download."""

from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml", reason="PyYAML (in the dev extra) reads the workflow file")

from tools import release_notes as RN

ROOT = Path(__file__).resolve().parents[1]
# the development copy keeps it under packaging/github; the public repository has it in .github (the export renames)
WF = next((p for p in (ROOT / "packaging" / "github" / "workflows" / "release.yml",
                       ROOT / ".github" / "workflows" / "release.yml") if p.is_file()),
          ROOT / ".github" / "workflows" / "release.yml")


@pytest.fixture(scope="module")
def wf():
    return yaml.safe_load(WF.read_text(encoding="utf-8"))


def _steps(job):
    return [s.get("run", "") + " " + s.get("uses", "") for s in job["steps"]]


def test_runs_on_version_tags(wf):
    on = wf[True] if True in wf else wf["on"]            # YAML 1.1 reads the key "on" as True
    assert on["push"]["tags"] == ["v*"] and "workflow_dispatch" in on
    assert on["release"]["types"] == ["published"]          # Paul publishing the draft starts the PyPI upload
    assert wf["permissions"] == {"contents": "read"}       # least privilege by default


def test_jobs_and_order(wf):
    j = wf["jobs"]
    assert set(j) == {"check", "python-dist", "windows-exe", "release", "pypi"}
    assert j["python-dist"]["needs"] == "check" and j["windows-exe"]["needs"] == "check"
    assert j["release"]["needs"] == ["python-dist", "windows-exe"]
    assert j["check"]["if"] == "github.event_name != 'release'"       # build only on the tag (or by hand)
    steps = " ".join(_steps(j["check"]))
    assert "--check-tag" in steps and "--self-test --no-gui" in steps and 'pytest -q -m "not slow"' in steps


def test_windows_build_uses_the_spec_and_self_tests(wf):
    j = wf["jobs"]["windows-exe"]
    steps = " ".join(_steps(j))
    assert j["runs-on"] == "windows-latest"
    assert "packaging/FluxPathSim.spec" in steps and "FluxPathSim-console.exe --self-test" in steps
    assert "-win64.zip" in steps


def test_checksums_attestations_and_draft_release(wf):
    j = wf["jobs"]["release"]
    assert j["permissions"] == {"contents": "write", "id-token": "write", "attestations": "write"}
    steps = j["steps"]
    att = next(s for s in steps if s.get("uses", "").startswith("actions/attest-build-provenance@"))
    assert att["if"] == "github.event.repository.private == false"     # Free / Pro / Team: public repos only
    subj = att["with"]["subject-path"]
    assert all(p in subj for p in ("out/*.zip", "out/*.whl", "out/*.tar.gz"))
    text = " ".join(_steps(j))
    assert "sha256sum" in text and "SHA256SUMS.txt" in text
    assert "gh release create" in text and "--draft" in text and "release_notes.py --tag" in text
    assert "--attested" in text


def test_pypi_trusted_publishing_when_the_draft_is_published(wf):
    """Private repository on a Free / Pro / Team plan: no environment reviewers, so publishing the draft release is
    the approval; the upload takes the release's own wheel and source archive."""
    j = wf["jobs"]["pypi"]
    assert "needs" not in j and j["if"].startswith("github.event_name == 'release'")
    assert j["environment"]["name"] == "pypi" and j["permissions"] == {"contents": "read", "id-token": "write"}
    text = " ".join(_steps(j))
    assert "gh release download" in text and "*.whl" in text and "*.tar.gz" in text
    assert any(s.get("uses", "").startswith("pypa/gh-action-pypi-publish@") for s in j["steps"])
    assert "password:" not in WF.read_text() and "secrets." not in WF.read_text()    # no stored token


def test_release_notes_and_tag_check(tmp_path):
    assert RN.tag_version("v1.2.3") == "1.2.3" and RN.tag_version("1.2.3") == "1.2.3"
    v = RN.package_version()
    assert RN.main(["--check-tag", f"v{v}"]) == 0
    assert RN.main(["--check-tag", "v0.0.1"]) == 1
    n = RN.notes(f"v{v}", "someone/FluxPathSim")
    assert "Efficiency and loss maps" in n and f"gh attestation verify FluxPathSim-{v}-win64.zip -R someone/" in n
    n = RN.notes(f"v{v}", "someone/FluxPathSim", attested=False)
    assert "gh attestation verify" not in n and "Compare the file's SHA-256" in n
    (tmp_path / "fluxpathsim").mkdir()
    (tmp_path / "fluxpathsim" / "__init__.py").write_text('__version__ = "9.9.9"\n')
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n\n## 9.9.9 — x\n\n- one\n\n## 9.9.8\n\n- old\n")
    assert RN.changelog_section("9.9.9", tmp_path) == "- one\n"
    with pytest.raises(SystemExit):
        RN.changelog_section("1.0.0", tmp_path)


def test_readme_explains_verifying():
    r = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "## Installing and verifying" in r and "gh attestation verify" in r and "SHA256SUMS.txt" in r
    assert 'pip install "fluxpathsim[gui]"' in r and "SmartScreen" in r
