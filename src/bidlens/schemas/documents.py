"""What we extract from each bidder document."""

from typing import Annotated, Literal

from pydantic import Field

from .common import DocType, Extracted, ExtractedId, Strict


class BaseDocument(Strict):
    source_file: str = Field(description="File name inside the bidder folder.")
    page_count: int = Field(ge=1)


class GSTCertificate(BaseDocument):
    doc_type: Literal[DocType.GST_CERTIFICATE] = DocType.GST_CERTIFICATE
    gstin: ExtractedId
    legal_name: Extracted
    trade_name: Extracted = Field(default_factory=Extracted)
    constitution: Extracted
    address: Extracted
    date_of_liability: Extracted
    valid_to: Extracted = Field(default_factory=Extracted)
    registration_type: Extracted = Field(default_factory=Extracted)


class PANCard(BaseDocument):
    doc_type: Literal[DocType.PAN_CARD] = DocType.PAN_CARD
    pan: ExtractedId
    name: Extracted
    date_of_incorporation: Extracted


class UdyamCertificate(BaseDocument):
    doc_type: Literal[DocType.UDYAM_CERTIFICATE] = DocType.UDYAM_CERTIFICATE
    udyam_number: ExtractedId
    enterprise_name: Extracted
    enterprise_type: Extracted
    classification_year: Extracted
    major_activity: Extracted
    address: Extracted
    nic_code: Extracted = Field(default_factory=Extracted)
    date_of_registration: Extracted


class YearAmount(Strict):
    financial_year: Extracted
    amount: Extracted


class TurnoverCertificate(BaseDocument):
    doc_type: Literal[DocType.TURNOVER_CERTIFICATE] = DocType.TURNOVER_CERTIFICATE
    company_name: Extracted
    pan: ExtractedId
    turnover_by_year: list[YearAmount] = Field(default_factory=list)
    udin: ExtractedId
    ca_name: Extracted
    ca_membership_no: ExtractedId
    date_of_issue: Extracted


# "doc_type" decides which class gets built
BidderDocument = Annotated[
    GSTCertificate | PANCard | UdyamCertificate | TurnoverCertificate,
    Field(discriminator="doc_type"),
]


class BidderFolder(Strict):
    """Everything extracted from one bidder's folder."""

    bidder_id: str
    bidder_name: str
    documents: list[BidderDocument] = Field(default_factory=list)
    unrecognised_files: list[str] = Field(default_factory=list)

    def of_type(self, doc_type: DocType) -> list[BidderDocument]:
        return [d for d in self.documents if d.doc_type == doc_type]
