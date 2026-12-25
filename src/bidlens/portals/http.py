"""The same mock portals over HTTP, and a client that survives their failures."""

import httpx
from fastapi import FastAPI

from .base import (
    DebarmentRecord,
    GSTRecord,
    PortalReply,
    PortalResult,
    Portals,
    RegistryRecord,
    UdyamRecord,
)


def create_app(portals: Portals) -> FastAPI:
    app = FastAPI(
        title="BidLens mock portals",
        description="Synthetic data. Not connected to any government system.",
    )

    @app.get("/gst")
    def gst(q: str) -> PortalReply[GSTRecord]:
        return portals.gst(q)

    @app.get("/udyam")
    def udyam(q: str) -> PortalReply[UdyamRecord]:
        return portals.udyam(q)

    @app.get("/registry")
    def registry(q: str) -> PortalReply[RegistryRecord]:
        return portals.registry(q)

    @app.get("/debarment")
    def debarment(q: str) -> PortalReply[DebarmentRecord]:
        return portals.debarment(q)

    return app


class HttpPortals:
    """Any network error or bad answer becomes UNAVAILABLE, never a pass."""

    def __init__(self, client: httpx.Client):
        self._client = client

    @classmethod
    def at(cls, base_url: str, timeout_s: float = 5.0) -> "HttpPortals":
        return cls(httpx.Client(base_url=base_url, timeout=timeout_s))

    def _ask(self, portal: str, query: str, record_type: type) -> PortalReply:
        try:
            response = self._client.get(f"/{portal}", params={"q": query})
            response.raise_for_status()
            return PortalReply[record_type].model_validate_json(response.content)
        except (httpx.HTTPError, ValueError):
            return PortalReply(
                portal=portal, query=query, result=PortalResult.UNAVAILABLE
            )

    def gst(self, gstin: str) -> PortalReply[GSTRecord]:
        return self._ask("gst", gstin, GSTRecord)

    def udyam(self, udyam_number: str) -> PortalReply[UdyamRecord]:
        return self._ask("udyam", udyam_number, UdyamRecord)

    def registry(self, name: str) -> PortalReply[RegistryRecord]:
        return self._ask("registry", name, RegistryRecord)

    def debarment(self, pan: str) -> PortalReply[DebarmentRecord]:
        return self._ask("debarment", pan, DebarmentRecord)
