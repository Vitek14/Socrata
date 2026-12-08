"""Tests for the wheel resolver.

The resolver picks the wheels that match the machine and works out the
dependencies.  These tests do not reach the network: they check the
parsing and the choosing, which is where the mistakes were.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import wheels  # noqa: E402


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)
    print(f"[PASS] {message}")


def test_version_matching() -> None:
    # A local version is the same release.
    check(
        wheels._version_matches("2.6.0+cpu", "2.6.0"),
        "a local version matches the release",
    )
    check(
        wheels._version_matches("2.6.0", "2.6.0+cpu"),
        "the release matches a local version",
    )
    check(
        not wheels._version_matches("2.6.0", "2.5.0"),
        "a different version does not match",
    )
    check(wheels._version_matches("2.6.0", None), "any version matches")


def test_prereleases() -> None:
    check(wheels._is_prerelease("2.6.0rc1"), "a release candidate is a pre-release")
    check(wheels._is_prerelease("1.0a1"), "an alpha is a pre-release")
    check(not wheels._is_prerelease("2.6.0"), "a release is not a pre-release")
    check(not wheels._is_prerelease("2.6.0+cu124"), "a local build is not a pre-release")


def test_platform_tags() -> None:
    tags = wheels._platform_tags()
    check(bool(tags), "the platform has tags")

    # The wheel for this machine must be accepted.
    import sys as _sys

    # The tag of the interpreter running the tests, so this works on
    # whichever Python the app is built with.
    tag = wheels.PYTHON_TAG
    other = "cp310" if tag != "cp310" else "cp311"

    if _sys.platform == "win32":
        good = f"torch-2.6.0+cpu-{tag}-{tag}-win_amd64.whl"
        bad = f"torch-2.6.0+cpu-{tag}-{tag}-manylinux_2_17_x86_64.whl"
    else:
        good = f"torch-2.6.0+cpu-{tag}-{tag}-manylinux_2_17_x86_64.whl"
        bad = f"torch-2.6.0+cpu-{tag}-{tag}-win_amd64.whl"

    check(wheels._is_compatible(good), "the wheel for this machine is accepted")
    check(not wheels._is_compatible(bad), "a wheel for another machine is refused")
    check(
        wheels._is_compatible("jinja2-3.1.6-py3-none-any.whl"),
        "a pure Python wheel is accepted",
    )
    check(
        not wheels._is_compatible(f"torch-2.6.0+cpu-{other}-{other}-win_amd64.whl"),
        "a wheel for another Python is refused",
    )

    # The Linux index lists the x86_64 and the aarch64 wheels side by side.
    # Matching "manylinux" on its own was enough to choose the aarch64 one
    # on an ordinary machine, which is a wheel that cannot be loaded.
    if _sys.platform not in ("win32", "darwin") and wheels._machine() in (
        "x86_64",
        "amd64",
    ):
        check(
            not wheels._matches_platform("manylinux_2_28_aarch64"),
            "an aarch64 Linux wheel is refused on x86-64",
        )
        check(
            wheels._matches_platform("manylinux_2_28_x86_64"),
            "an x86-64 manylinux wheel is accepted",
        )
        check(
            not wheels._is_compatible(
                f"torch-2.6.0+cpu-{tag}-{tag}-manylinux_2_28_aarch64.whl"
            ),
            "no aarch64 wheel is chosen for this machine",
        )


def test_requirement_parsing() -> None:
    name, version = wheels._parse_requirement("torch==2.6.0")
    check((name, version) == ("torch", "2.6.0"), "an exact pin is read")

    name, version = wheels._parse_requirement("filelock")
    check((name, version) == ("filelock", None), "a bare name has no version")

    name, version = wheels._parse_requirement("sympy==1.13.1; python_version >= '3.9'")
    check((name, version) == ("sympy", "1.13.1"), "a marker does not confuse the pin")

    name, version = wheels._parse_requirement("jax[cpu]>=0.4.6")
    check(name == "jax", "an extra is dropped from the name")

    name, version = wheels._parse_requirement("numpy>=1.0,<3")
    check((name, version) == ("numpy", None), "a range has no exact pin")


def test_metadata_requirements() -> None:
    metadata = "\n".join(
        [
            "Metadata-Version: 2.1",
            "Name: example",
            "Version: 1.0",
            "Requires-Dist: filelock",
            'Requires-Dist: pytest ; extra == "test"',
            'Requires-Dist: sphinx ; extra == "docs"',
            "Requires-Dist: typing-extensions>=4.10.0",
            'Requires-Dist: pywin32 ; sys_platform == "win32"',
        ]
    )

    found = wheels._requirements_from_metadata(metadata)

    check("filelock" in found, "a plain requirement is kept")
    check(
        "typing-extensions>=4.10.0" in found,
        "a requirement with a version is kept",
    )
    check(
        not any("pytest" in item for item in found),
        "a test extra is left out",
    )
    check(
        not any("sphinx" in item for item in found),
        "a documentation extra is left out",
    )


def test_url_joining() -> None:
    check(
        wheels._join("https://pypi.org/simple", "https://x.org/a.whl")
        == "https://x.org/a.whl",
        "an absolute link is kept",
    )
    check(
        wheels._join("https://pypi.org/simple", "a.whl")
        == "https://pypi.org/simple/a.whl",
        "a relative link is joined to the index",
    )
    check(
        wheels._join("https://download.pytorch.org/whl/cpu", "/whl/a.whl")
        == "https://download.pytorch.org/whl/a.whl",
        "a root-relative link is joined to the site",
    )


def test_filename_parsing() -> None:
    parsed = wheels._parse_filename("torch-2.6.0+cpu-cp312-cp312-win_amd64.whl")
    check(parsed == ("torch", "2.6.0+cpu"), "the name and version are read")

    check(
        wheels._parse_filename("not-a-wheel.txt") is None,
        "a file that is not a wheel is refused",
    )


def main() -> None:
    test_version_matching()
    test_prereleases()
    test_platform_tags()
    test_requirement_parsing()
    test_metadata_requirements()
    test_url_joining()
    test_filename_parsing()

    print("\nAll wheel tests passed.")


if __name__ == "__main__":
    main()
