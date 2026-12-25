"""Shared building blocks. Schemas record what a document SAYS, not what is TRUE."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Strict(BaseModel):
    """Base for all models: unknown fields are an error."""

    model_config = ConfigDict(extra="forbid")


class DocType(StrEnum):
    GST_CERTIFICATE = "gst_certificate"
    PAN_CARD = "pan_card"
    UDYAM_CERTIFICATE = "udyam_certificate"
    TURNOVER_CERTIFICATE = "turnover_certificate"


class Extracted(Strict):
    """One value copied from a document, plus where it was found."""

    value: str | None = Field(
        default=None, description="Copied verbatim. null if absent."
    )
    page: int | None = Field(default=None, ge=1)
    quote: str | None = Field(
        default=None, description="Surrounding text, shown as evidence."
    )

    @field_validator("value")
    @classmethod
    def blank_is_none(cls, v):
        if v is None:
            return None
        v = v.strip()
        return v or None

    @property
    def found(self) -> bool:
        return self.value is not None


class ExtractedId(Extracted):
    """PAN, GSTIN, Udyam no. etc. Uppercased, spaces removed. NOT validated:
    an invalid ID is a finding to report, not a crash."""

    @field_validator("value")
    @classmethod
    def normalise(cls, v):
        if v is None:
            return None
        v = "".join(v.split()).upper()
        return v or None
