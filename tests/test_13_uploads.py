import io
import stat
import zipfile

import pytest

from bidlens import uploads
from bidlens.uploads import BadUpload, check_pdf, unpack_bidders

PDF = b"%PDF-1.7 pretend"


def make_zip(files, change=None):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files:
            info = zipfile.ZipInfo(name)
            info.compress_type = zipfile.ZIP_DEFLATED
            if change:
                change(info)
            archive.writestr(info, data)
    return buffer.getvalue()


def unpack(files, out, change=None):
    return unpack_bidders(make_zip(files, change), out)


@pytest.mark.parametrize("prefix", ["", "bidders/"])
def test_one_folder_per_bidder(tmp_path, prefix):
    names = [f"{prefix}Alpha/gst.pdf", f"{prefix}Beta/pan.PDF", "__MACOSX/x/._a"]
    folders = unpack([(n, PDF) for n in names], tmp_path / "out")
    assert [f.name for f in folders] == ["Alpha", "Beta"]
    assert (folders[0] / "gst.pdf").read_bytes() == PDF


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("../evil/a.pdf", "unsafe"),
        ("a/../../evil.pdf", "unsafe"),
        ("/etc/a.pdf", "unsafe"),
        ("C:/Windows/a.pdf", "unsafe"),
        ("a\\..\\..\\b.pdf", "unsafe"),
        ("loose.pdf", "own folder"),
        ("a/run.exe", "Only PDFs"),
    ],
)
def test_bad_names_are_refused_and_nothing_escapes(tmp_path, name, message):
    out = tmp_path / "deep" / "out"
    out.mkdir(parents=True)
    with pytest.raises(BadUpload, match=message):
        unpack([(name, PDF)], out)
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


def test_links_are_refused(tmp_path):
    def as_link(info):
        info.external_attr = (stat.S_IFLNK | 0o777) << 16

    with pytest.raises(BadUpload, match="link"):
        unpack([("a/x.pdf", b"/etc/passwd")], tmp_path, as_link)


def test_a_zip_bomb_is_stopped_while_reading(tmp_path):
    bomb = make_zip([("a/x.pdf", PDF + b"0" * (uploads.MAX_PDF + 1))])
    assert len(bomb) < 100_000  # tiny on disk, over the limit once unzipped
    with pytest.raises(BadUpload, match="larger than 10 MB"):
        unpack_bidders(bomb, tmp_path)


def test_the_total_size_is_limited_too(tmp_path, monkeypatch):
    monkeypatch.setattr(uploads, "MAX_TOTAL", 1000)
    with pytest.raises(BadUpload, match="too large once"):
        unpack([(f"a/{i}.pdf", PDF + b"0" * 400) for i in range(4)], tmp_path)


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ([], "own folder"),
        ([("a/x.pdf", b"MZ not a pdf")], "not a PDF"),
        ([(f"b{i}/x.pdf", PDF) for i in range(11)], "up to 10 bidders"),
        ([("a/x.pdf", PDF), ("a/more/y.pdf", PDF)], "other folders"),
        ([("one/a/x.pdf", PDF), ("two/A/x.pdf", PDF)], "same name"),
        ([(f"a/{i}.pdf", PDF) for i in range(251)], "more than 250"),
    ],
)
def test_other_problems_have_clear_messages(tmp_path, files, message):
    with pytest.raises(BadUpload, match=message):
        unpack(files, tmp_path)


def test_not_a_zip(tmp_path):
    with pytest.raises(BadUpload, match="isn't a ZIP"):
        unpack_bidders(b"hello", tmp_path)


def test_a_renamed_file_is_not_a_pdf():
    with pytest.raises(BadUpload, match="not a PDF"):
        check_pdf(b"MZ", "tender.pdf")
