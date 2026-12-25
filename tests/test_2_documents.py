from pathlib import Path

import pytest
from pydantic import ValidationError

from bidlens.schemas import (
    BidderFolder,
    DocType,
    GSTCertificate,
    PANCard,
    TurnoverCertificate,
    UdyamCertificate,
)

EXAMPLE = Path(__file__).parent.parent / "examples" / "bidder_01_kaveri.json"


@pytest.fixture
def kaveri():
    return BidderFolder.model_validate_json(EXAMPLE.read_text(encoding="utf-8"))


def test_example_folder_loads(kaveri):
    assert len(kaveri.documents) == 4
    assert kaveri.unrecognised_files == ["company_brochure.pdf"]


def test_each_document_becomes_its_own_class(kaveri):
    assert {type(d) for d in kaveri.documents} == {
        GSTCertificate,
        PANCard,
        UdyamCertificate,
        TurnoverCertificate,
    }


def test_find_documents_by_type(kaveri):
    [pan_card] = kaveri.of_type(DocType.PAN_CARD)
    assert pan_card.pan.value == "AAKCK4821M"


def test_ids_inside_documents_are_normalised(kaveri):
    [cert] = kaveri.of_type(DocType.TURNOVER_CERTIFICATE)
    assert cert.pan.value == "AAKCK4821M"  # was lowercase in the JSON


def test_amounts_are_kept_as_printed(kaveri):
    [cert] = kaveri.of_type(DocType.TURNOVER_CERTIFICATE)
    assert cert.turnover_by_year[0].amount.value == "₹ 1.84 Cr"


def test_unknown_document_type_is_rejected():
    raw = {
        "bidder_id": "x",
        "bidder_name": "x",
        "documents": [
            {"doc_type": "aadhaar_card", "source_file": "a.pdf", "page_count": 1}
        ],
    }
    with pytest.raises(ValidationError):
        BidderFolder.model_validate(raw)


def test_missing_required_field_is_rejected():
    with pytest.raises(ValidationError):
        PANCard(source_file="pan.pdf", page_count=1, pan={"value": "AAKCK4821M"})


def test_folder_survives_json_round_trip(kaveri):
    assert BidderFolder.model_validate_json(kaveri.model_dump_json()) == kaveri
