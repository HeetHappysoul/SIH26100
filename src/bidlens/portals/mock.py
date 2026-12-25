"""Mock portals that answer from a generated JSON file."""

from pathlib import Path

from pydantic import Field

from bidlens.schemas import Strict

from .base import (
    DebarmentRecord,
    GSTRecord,
    PortalReply,
    PortalResult,
    RegistryRecord,
    UdyamRecord,
)


class PortalData(Strict):
    gst: dict[str, GSTRecord] = Field(default_factory=dict)
    udyam: dict[str, UdyamRecord] = Field(default_factory=dict)
    registry: dict[str, RegistryRecord] = Field(default_factory=dict)
    debarment: list[DebarmentRecord] = Field(default_factory=list)
    timeouts: list[str] = Field(
        default_factory=list, description='Queries that never answer: "gst:<GSTIN>".'
    )


def registry_key(name: str) -> str:
    return " ".join(name.upper().replace(".", " ").split())


class MockPortals:
    def __init__(self, data: PortalData):
        self._data = data

    @classmethod
    def from_file(cls, path: Path) -> "MockPortals":
        return cls(PortalData.model_validate_json(path.read_text(encoding="utf-8")))

    def _reply(self, portal: str, query: str, records: list) -> PortalReply:
        if f"{portal}:{query}" in self._data.timeouts:
            return PortalReply(
                portal=portal, query=query, result=PortalResult.UNAVAILABLE
            )
        result = PortalResult.FOUND if records else PortalResult.NOT_FOUND
        return PortalReply(portal=portal, query=query, result=result, records=records)

    def gst(self, gstin: str) -> PortalReply[GSTRecord]:
        record = self._data.gst.get(gstin)
        return self._reply("gst", gstin, [record] if record else [])

    def udyam(self, udyam_number: str) -> PortalReply[UdyamRecord]:
        record = self._data.udyam.get(udyam_number)
        return self._reply("udyam", udyam_number, [record] if record else [])

    def registry(self, name: str) -> PortalReply[RegistryRecord]:
        record = self._data.registry.get(registry_key(name))
        return self._reply("registry", name, [record] if record else [])

    def debarment(self, pan: str) -> PortalReply[DebarmentRecord]:
        records = [r for r in self._data.debarment if r.pan == pan]
        return self._reply("debarment", pan, records)
