"""The shape an extractor must answer in. The AI and the regex baseline share it.

It is flat on purpose: a simple shape is easier for a model to fill correctly. Code
then turns it into the strict document schemas.
"""

from typing import Literal

from pydantic import BaseModel, Field

from bidlens.schemas import (
    DocType,
    GSTCertificate,
    PANCard,
    TurnoverCertificate,
    UdyamCertificate,
)

CLASSES = {
    DocType.GST_CERTIFICATE: GSTCertificate,
    DocType.PAN_CARD: PANCard,
    DocType.UDYAM_CERTIFICATE: UdyamCertificate,
    DocType.TURNOVER_CERTIFICATE: TurnoverCertificate,
}
_NOT_READ = {"source_file", "page_count", "doc_type", "turnover_by_year"}
FIELDS: dict[DocType, list[str]] = {
    doc_type: [name for name in cls.model_fields if name not in _NOT_READ]
    for doc_type, cls in CLASSES.items()
}


class FieldAnswer(BaseModel):
    name: str
    value: str = Field(description="Copied exactly as printed.")
    page: int
    quote: str = Field(description="The printed line that contains the value.")


class TurnoverRowAnswer(BaseModel):
    financial_year: str
    amount: str = Field(description="Copied exactly as printed, with its unit.")
    page: int
    quote: str = Field(description="The printed line with both the year and amount.")


class DocumentAnswer(BaseModel):
    file: str
    doc_type: Literal[
        "gst_certificate",
        "pan_card",
        "udyam_certificate",
        "turnover_certificate",
        "other",
    ]
    fields: list[FieldAnswer] = Field(default_factory=list)
    turnover_rows: list[TurnoverRowAnswer] = Field(default_factory=list)


class FolderAnswer(BaseModel):
    documents: list[DocumentAnswer]
