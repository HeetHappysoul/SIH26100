"""What a portal can be asked, and what it can answer.

A portal that fails or times out says UNAVAILABLE. That is never a pass.
"""

from datetime import date
from enum import StrEnum
from typing import Protocol

from pydantic import Field

from bidlens.schemas import Strict


class GSTRecord(Strict):
    gstin: str
    legal_name: str
    status: str = Field(description="Active, Cancelled or Suspended.")
    status_since: date


class UdyamYear(Strict):
    year: str
    enterprise_type: str


class UdyamRecord(Strict):
    udyam_number: str
    enterprise_name: str
    pan: str
    major_activity: str
    classification: list[UdyamYear] = Field(description="Oldest first.")
    moved_up_on: date | None = Field(
        default=None, description="Date of the last upward reclassification."
    )


class RegistryRecord(Strict):
    """One company name. A renamed company has a record for each name it held."""

    name: str
    current: bool
    renamed_to: str | None = None
    renamed_from: str | None = None
    renamed_on: date | None = None


class DebarmentRecord(Strict):
    name: str
    pan: str
    authority: str
    start: date
    end: date


class PortalResult(StrEnum):
    FOUND = "found"
    NOT_FOUND = "not_found"
    UNAVAILABLE = "unavailable"


class PortalReply[T](Strict):
    portal: str
    query: str
    result: PortalResult
    records: list[T] = Field(default_factory=list)


class Portals(Protocol):
    def gst(self, gstin: str) -> PortalReply[GSTRecord]: ...
    def udyam(self, udyam_number: str) -> PortalReply[UdyamRecord]: ...
    def registry(self, name: str) -> PortalReply[RegistryRecord]: ...
    def debarment(self, pan: str) -> PortalReply[DebarmentRecord]: ...
