"""Opens an uploaded ZIP safely. Everything about the file is treated as hostile."""

import io
import stat
import zipfile
from pathlib import Path, PurePosixPath

MB = 1024 * 1024
MAX_ZIP = 25 * MB
MAX_PDF = 10 * MB
MAX_TOTAL = 100 * MB  # after unzipping, so a "zip bomb" is stopped
MAX_BIDDERS = 10
MAX_ENTRIES = 250
MAX_PAPERS = 20  # one company checking its own bid


class BadUpload(Exception):
    """The message is written for the person who uploaded the file."""


def check_pdf(data: bytes, name: str) -> None:
    if len(data) > MAX_PDF:
        raise BadUpload(f"{name} is larger than {MAX_PDF // MB} MB.")
    if not data.startswith(b"%PDF-"):
        raise BadUpload(f"{name} is not a PDF file.")


def _is_clutter(path: PurePosixPath) -> bool:
    """Files that Windows and macOS add to ZIPs by themselves."""
    names = (".DS_Store", "Thumbs.db", "desktop.ini")
    return path.name in names or "__MACOSX" in path.parts


def _safe_path(info: zipfile.ZipInfo) -> PurePosixPath:
    path = PurePosixPath(info.filename.replace("\\", "/"))
    unsafe = path.is_absolute() or ".." in path.parts or ":" in info.filename
    if unsafe or any(ord(c) < 32 or c in '<>"|?*' for c in info.filename):
        raise BadUpload("The ZIP contains an unsafe file path.")
    if stat.S_ISLNK(info.external_attr >> 16):
        raise BadUpload("The ZIP contains a link, which isn't allowed.")
    if info.flag_bits & 1:
        raise BadUpload("The ZIP is password protected. Please remove the password.")
    return path


def unpack_bidders(data: bytes, out: Path) -> list[Path]:
    """Writes <out>/<bidder>/<file>.pdf and returns the bidder folders."""
    if len(data) > MAX_ZIP:
        raise BadUpload(f"The ZIP is larger than {MAX_ZIP // MB} MB.")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, ValueError) as error:
        raise BadUpload("That file isn't a ZIP, or it is damaged.") from error
    with archive:
        entries = [info for info in archive.infolist() if not info.is_dir()]
        if len(entries) > MAX_ENTRIES:
            raise BadUpload(f"The ZIP has more than {MAX_ENTRIES} files.")
        files = [(info, _safe_path(info)) for info in entries]
        files = [(info, path) for info, path in files if not _is_clutter(path)]
        folders = {path.parts[:-1] for _, path in files}
        if not files or () in folders:
            raise BadUpload(
                "Put each bidder's PDFs in their own folder, then zip the folders."
            )
        if len({parts[-1].casefold() for parts in folders}) != len(folders):
            raise BadUpload("Two bidder folders have the same name.")
        if len(folders) > MAX_BIDDERS:
            raise BadUpload(f"BidLens checks up to {MAX_BIDDERS} bidders at a time.")
        # Every bidder folder must sit at the same level, with no folders inside it.
        if len({parts[:-1] for parts in folders}) != 1:
            raise BadUpload("Bidder folders can't contain other folders.")
        total = 0
        for info, path in files:
            if path.suffix.lower() != ".pdf":
                raise BadUpload(f"{path.name} isn't a PDF. Only PDFs are allowed.")
            content = _read_limited(archive, info)
            check_pdf(content, path.name)
            total += len(content)
            if total > MAX_TOTAL:
                raise BadUpload("The ZIP is too large once it is unzipped.")
            target = out / path.parts[-2] / path.name
            if target.exists():
                raise BadUpload(f"The ZIP contains {path.name} twice in one folder.")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
    return sorted(p for p in out.iterdir() if p.is_dir())


def save_papers(files: list[tuple[str, bytes]], out: Path) -> Path:
    """Writes one company's PDFs into a folder. Names come from the visitor."""
    if not files:
        raise BadUpload("Add at least one PDF.")
    if len(files) > MAX_PAPERS:
        raise BadUpload(f"BidLens checks up to {MAX_PAPERS} files at a time.")
    if sum(len(data) for _, data in files) > MAX_ZIP:
        raise BadUpload(f"The files are larger than {MAX_ZIP // MB} MB together.")
    out.mkdir(parents=True)
    used = set()
    for given, data in files:
        name = paper_name(given)
        if name.casefold() in used:
            raise BadUpload(f"Two files are called {name}.")
        used.add(name.casefold())
        check_pdf(data, name)
        (out / name).write_bytes(data)
    return out


def paper_name(given: str) -> str:
    """Only the last part of the name, with nothing that a disk could misread."""
    name = PurePosixPath(given.replace("\\", "/")).name.strip()
    bad = any(ord(c) < 32 or c in '<>:"|?*' for c in name)
    if bad or len(name) > 120 or not name.lower().endswith(".pdf"):
        raise BadUpload("Give each file a short, plain name that ends in .pdf.")
    return name


def _read_limited(archive: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    """The size written in a ZIP can be a lie, so count while reading."""
    try:
        with archive.open(info) as stream:
            content = stream.read(MAX_PDF + 1)
    except (zipfile.BadZipFile, NotImplementedError, OSError, EOFError) as error:
        raise BadUpload("The ZIP is damaged.") from error
    if len(content) > MAX_PDF:
        raise BadUpload(f"A file in the ZIP is larger than {MAX_PDF // MB} MB.")
    return content
