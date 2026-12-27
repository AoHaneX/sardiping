"""What a release needs to stay consistent: one version everywhere, legal files shipped, the convention helper happy."""

import json
import re
import sys
import zipfile
from pathlib import Path

import pytest

from sardiping import __version__

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "src" / "sardiping" / "assets"


@pytest.fixture(scope="module")
def release_helper():
    sys.path.insert(0, str(ROOT / "packaging"))
    try:
        import reefkit_release

        yield reefkit_release
    finally:
        sys.path.remove(str(ROOT / "packaging"))


def test_version_is_the_same_everywhere(release_helper):
    config = release_helper.Config.load()
    assert release_helper.read_version(config) == __version__
    assert json.loads((ASSETS / "agent.json").read_text(encoding="utf-8")) == {"api": 1, "version": __version__}
    assert re.search(rf"^## {re.escape(__version__)}$", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M)


def test_legal_files_shipped_with_the_app_match_the_repository_ones():
    for name, shipped in (
        ("LICENSE", "LICENSE.txt"),
        ("THIRD_PARTY_NOTICES.md", "THIRD_PARTY_NOTICES.md"),
        ("ASSETS.md", "ASSETS.md"),
    ):
        assert (ROOT / name).read_bytes() == (ASSETS / "legal" / shipped).read_bytes(), name


def test_inno_script_names_match_the_release_config(release_helper):
    config = release_helper.Config.load()
    script = (ROOT / "packaging" / "sardiping.iss").read_text(encoding="utf-8-sig")
    assert f'#define AppExe "{config.executable}"' in script
    assert "AppPublisher=AoHane" in script
    app_id = re.search(r"AppId=\{(\{[0-9A-F-]{36}\})", script)
    assert app_id, "AppId missing"
    assert app_id.group(1) in (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")


def portable(config, folder: Path, names=("SardiPing.exe", "_internal/a.dll")) -> Path:
    archive = folder / config.portable(__version__)
    with zipfile.ZipFile(archive, "w") as bundle:
        for name in names:
            bundle.writestr(name, b"x")
    return archive


def test_the_portable_archive_must_start_the_executable_from_its_root(release_helper, tmp_path):
    config = release_helper.Config.load()
    release_helper.check_portable(config, portable(config, tmp_path))
    for names in (("SardiPing/SardiPing.exe",), ("SardiPing.exe", "..\\evil.dll"), ("SardiPing.exe", "../evil.dll")):
        with pytest.raises(release_helper.ReleaseError):
            release_helper.check_portable(config, portable(config, tmp_path, names))


def test_finalize_writes_checksums_and_notes_that_verify_accepts_until_a_file_changes(release_helper, tmp_path):
    config = release_helper.Config.load()
    archive = portable(config, tmp_path)
    lines = release_helper.finalize(config, tmp_path, f"v{__version__}", allow_missing_installer=True)
    assert lines == [f"{release_helper.sha256(archive)}  {archive.name}"]
    assert archive.name in (tmp_path / "release-notes.md").read_text(encoding="utf-8")
    assert release_helper.verify(config, tmp_path) == [f"OK  {archive.name}"]
    portable(config, tmp_path, ("SardiPing.exe", "_internal/other.dll"))  # same name, other content
    with pytest.raises(release_helper.ReleaseError, match="Empreinte"):
        release_helper.verify(config, tmp_path)
    with pytest.raises(release_helper.ReleaseError, match="tag"):
        release_helper.finalize(config, tmp_path, "v9.9.9", allow_missing_installer=True)


def test_verify_refuses_a_malformed_or_mixed_checksum_file(release_helper, tmp_path):
    config = release_helper.Config.load()
    sums = tmp_path / "SHA256SUMS.txt"
    sums.write_text("not a checksum line\n", encoding="ascii")
    with pytest.raises(release_helper.ReleaseError, match="mal formée"):
        release_helper.verify(config, tmp_path)
    digest = "0" * 64
    sums.write_text(f"{digest}  SardiPing-v1.0.0-win64.zip\n{digest}  SardiPing-v1.1.0-win64.zip\n", encoding="ascii")
    with pytest.raises(release_helper.ReleaseError, match="une seule version"):
        release_helper.verify(config, tmp_path)


def test_every_runtime_dependency_has_a_licence_text_in_the_package(tmp_path):
    pytest.importorskip("PyInstaller")  # the build environment; a plain test environment has no bootloader licence
    sys.path.insert(0, str(ROOT / "packaging"))
    try:
        import collect_licenses
    finally:
        sys.path.remove(str(ROOT / "packaging"))
    written = {path.name for path in collect_licenses.collect(tmp_path / "licenses")}
    assert {"Python-LICENSE.txt", "httpx-LICENSE.txt", "PyInstaller-COPYING.txt"} <= written


def test_a_new_runtime_dependency_without_a_licence_text_stops_the_build(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "packaging"))
    try:
        import collect_licenses
    finally:
        sys.path.remove(str(ROOT / "packaging"))
    monkeypatch.setattr(
        collect_licenses, "PACKAGE_LICENSES", [row for row in collect_licenses.PACKAGE_LICENSES if row[0] != "httpx"]
    )
    with pytest.raises(RuntimeError, match="httpx"):
        collect_licenses.collect(tmp_path / "licenses")
    assert not (tmp_path / "licenses").exists()  # refused before anything is copied
