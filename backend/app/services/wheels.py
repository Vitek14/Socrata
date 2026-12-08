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
import logging
import re
import shutil
import ssl
import sys
import tempfile
import urllib.error
import urllib.parse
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


def _machine() -> str:
    """The architecture this interpreter runs on."""
    import platform

    return platform.machine().lower()


def _is_arm() -> bool:
    return _machine() in ("arm64", "aarch64")


def _platform_tags() -> tuple[str, ...]:
    """The platform part of the wheel tags that work here, for messages."""
    if sys.platform == "win32":
        return ("win_arm64",) if _is_arm() else ("win_amd64", "win32")

    if sys.platform == "darwin":
        if _is_arm():
            return ("macosx_11_0_arm64",)
        return ("macosx_10_9_x86_64", "macosx_11_0_x86_64")

    if _is_arm():
        return ("manylinux", "linux_aarch64")
    return ("manylinux", "linux_x86_64")


def _matches_platform(tag: str) -> bool:
    """Whether a wheel's platform tag runs on this machine.

    The architecture at the end is what matters: the Linux index lists
    ``linux_x86_64`` and ``manylinux_2_28_aarch64`` side by side, and
    matching "manylinux" on its own was enough to pick the aarch64 wheel
    on an ordinary x86-64 machine.
    """
    tag = tag.lower()
    arm = _is_arm()

    if sys.platform == "win32":
        if arm:
            return tag == "win_arm64"
        return tag in ("win_amd64", "win32")

    if sys.platform == "darwin":
        if not tag.startswith("macosx"):
            return False
        return tag.endswith("arm64") if arm else tag.endswith("x86_64")

    if tag in ("linux_aarch64", "linux_x86_64"):
        return tag.endswith("aarch64") == arm

    if tag.startswith(("manylinux", "musllinux")):
        # The manylinux tag carries the glibc version in the middle.
        return tag.endswith("aarch64") if arm else tag.endswith("x86_64")

    return False


def _filename(link: str) -> str:
    """The filename of a link, decoded.

    The indexes escape the ``+`` of a local version — ``torch-2.6.0%2Bcu126``
    — and a version that still carries the escape matches nothing, so the
    CUDA wheels would be skipped and the CPU one installed in their place.
    """
    return urllib.parse.unquote(link.split("#", 1)[0].rsplit("/", 1)[-1])


def _is_compatible(filename: str) -> bool:
    """Whether a wheel matches this interpreter and platform."""
    filename = _filename(filename)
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

    return _matches_platform(platform)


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
    #: The wheel itself, when its metadata could not be had without it.
    #: Kept as a file so a two-gigabyte wheel is not downloaded twice.
    file: Path | None = field(default=None, repr=False)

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


def _request(url: str) -> urllib.request.Request:
    """A request the package indexes accept.

    They refuse requests that do not look like they come from a browser, so
    the agent is set accordingly.
    """
    return urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
            ),
            "Accept": "*/*",
        },
    )


def _ssl_context() -> "ssl.SSLContext | None":
    """A context that trusts the certificates of the machine we run on.

    A frozen build carries its own OpenSSL, whose compiled-in CA directory
    is the one from the machine it was compiled on.  When that directory
    is absent on the user's machine, every HTTPS request fails to verify —
    which used to look exactly like "that package does not exist".
    """
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        logger.debug("No certificate bundle, using the system one", exc_info=True)
        return None


def _open(url: str, timeout: float):
    """Open a URL, with the failure spelled out."""
    try:
        return urllib.request.urlopen(
            _request(url), timeout=timeout, context=_ssl_context()
        )
    except urllib.error.HTTPError:
        # A status the caller has to interpret: 404 means "not here".
        raise
    except urllib.error.URLError as error:
        raise RuntimeError(_reason(url, error)) from error
    except ssl.SSLError as error:
        raise RuntimeError(_reason(url, error)) from error


def _reason(url: str, error: Exception) -> str:
    """Why a URL could not be opened, in words a user can act on."""
    reason = getattr(error, "reason", error)
    text = str(reason)

    if "CERTIFICATE_VERIFY_FAILED" in text or isinstance(
        reason, ssl.SSLError
    ):
        return (
            f"{url} could not be verified over HTTPS ({text}). The "
            "certificates of this machine are not the ones the build "
            "expects; a proxy is the usual cause."
        )

    return f"{url} could not be opened: {text}"


def _read(url: str, timeout: float = 60.0) -> bytes:
    """Fetch a URL into memory."""
    with _open(url, timeout) as response:
        return response.read()


def _download(
    url: str,
    destination: Path,
    timeout: float = 1800.0,
    on_bytes: Callable[[int, int], None] | None = None,
) -> None:
    """Save a URL to a file, a chunk at a time.

    A CUDA wheel is several gigabytes, and holding one of those in memory
    beside the unpacked copy is a way to run out of it.  ``on_bytes`` is
    told how far it got, so the screen can show a bar.
    """
    with _open(url, timeout) as response:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0

        with destination.open("wb") as handle:
            while True:
                chunk = response.read(1024 * 256)
                if not chunk:
                    break
                handle.write(chunk)
                done += len(chunk)
                if on_bytes is not None:
                    on_bytes(done, total)

        if on_bytes is not None:
            on_bytes(done, done or total)


def _wheel_file(wheel: Wheel) -> Path:
    """Download a wheel to a temporary file."""
    handle = tempfile.NamedTemporaryFile(
        prefix="socrata-", suffix=".whl", delete=False
    )
    path = Path(handle.name)
    handle.close()

    try:
        _download(wheel.url, path)
    except Exception as error:
        path.unlink(missing_ok=True)
        raise RuntimeError(
            f"could not download {wheel.key} from {wheel.url}: {error}"
        ) from error

    return path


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
        found[_filename(href.group(1))] = meta.group(1)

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
    stem = _filename(filename)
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
    problems: list[str] = []
    pages_read = 0

    for index in indexes:
        url = f"{index.rstrip('/')}/{package.replace('-', '_')}/"
        try:
            html = _read(url).decode("utf-8", errors="ignore")
            pages_read += 1
        except urllib.error.HTTPError as error:
            # The index answered; the package simply is not there.
            logger.debug("%s: HTTP %s", url, error.code)
            if error.code != 404:
                problems.append(f"{url}: HTTP {error.code}")
            continue
        except Exception as error:
            # A network or TLS failure is not the same as "no such package",
            # and saying nothing about it sends people looking for a wheel
            # that is right there in their browser.
            logger.warning("Could not read %s: %s", url, error)
            problems.append(str(error))
            continue

        candidates = []
        metadata = _metadata_links(html)
        for link in _index_links(html, package):
            filename = _filename(link)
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

    if problems and pages_read == 0:
        # Nothing could be fetched at all: that is a network, not a package.
        raise IndexError_(
            f"{package} could not be looked up, because the package indexes "
            "could not be read: "
            + "; ".join(problems)
            + ". This is a connection problem. If this machine reaches the "
            "internet through a proxy, set HTTPS_PROXY before starting "
            "Socrata."
        )

    looked_for = f"{PYTHON_TAG} on {sys.platform}-{_machine()}"

    message = (
        f"no wheel for {package}"
        + (f" {version}" if version else "")
        + f" for {looked_for} was found on {', '.join(indexes)}"
    )

    if problems:
        message += ". The indexes could not be read: " + "; ".join(problems)

    raise IndexError_(message)


def _wheel_metadata(path: Path) -> list[str]:
    """The requirements a wheel declares."""
    with zipfile.ZipFile(path) as archive:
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

        requirements: list[str] | None = None
        if wheel.metadata_url:
            try:
                requirements = _metadata_requirements(wheel.metadata_url)
            except Exception as error:
                logger.debug(
                    "Could not read the metadata of %s: %s", wheel.key, error
                )

        if requirements is None:
            # The index does not serve the metadata beside the wheel, so the
            # wheel itself has to be fetched — and kept, so that the install
            # does not fetch it a second time.
            path = _wheel_file(wheel)
            try:
                requirements = _wheel_metadata(path)
            except Exception as error:
                path.unlink(missing_ok=True)
                raise RuntimeError(
                    f"could not read the metadata of {wheel.key}: {error}"
                ) from error
            wheel.file = path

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
    expect: dict[str, str] | None = None,
    on_progress: Callable[[str, str, int, int], None] | None = None,
) -> list[str]:
    """Download the wheels and unpack them into the target.

    ``expect`` names something each package's version has to contain — a
    CUDA build asks for ``+cu126`` — so an index that quietly answers with
    the CPU build is refused instead of installed.

    ``on_progress`` is called with the phase, the package, the bytes done
    and the bytes expected, which is what a progress bar needs.

    Returns the list of packages that were installed.
    """
    target.mkdir(parents=True, exist_ok=True)

    def emit(phase: str, package: str = "", done: int = 0, total: int = 0) -> None:
        if on_progress is not None:
            on_progress(phase, package, done, total)

    emit("resolving")
    resolved = resolve(packages, indexes, report)

    if resolved.missing:
        raise RuntimeError(
            "these packages could not be found:\n"
            + "\n".join(resolved.missing)
        )

    for name, wanted in (expect or {}).items():
        wheel = resolved.wheels.get(name.lower())
        if wheel is None or not wanted:
            continue
        if wanted not in wheel.version:
            raise RuntimeError(
                f"the index offered {wheel.name} {wheel.version}, which is not "
                f"the {wanted} build that was asked for. It may not be "
                "serving that build right now; nothing was installed."
            )

    # Wheels are downloaded beside the target and unpacked from there: a
    # CUDA wheel is two gigabytes or more, which does not belong in memory.
    staging = target.parent / ".wheels"
    staging.mkdir(parents=True, exist_ok=True)

    try:
        for wheel in resolved.wheels.values():
            if wheel.file is not None:
                # Fetched already, to read what it needs.
                if report:
                    report(f"unpacking {wheel.key}")
                emit("unpacking", wheel.key)
                with zipfile.ZipFile(wheel.file) as archive:
                    archive.extractall(target)
                try:
                    wheel.file.unlink()
                except OSError:
                    pass
                wheel.file = None
                continue

            path = staging / _filename(wheel.url)

            if report:
                report(f"downloading {wheel.key}")
            emit("downloading", wheel.key)
            _download(
                wheel.url,
                path,
                on_bytes=lambda done, total, key=wheel.key: emit(
                    "downloading", key, done, total
                ),
            )

            if report:
                report(f"unpacking {wheel.key}")
            emit("unpacking", wheel.key)
            with zipfile.ZipFile(path) as archive:
                archive.extractall(target)

            try:
                path.unlink()
            except OSError:
                pass
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        for wheel in resolved.wheels.values():
            if wheel.file is not None:
                try:
                    wheel.file.unlink()
                except OSError:
                    pass
                wheel.file = None

    emit("finishing")
    return sorted(wheel.key for wheel in resolved.wheels.values())
