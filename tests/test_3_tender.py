from pathlib import Path

import pytest
from pydantic import ValidationError

from bidlens.schemas import DocType, TenderRules

EXAMPLE = Path(__file__).parent.parent / "examples" / "tender_GEM-2026-B-6123456.json"


@pytest.fixture
def tender():
    return TenderRules.model_validate_json(EXAMPLE.read_text(encoding="utf-8"))


def test_example_tender_loads(tender):
    assert tender.bid_number == "GEM/2026/B/6123456"
    assert tender.quantity == 50


def test_turnover_is_whole_rupees(tender):
    assert tender.min_avg_turnover_inr == 12_000_000


def test_required_docs_are_doc_types(tender):
    assert DocType.TURNOVER_CERTIFICATE in tender.required_docs


def test_every_rule_cites_the_tender(tender):
    assert "1.2 Crore" in tender.sources["min_avg_turnover_inr"].quote


def test_defaults_for_a_minimal_tender():
    t = TenderRules(bid_number="GEM/2026/B/1", item="Gloves")
    assert t.min_avg_turnover_inr is None  # no turnover rule at all
    assert t.check_debarment is True  # always screen for bans
    assert t.mse_exempt is False


def test_negative_turnover_is_rejected():
    with pytest.raises(ValidationError):
        TenderRules(bid_number="b", item="i", min_avg_turnover_inr=-5)


def test_unknown_document_requirement_is_rejected():
    with pytest.raises(ValidationError):
        TenderRules(bid_number="b", item="i", required_docs=["horoscope"])
