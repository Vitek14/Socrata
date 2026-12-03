"""Downloading and unpacking the extraction libraries.

The libraries are fetched as wheels and unpacked into the app's own
folder.  pip would do the same job, but a frozen build has no
interpreter to start pip with, and pip's own vendored packages look for
data files in places a frozen application does not have.

So the wheels are fetched directly.  The PyTorch index lists the
versions, and each wheel's metadata says what it needs, so the
dependencies are followed by hand.

The CUDA builds pull in a dozen ``nvidia-*-cu12`` wheels, so the
resolver matters: it has to pick the ones that match.
"""

from __future__ import annotations

import email.parser
import io
import logging
import re
import sys
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger(__name__)

# The Python version the wheels have to match.  It follows the
# interpreter the app is running on, so the same build works on
# whichever Python it was compiled with.
PYTHON_TAG = f"cp{sys.version_info.major}{sys.version_info.minor}"


def _platform_tags() -> tuple[str, ...]:
    """The platform part of the wheel tags that work here.

    A wheel is built for one platform, and the Linux and Windows builds
    of torch need different libraries, so only the tags for the machine
    the app is running on are accepted.
    """
    import sys

    if sys.platform == "win32":
        return ("win_amd64",)

    if sys.platform == "darwin":
        return ("macosx_11_0_arm64", "macosx_10_9_x86_64")

    # Linux.  The manylinux tag carries the glibc version, so the first
    # part is matched on its own.
    return ("manylinux", "linux_x86_64")


def _is_compatible(filename: str) -> bool:
    """Whether a wheel matches this interpreter and platform."""
    if not filename.endswith(".whl"):
        return False

    stem = filename[: -len(".whl")]
    tags = stem.split("-")
    if len(tags) < 5:
        return False

    # name-version-python-abi-platform
    python_tag, _, platform = tags[-3], tags[-2], tags[-1]

    # A pure-Python wheel works with any interpreter.
    if python_tag.startswith("py") and platform == "any":
        return True

    if python_tag != PYTHON_TAG and "abi3" not in python_tag:
        return False

    return any(marker in platform for marker in _platform_tags())


@dataclass
class Wheel:
    """One wheel on an index."""

    name: str
    version: str
    url: str
    #: Where the wheel's metadata can be fetched, without the wheel.
    metadata_url: str = ""
    #: What the wheel needs, as a list of requirement strings.
    requires: list[str] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.name}=={self.version}"


@dataclass
class Resolved:
    """What an install needs."""

    #: The wheels to download, keyed by package name.
    wheels: dict[str, Wheel] = field(default_factory=dict)
    #: The packages that could not be found.
    missing: list[str] = field(default_factory=list)


class IndexError_(Exception):
    """A package could not be found on an index."""


def _metadata_address(filename: str, attribute: str, wheel_url: str) -> str:
    """Where a wheel's metadata can be fetched.

    The index marks the wheel with the hash of its metadata.  The
    metadata itself is served next to the wheel, which saves
    downloading the whole wheel just to read what it depends on.
    """
    if attribute.startswith(("http", "/")):
        return _join("https://pypi.org", attribute)

    return f"{wheel_url}.metadata"


def _join(base: str, link: str) -> str:
    """Resolve a link against the index it came from.

    The indexes use three shapes: an absolute address, a path relative
    to the index, and a path relative to the site.
    """
    if link.startswith("http"):
        return link

    if link.startswith("/"):
        origin = base.split("//", 1)[-1].split("/", 1)[0]
        return f"https://{origin}{link}"

    return f"{base.rstrip('/')}/{link}"


def _read(url: str, timeout: float = 60.0) -> bytes:
    """Fetch a URL.

    The package index refuses requests that do not look like they come
    from a browser, so the agent is set accordingly.
    """
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
            ),
            "Accept": "*/*",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _index_links(html: str, package: str) -> list[str]:
    """The wheel links on an index page."""
    name = re.escape(package.replace("-", "_"))
    links = re.findall(rf'href="([^"]*?{name}-[^"]*?\.whl[^"]*)"', html)
    return links


def _metadata_links(html: str) -> dict[str, str]:
    """The metadata files on an index page, keyed by wheel filename.

    The index marks each wheel with the address of its metadata, so the
    dependencies can be read without downloading the wheel itself.
    """
    found: dict[str, str] = {}

    for tag in re.findall(r"<a\s+([^>]+)>", html):
        href = re.search(r'href="([^"]+)"', tag)
        if not href:
            continue
        meta = re.search(
            r'data-(?:dist-info|core)-metadata="([^"]+)"', tag
        )
        if not meta:
            continue
        filename = href.group(1).split("#", 1)[0].rsplit("/", 1)[-1]
        found[filename] = meta.group(1)

    return found


def _version_matches(found: str, wanted: str | None) -> bool:
    """Whether a wheel's version is the one that was asked for.

    A local version (``2.6.0+cpu``) is the same release as ``2.6.0``.
    """
    if not wanted:
        return True

    def strip_local(version: str) -> str:
        return version.split("+", 1)[0]

    return strip_local(found) == strip_local(wanted)


def _is_prerelease(version: str) -> bool:
    """Whether a version is a pre-release.

    The indexes carry release candidates and the like, and they are
    not what a stable installation should get.
    """
    return bool(re.search(r"(a|b|rc|dev|alpha|beta)\d*", version, re.IGNORECASE))


def _normalise_version(version: str) -> tuple:
    """Sort key for a version string."""
    # The local part (``+cpu``) does not decide the order.
    base = version.split("+", 1)[0]
    parts = re.findall(r"\d+", base)
    return tuple(int(part) for part in parts[:4]) or (0,)


def _parse_filename(filename: str) -> tuple[str, str] | None:
    """The package name and version from a wheel filename."""
    # name-version(-build)?-python-abi-platform.whl
    stem = filename.rsplit("/", 1)[-1]
    if not stem.endswith(".whl"):
        return None
    parts = stem[: -len(".whl")].split("-")
    if len(parts) < 5:
        return None
    return parts[0], parts[1]


def _find_wheel(
    package: str,
    version: str | None,
    indexes: list[str],
) -> Wheel:
    """Find the best wheel for a package on the indexes."""
    for index in indexes:
        url = f"{index.rstrip('/')}/{package.replace('-', '_')}/"
        try:
            html = _read(url).decode("utf-8", errors="ignore")
        except Exception as error:
            logger.debug("Could not read %s: %s", url, error)
            continue

        candidates = []
        metadata = _metadata_links(html)
        for link in _index_links(html, package):
            filename = link.split("#", 1)[0].rsplit("/", 1)[-1]
            if not _is_compatible(filename):
                continue
            parsed = _parse_filename(filename)
            if parsed is None:
                continue
            name, found_version = parsed
            if not _version_matches(found_version, version):
                continue
            if _is_prerelease(found_version):
                continue
            candidates.append((_normalise_version(found_version), filename, link))

        if not candidates:
            continue

        candidates.sort()
        _, filename, link = candidates[-1]

        # The link carries the hash as a fragment; it is not part of the
        # address.
        link = link.split("#", 1)[0]

        wheel_url = _join(index, link)

        # The metadata, when the index offers it, saves downloading the
        # whole wheel just to read what it needs.  The index gives it as
        # a hash, which the package API can look up.
        metadata_url = ""
        raw_metadata = metadata.get(filename)
        if raw_metadata:
            metadata_url = _metadata_address(filename, raw_metadata, wheel_url)

        return Wheel(
            name=package,
            version=_parse_filename(filename)[1],
            url=wheel_url,
            metadata_url=metadata_url,
        )

    raise IndexError_(
        f"no wheel for {package}"
        + (f" {version}" if version else "")
        + f" was found on {', '.join(indexes)}"
    )


def _wheel_metadata(data: bytes) -> list[str]:
    """The requirements a wheel declares."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = [
            name
            for name in archive.namelist()
            if name.endswith(".dist-info/METADATA")
        ]
        if not names:
            return []
        metadata = archive.read(names[0]).decode("utf-8", errors="ignore")

    return _requirements_from_metadata(metadata)


def _metadata_requirements(url: str) -> list[str]:
    """The requirements from a wheel's metadata file."""
    data = _read(url).decode("utf-8", errors="ignore")
    return _requirements_from_metadata(data)


def _requirements_from_metadata(metadata: str) -> list[str]:
    """The runtime requirements a piece of metadata declares.

    The optional extras — the test suites and the typing helpers — are
    left out, because they are not needed to run the library.
    """
    parser = email.parser.Parser()
    message = parser.parsestr(metadata)

    requirements = []
    for entry in message.get_all("Requires-Dist") or []:
        requirement = entry.strip()
        if not requirement:
            continue

        # An extra is only needed when it was asked for.
        if _is_extra(requirement):
            continue

        if not _marker_holds(requirement):
            continue

        requirements.append(requirement)

    return requirements


def _is_extra(requirement: str) -> bool:
    """Whether a requirement belongs to an optional extra.

    The marker looks like ``extra == "test"``, and it is inside the
    marker, not in the requirement itself.  Nothing asks for an extra
    here, so any requirement that names one is skipped.
    """
    return bool(re.search(r'extra\s*==', requirement))


def _marker_holds(requirement: str) -> bool:
    """Whether a requirement's marker applies on this machine."""
    try:
        from packaging.requirements import Requirement
    except Exception:
        # Without packaging, a requirement is taken at face value.
        return True

    try:
        parsed = Requirement(requirement)
    except Exception:
        return True

    if parsed.marker is None:
        return True

    try:
        return parsed.marker.evaluate()
    except Exception:
        return True


def _parse_requirement(text: str) -> tuple[str, str | None]:
    """Split a requirement into a name and a version.

    Only the exact version is used; a range is satisfied by whatever the
    index offers.
    """
    text = text.strip()

    try:
        from packaging.requirements import Requirement

        parsed = Requirement(text)
        name = parsed.name
    except Exception:
        match = re.match(r"^([A-Za-z0-9._-]+)", text)
        if not match:
            return "", None
        name = match.group(1)

    # An exact pin is the only one that has to be honoured.
    exact = re.search(r"==\s*([A-Za-z0-9._+!-]+)", text)
    if exact:
        return name, exact.group(1)

    return name, None


def resolve(
    packages: list[tuple[str, str | None]],
    indexes: list[str],
    report: Callable[[str], None] | None = None,
) -> Resolved:
    """Work out which wheels are needed.

    The dependencies are followed from each wheel's metadata, and the
    versions are held to what the first wheel asked for.
    """
    resolved = Resolved()
    queue: list[tuple[str, str | None]] = list(packages)
    seen: set[str] = set()

    while queue:
        name, version = queue.pop(0)
        key = name.lower()

        if key in seen:
            continue
        seen.add(key)

        try:
            wheel = _find_wheel(name, version, indexes)
        except IndexError_ as error:
            resolved.missing.append(str(error))
            logger.warning("%s", error)
            continue

        resolved.wheels[key] = wheel

        if report:
            report(f"found {wheel.key}")

        requirements = []
        if wheel.metadata_url:
            try:
                requirements = _metadata_requirements(wheel.metadata_url)
            except Exception as error:
                logger.debug(
                    "Could not read the metadata of %s: %s", wheel.key, error
                )

        if not requirements:
            try:
                data = _read(wheel.url)
            except Exception as error:
                raise RuntimeError(
                    f"could not download {wheel.key} from {wheel.url}: {error}"
                ) from error
            requirements = _wheel_metadata(data)

        for requirement in requirements:
            required_name, required_version = _parse_requirement(requirement)
            if not required_name:
                continue
            if required_name.lower() in seen:
                continue
            queue.append((required_name, required_version))

    return resolved


def install(
    packages: list[tuple[str, str | None]],
    indexes: list[str],
    target: Path,
    report: Callable[[str], None] | None = None,
) -> list[str]:
    """Download the wheels and unpack them into the target.

    Returns the list of packages that were installed.
    """
    target.mkdir(parents=True, exist_ok=True)

    resolved = resolve(packages, indexes, report)

    if resolved.missing:
        raise RuntimeError(
            "these packages could not be found:\n"
            + "\n".join(resolved.missing)
        )

    for wheel in resolved.wheels.values():
        if report:
            report(f"downloading {wheel.key}")
        data = _read(wheel.url, timeout=600.0)

        if report:
            report(f"unpacking {wheel.key}")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            archive.extractall(target)

    return sorted(wheel.key for wheel in resolved.wheels.values())
