import pytest

import beta_release


def test_parse_beta_version_requires_canonical_prerelease():
    assert beta_release.parse_beta_version("2.0.2b1") == "2.0.2b1"


@pytest.mark.parametrize("value", ["2.0.2", "2.0.2-beta.1", "not-a-version"])
def test_parse_beta_version_rejects_stable_or_noncanonical_versions(value):
    with pytest.raises(ValueError):
        beta_release.parse_beta_version(value)


def test_artifact_paths_match_deploy_naming(tmp_path):
    paths = beta_release.artifact_paths("2.0.2b1", tmp_path)

    assert paths["executable"] == tmp_path / "Thought Book" / "Thought Book.exe"
    assert paths["installer"] == tmp_path / "BMTB_Installer_2.0.2b1.exe"


def test_write_release_metadata_records_hashes_and_source_commit(tmp_path, monkeypatch):
    monkeypatch.setattr(beta_release, "DIST_DIR", tmp_path)
    executable = tmp_path / "Thought Book" / "Thought Book.exe"
    installer = tmp_path / "BMTB_Installer_2.0.2b1.exe"
    executable.parent.mkdir()
    executable.write_bytes(b"test executable")
    installer.write_bytes(b"test installer")

    manifest, checksum, report = beta_release.write_release_metadata(
        "2.0.2b1",
        "abc123",
        {"executable": executable, "installer": installer},
        tmp_path,
    )

    assert manifest.is_file()
    assert checksum.read_text(encoding="utf-8").startswith(
        beta_release.sha256_file(installer)
    )
    assert "abc123" in manifest.read_text(encoding="utf-8")
    assert "Not published" in report.read_text(encoding="utf-8")



def test_deploy_rejects_invalid_explicit_version_before_platform_checks(monkeypatch, capsys):
    import deploy

    monkeypatch.setattr(deploy.sys, "platform", "linux")
    assert deploy.main(["--version", "not-a-version"]) == 1
    assert "Invalid --version value" in capsys.readouterr().err
