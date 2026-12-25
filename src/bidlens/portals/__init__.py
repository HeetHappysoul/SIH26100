"""Government portals behind one interface. Only mock versions exist."""

from .base import (
    DebarmentRecord,
    GSTRecord,
    PortalReply,
    PortalResult,
    Portals,
    RegistryRecord,
    UdyamRecord,
    UdyamYear,
)
from .mock import MockPortals, PortalData

__all__ = [
    "DebarmentRecord",
    "GSTRecord",
    "MockPortals",
    "PortalData",
    "PortalReply",
    "PortalResult",
    "Portals",
    "RegistryRecord",
    "UdyamRecord",
    "UdyamYear",
]
