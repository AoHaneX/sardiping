"""Copy the full licence texts of the bundled components next to the Windows build.

Run with the Python of the build environment (scripts/build_windows.ps1 does it), so that the
copied texts are those of the exact versions embedded by PyInstaller:

    python packaging/collect_licenses.py dist/SardiPing/licenses
"""

from __future__ import annotations

import shutil
import sys
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
# Distribution name, licence file inside its metadata, name in the build.
PACKAGE_LICENSES = [
    ("pyinstaller", "COPYING.txt", "PyInstaller-COPYING.txt"),
    ("psutil", "LICENSE", "psutil-LICENSE.txt"),
    ("httpx", "LICENSE.md", "httpx-LICENSE.txt"),
    ("httpcore", "LICENSE.md", "httpcore-LICENSE.txt"),
    ("h11", "LICENSE.txt", "h11-LICENSE.txt"),
    ("anyio", "LICENSE", "anyio-LICENSE.txt"),
    ("typing_extensions", "LICENSE", "typing_extensions-LICENSE.txt"),
    ("idna", "LICENSE.md", "idna-LICENSE.txt"),
    ("certifi", "LICENSE", "certifi-LICENSE.txt"),
]
FONT_LICENSE = ROOT / "src" / "sardiping" / "assets" / "licenses" / "chakra-petch-OFL.txt"
RUNTIME_ROOTS = ("psutil", "httpx", "pyside6-essentials")  # the dependencies declared in pyproject.toml
NOT_LISTED = {"pyside6-essentials", "shiboken6"}  # Qt: the LGPL and GPL texts are in packaging/licenses


def package_license(distribution: str, file_name: str) -> Path:
    # The first match is the package's own licence (numpy also lists the ones of its vendored code).
    files = sorted(metadata.distribution(distribution).files or [], key=lambda entry: len(str(entry)))
    for entry in files:
        if entry.name == file_name and "dist-info" in str(entry):
            return Path(str(entry.locate()))
    raise FileNotFoundError(f"{file_name} introuvable dans les métadonnées de {distribution}")


def runtime_distributions() -> set[str]:
    """The declared dependencies and everything they need on this Python (the markers are evaluated), as installed."""
    found, todo = set[str](), list(RUNTIME_ROOTS)
    while todo:
        name = canonicalize_name(todo.pop())
        if name in found:
            continue
        try:
            requires = metadata.requires(name) or []
        except metadata.PackageNotFoundError:
            continue
        found.add(name)
        for text in requires:
            requirement = Requirement(text)
            if requirement.marker is None or requirement.marker.evaluate({"extra": ""}):
                todo.append(requirement.name)
    return found


def collect(destination: Path) -> list[Path]:
    covered = {canonicalize_name(name) for name, _, _ in PACKAGE_LICENSES} | NOT_LISTED
    if missing := runtime_distributions() - covered:  # a new dependency must not ship without its licence text
        raise RuntimeError(f"Dépendances embarquées sans texte de licence : {sorted(missing)}")
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if "Microsoft Distributable Code" not in python_license.read_text(encoding="utf-8", errors="replace"):
        raise RuntimeError(
            "Le LICENSE.txt de Python ne contient pas les conditions Microsoft annoncées (THIRD_PARTY_NOTICES.md)."
        )
    destination.mkdir(parents=True, exist_ok=True)
    sources = [(Path(sys.base_prefix) / "LICENSE.txt", "Python-LICENSE.txt")]
    sources += [(package_license(name, file_name), target) for name, file_name, target in PACKAGE_LICENSES]
    sources += [(path, path.name) for path in sorted((HERE / "licenses").glob("*.txt"))]
    sources.append((FONT_LICENSE, "ChakraPetch-OFL.txt"))
    written = []
    for source, target in sources:
        if not source.is_file():
            raise FileNotFoundError(f"Licence introuvable : {source}")
        written.append(Path(shutil.copyfile(source, destination / target)))
    return written


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage : python collect_licenses.py <dossier de destination>")
    for path in collect(Path(sys.argv[1])):
        print(path.name)
