"""Collect notices for the distributions present in a frozen Windows bundle."""

import argparse
import json
import re
import shutil
import sys
from importlib.metadata import Distribution, distribution, distributions, packages_distributions
from pathlib import Path

from PyInstaller.archive.readers import CArchiveReader

SUPPLEMENTS = Path(__file__).with_name("notices")
MICROSOFT_RUNTIME = ("vcruntime140", "msvcp140", "concrt140", "vccorlib140", "vcomp140")
MICROSOFT_TERMS = "https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files"
MICROSOFT_REDIST = "https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist"
# The LibRaw source commit built into each supported rawpy wheel.
LIBRAW_SOURCES = {"0.28.0": ("0.22.2", "b93f6e45c194f5df9b02a43b1af9a54b4f41f33f")}


def package_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def bundled_distributions(bundle: Path) -> list[Distribution]:
    internal = bundle / "_internal"
    archive = CArchiveReader(str(bundle / f"{bundle.name}.exe"))
    pyz = archive.open_embedded_archive("PYZ.pyz")
    roots = {entry.split(".", 1)[0] for entry in pyz.toc}
    roots.update(path.name.split(".", 1)[0] for path in internal.iterdir())
    providers = packages_distributions()
    names = {package_name(name) for root in roots for name in providers.get(root, ())}
    names.update(package_name(dist.name) for dist in distributions(path=[str(internal)]))
    names.discard("astromosaic")
    names.add("pyinstaller")
    return [distribution(name) for name in sorted(names)]


def copy_wheel_notices(dist: Distribution, destination: Path) -> None:
    for entry in dist.files or ():
        if entry.is_absolute() or ".." in entry.parts:
            continue
        if entry.suffix.lower() in {".py", ".pyc", ".pyd"}:
            continue
        directory_names = {parent.lower() for parent in entry.parts[:-1]}
        is_notice = entry.name.lower().startswith(
            ("license", "copying", "notice", "copyright", "authors", "credits")
        )
        if is_notice or "licenses" in directory_names:
            source = Path(dist.locate_file(entry))
            if source.is_file():
                target = destination.joinpath(*entry.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)

    name = package_name(dist.name)
    if name in {"pyside6-essentials", "shiboken6"}:
        name = "qt-for-python"
    extra = SUPPLEMENTS / f"{name}-{dist.version}"
    if extra.is_dir():
        shutil.copytree(extra, destination / "upstream")
    if not destination.is_dir():
        raise ValueError(f"No license or notice files were found for {dist.name} {dist.version}.")


def microsoft_runtime_files(native_paths: list[str]) -> list[str]:
    """Return bundled Visual C++ runtime DLLs, including renamed wheel copies."""
    return [
        path
        for path in native_paths
        if path.lower().endswith(".dll") and Path(path).name.lower().startswith(MICROSOFT_RUNTIME)
    ]


def runtime_section(native_paths: list[str]) -> list[str]:
    files = microsoft_runtime_files(native_paths)
    if not files:
        return []
    return [
        "## Microsoft Visual C++ runtime",
        "",
        "The following Microsoft Visual C++ runtime files ship app-locally. They come",
        "unchanged from the Python runtime and the wheels in whose folders they appear,",
        "and are redistributed under the Visual Studio Distributable Code terms. They are",
        "Microsoft software, not part of AstroMosaic, and are not covered by its license.",
        f"[Redistribution terms]({MICROSOFT_TERMS})",
        "",
        *(f"- `{path}`" for path in files),
        "",
        "If Windows reports a missing or damaged runtime DLL, install the latest",
        f"[Microsoft Visual C++ Redistributable for x64]({MICROSOFT_REDIST}).",
        "",
    ]


def lgpl_section(included: list[Distribution]) -> list[str]:
    versions = {package_name(dist.name): dist.version for dist in included}
    qt_version = versions.get("pyside6-essentials")
    if qt_version is None:
        return []
    return [
        "## Source for LGPL components",
        "",
        f"Qt {qt_version} and Qt for Python (PySide6, Shiboken) {qt_version} are used",
        "under LGPL-3.0-only as unmodified dynamic libraries in `_internal`. You may",
        "replace them with compatible builds. Corresponding source:",
        "",
        f"- [Qt {qt_version} source archives](https://download.qt.io/archive/qt/)",
        f"- [Qt for Python v{qt_version}](https://github.com/pyside/pyside-setup/tree/v{qt_version})",
        "",
    ]


def libraw_section(included: list[Distribution]) -> list[str]:
    """Name LibRaw and the libraries inside its DLL, with the matching source."""
    version = next((dist.version for dist in included if package_name(dist.name) == "rawpy"), None)
    if version is None:
        return []
    if version not in LIBRAW_SOURCES:
        raise ValueError(f"Add the LibRaw source and notices of rawpy {version} first.")
    libraw, commit = LIBRAW_SOURCES[version]
    return [
        "## LibRaw (camera RAW files)",
        "",
        f"LibRaw {libraw} is used under LGPL-2.1 as the unmodified dynamic library",
        f"`_internal/rawpy/raw_r.dll` from the rawpy {version} wheel. You may replace it with a",
        "compatible build. The DLL also contains zlib, libjpeg-turbo, JasPer and Little CMS;",
        "their license texts are in `ThirdParty/rawpy/upstream`. This software is based in part",
        "on the work of the Independent JPEG Group. Corresponding source:",
        "",
        f"- [LibRaw {libraw}](https://github.com/LibRaw/LibRaw/tree/{commit})",
        f"- [rawpy v{version} with its build scripts](https://github.com/letmaik/rawpy/tree/v{version})",
        "",
    ]


def external_tools_section() -> list[str]:
    """Name the optional tools AstroMosaic starts but does not contain."""
    return [
        "## Optional external tools (not included)",
        "",
        "AstroMosaic can start the RC Astro command-line tool (BlurXTerminator and",
        "NoiseXTerminator) when the user has installed it. RC Astro is closed-source,",
        "commercial software under its own license, needs its own product licenses, and is",
        "not covered by the GPL. This package contains no RC Astro program, library or",
        "AI model, and AstroMosaic does not download any. RC Astro, BlurXTerminator and",
        "NoiseXTerminator are products of RC Astro, <https://www.rc-astro.com/>, which is not",
        "affiliated with AstroMosaic. RC Astro's license does not allow its outputs to be",
        "used to train AI models.",
        "",
    ]


def catalog_section(bundle: Path) -> list[str]:
    manifest_path = bundle / "catalog" / "manifest.json"
    if not manifest_path.is_file():
        return []
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    return [
        "## Star catalog data",
        "",
        f"`catalog/` holds the AstroMosaic star catalog {manifest['version']}, a separately",
        "licensed data component derived from ESA Gaia DR4 and the Hipparcos new reduction",
        f"in the ESA Gaia archive. License: {manifest['license']}",
        "([text](https://creativecommons.org/licenses/by-nc/3.0/igo/)).",
        f"Credit: {manifest['credit']}. The data are not covered by AstroMosaic's GPL license;",
        "commercial use needs permission from ESA. See `catalog/LICENSE-DATA.txt` and",
        "`catalog/manifest.json` for the archive queries, epochs and file checksums.",
        "[Gaia data license](https://www.cosmos.esa.int/web/gaia-users/license)",
        "",
    ]


def write_notices(bundle: Path) -> None:
    included = bundled_distributions(bundle)
    destination = bundle / "ThirdParty"
    destination.mkdir()
    python_version = ".".join(map(str, sys.version_info[:3]))
    python_root = Path(sys.base_prefix)
    runtime_notices = destination / "cpython"
    runtime_notices.mkdir()
    shutil.copyfile(python_root / "LICENSE.txt", runtime_notices / "LICENSE.txt")
    for license_file in (python_root / "tcl").glob("*/license.terms"):
        shutil.copyfile(license_file, runtime_notices / f"{license_file.parent.name}-license.terms")
    extra = SUPPLEMENTS / f"cpython-{python_version}"
    if extra.is_dir():
        shutil.copytree(extra, runtime_notices / "upstream")

    native_paths = sorted(
        path.relative_to(bundle).as_posix()
        for path in (bundle / "_internal").rglob("*")
        if path.suffix.lower() in {".dll", ".pyd"}
    )
    rows = [f"| CPython | {python_version} | [Notices](ThirdParty/cpython/) |"]
    for dist in included:
        slug = package_name(dist.name)
        copy_wheel_notices(dist, destination / slug)
        rows.append(f"| {dist.name} | {dist.version} | [Notices](ThirdParty/{slug}/) |")
    (bundle / "THIRD_PARTY_NOTICES.md").write_text(
        "\n".join(
            [
                "# Third-party notices",
                "",
                "AstroMosaic is licensed under GPL-3.0-only. See [LICENSE](LICENSE).",
                "The component directories contain notices from the build environment and",
                "version-matched upstream notices where available.",
                "",
                "| Component | Version | License and attribution files |",
                "| --- | --- | --- |",
                *rows,
                "",
                "See [Windows release documentation](https://github.com/Batu-98/AstroMosaic/blob/main/docs/windows-release.md)",
                "for source links, runtime notices and external catalog terms.",
                "",
                *runtime_section(native_paths),
                *lgpl_section(included),
                *libraw_section(included),
                *catalog_section(bundle),
                *external_tools_section(),
            ]
        ),
        encoding="utf-8",
    )
    (destination / "native-files.txt").write_text("\n".join(native_paths) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    write_notices(parser.parse_args().bundle)
