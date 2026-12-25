import hashlib
from collections import Counter

import httpx
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from bidlens.evaluation import World, evaluate
from bidlens.ids import gstin_check_digit, is_gstin_shape, is_pan, is_udyam
from bidlens.pdf_text import quote_on_page, read_pages
from bidlens.portals import PortalResult
from bidlens.portals.http import HttpPortals, create_app
from bidlens.schemas import DocType, Extracted
from bidlens.synth.blind import build_blind_world
from bidlens.synth.sheet import MARK
from bidlens.synth.world import build_world


def digests(folder):
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in folder.rglob("*")
        if p.is_file()
    }


def fields_of(document):
    """Every extracted field in a document, including the turnover rows."""
    for name in type(document).model_fields:
        value = getattr(document, name)
        if isinstance(value, Extracted):
            yield name, value
    for row in getattr(document, "turnover_by_year", []):
        yield "financial_year", row.financial_year
        yield "amount", row.amount


def bidder_dir(world, bidder):
    return world / "tenders" / bidder.tender_id / "bidders" / bidder.bidder_id


def test_check_digit_matches_a_published_example():
    assert gstin_check_digit("06AAGCH6000C1Z") == "9"


def test_rebuilding_gives_identical_files(world, tmp_path):
    build_world(tmp_path / "again")
    assert digests(world) == digests(tmp_path / "again")


def test_build_refuses_to_replace_a_folder_it_did_not_make(tmp_path):
    (tmp_path / "mine.txt").write_text("keep me")
    with pytest.raises(SystemExit):
        build_world(tmp_path)
    assert (tmp_path / "mine.txt").exists()


def test_fifty_bidders_and_every_case_in_both_splits(truth):
    assert len(truth.bidders) == 50
    every_case = {f"F{n}" for n in range(1, 14)} | {"clean"}
    for split in ("dev", "test"):
        cases = Counter(b.case for b in truth.bidders if b.split == split)
        assert set(cases) == every_case


def test_ids_are_unique_and_well_formed(truth):
    gstins = []
    for bidder in truth.bidders:
        for doc in bidder.folder.of_type(DocType.GST_CERTIFICATE):
            gstins.append(doc.gstin.value)
            assert is_gstin_shape(doc.gstin.value)
        for doc in bidder.folder.of_type(DocType.PAN_CARD):
            assert is_pan(doc.pan.value)
        for doc in bidder.folder.of_type(DocType.UDYAM_CERTIFICATE):
            assert is_udyam(doc.udyam_number.value)
    assert len(gstins) == len(set(gstins)) == 50


def test_every_quote_in_the_answer_key_is_on_its_page(world, truth):
    for bidder in truth.bidders:
        for doc in bidder.folder.documents:
            pages = read_pages(bidder_dir(world, bidder) / doc.source_file)
            assert len(pages) == doc.page_count
            for name, field in fields_of(doc):
                if field.found:
                    where = (bidder.bidder_id, doc.source_file, name)
                    assert quote_on_page(field.quote, field.page, pages), where


def test_tenders_are_long_and_their_rules_are_where_we_say(world, truth):
    for tender in truth.tenders:
        pages = read_pages(world / "tenders" / tender.tender_id / "tender.pdf")
        assert 25 <= len(pages) == tender.page_count <= 40
        assert any(len(c) == 2 for c in tender.gold_clauses.values())  # an amendment
        for source in tender.rules.sources.values():
            assert quote_on_page(source.quote, source.page, pages)


def test_every_page_is_marked_synthetic(world):
    for pdf in world.rglob("*.pdf"):
        assert all(MARK in page for page in read_pages(pdf)), pdf


def test_files_do_not_leak_the_answers(world):
    for pdf in world.rglob("*.pdf"):
        assert set(PdfReader(pdf).metadata) <= {"/Producer", "/CreationDate"}
        assert not any(w in pdf.name.lower() for w in ("fault", "clean", "fake"))
        if "tender.pdf" != pdf.name:
            text = " ".join(read_pages(pdf)).lower()
            assert not any(w in text for w in ("planted", "fault", "ground truth"))


def test_every_portal_answers_for_every_bidder(truth, portals):
    """An answer may be "not found", but only the F13 bidders get silence."""
    silent = []
    for b in truth.bidders:
        replies = [portals.registry(b.folder.bidder_name)]
        for doc in b.folder.of_type(DocType.GST_CERTIFICATE):
            replies.append(portals.gst(doc.gstin.value))
            replies.append(portals.debarment(doc.gstin.value[2:12]))
        for doc in b.folder.of_type(DocType.UDYAM_CERTIFICATE):
            replies.append(portals.udyam(doc.udyam_number.value))
        assert replies[0].result == PortalResult.FOUND
        if any(r.result == PortalResult.UNAVAILABLE for r in replies):
            silent.append(b.case)
    assert silent == ["F13", "F13"]


def test_http_portals_give_the_same_answers(truth, portals):
    http = HttpPortals(TestClient(create_app(portals)))
    for bidder in truth.bidders[:10]:
        [gst] = bidder.folder.of_type(DocType.GST_CERTIFICATE)
        assert http.gst(gst.gstin.value) == portals.gst(gst.gstin.value)
        name = bidder.folder.bidder_name
        assert http.registry(name) == portals.registry(name)


@pytest.mark.parametrize(
    "handler",
    [
        lambda request: httpx.Response(500),
        lambda request: httpx.Response(200, text="<html>maintenance</html>"),
        lambda request: (_ for _ in ()).throw(httpx.ReadTimeout("slow")),
    ],
)
def test_a_broken_portal_is_unavailable_and_never_a_pass(handler):
    client = httpx.Client(
        transport=httpx.MockTransport(handler), base_url="http://portal"
    )
    assert HttpPortals(client).gst("x").result == PortalResult.UNAVAILABLE


def test_the_second_blind_set_has_a_sound_answer_key(tmp_path):
    truth = build_blind_world(tmp_path / "blind")
    assert len(truth.bidders) == 30
    assert sum(b.is_fault for b in truth.bidders) == 13
    world = World.load(tmp_path / "blind")
    scores = evaluate(world, "test", "truth", None, "whole", True).scores
    assert scores.verdicts.hits == 30
