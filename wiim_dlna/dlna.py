"""Small asynchronous UPnP ContentDirectory client."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

CONTENT_DIRECTORY = "urn:schemas-upnp-org:service:ContentDirectory:1"
SOAP_ENVELOPE = "http://schemas.xmlsoap.org/soap/envelope/"
SOAP_ACTION = f'"{CONTENT_DIRECTORY}#Browse"'


@dataclass(frozen=True, slots=True)
class DlnaResource:
    """One playable resource advertised by a DLNA item."""

    url: str
    protocol_info: str | None = None
    duration: float | None = None


@dataclass(frozen=True, slots=True)
class DlnaItem:
    """A DLNA container or media item."""

    object_id: str
    parent_id: str
    title: str
    upnp_class: str
    artist: str | None = None
    album: str | None = None
    album_art_uri: str | None = None
    resources: tuple[DlnaResource, ...] = ()

    @property
    def is_container(self) -> bool:
        """Return whether this item is a browseable container."""
        return self.upnp_class.startswith("object.container")

    @property
    def is_audio(self) -> bool:
        """Return whether this item advertises an audio class."""
        return self.upnp_class.startswith("object.item.audioItem")


@dataclass(frozen=True, slots=True)
class BrowseResult:
    """Result of one ContentDirectory Browse operation."""

    items: tuple[DlnaItem, ...]
    total_matches: int
    number_returned: int
    update_id: str | None


def _child_text(element: ET.Element, name: str) -> str | None:
    """Return text of the first child with the requested local XML name."""
    for child in element:
        if child.tag.rsplit("}", 1)[-1] == name:
            return (child.text or "").strip() or None
    return None


def parse_device_description(xml_text: str, description_url: str) -> str:
    """Resolve the ContentDirectory control URL from a UPnP device description."""
    root = ET.fromstring(xml_text)
    for service in root.iter():
        if service.tag.rsplit("}", 1)[-1] != "service":
            continue
        service_type = _child_text(service, "serviceType")
        control_url = _child_text(service, "controlURL")
        if service_type and service_type.startswith(CONTENT_DIRECTORY) and control_url:
            return urljoin(description_url, control_url)
    raise ValueError("Device description has no ContentDirectory control URL")


def build_browse_request(
    object_id: str,
    starting_index: int = 0,
    requested_count: int = 100,
    browse_flag: str = "BrowseDirectChildren",
) -> str:
    """Build a ContentDirectory SOAP Browse request."""
    safe_id = escape(object_id)
    safe_flag = escape(browse_flag)
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        f'<s:Envelope xmlns:s="{SOAP_ENVELOPE}" '
        's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
        "<s:Body>"
        f'<u:Browse xmlns:u="{CONTENT_DIRECTORY}">'
        f"<ObjectID>{safe_id}</ObjectID>"
        f"<BrowseFlag>{safe_flag}</BrowseFlag>"
        "<Filter>*</Filter>"
        f"<StartingIndex>{max(0, starting_index)}</StartingIndex>"
        f"<RequestedCount>{max(0, requested_count)}</RequestedCount>"
        "<SortCriteria></SortCriteria>"
        "</u:Browse></s:Body></s:Envelope>"
    )


def _parse_resource(element: ET.Element) -> DlnaResource | None:
    """Parse a DLNA resource element."""
    url = (element.text or "").strip()
    if not url:
        return None
    duration: float | None = None
    raw_duration = element.attrib.get("duration")
    if raw_duration:
        try:
            pieces = [float(piece) for piece in raw_duration.split(":")]
            duration = 0.0
            for piece in pieces:
                duration = duration * 60 + piece
        except ValueError:
            duration = None
    return DlnaResource(
        url=url,
        protocol_info=element.attrib.get("protocolInfo"),
        duration=duration,
    )


def _parse_didl_item(element: ET.Element) -> DlnaItem:
    """Parse a DIDL-Lite item or container element."""
    resources = tuple(
        resource
        for child in element
        if child.tag.rsplit("}", 1)[-1] == "res"
        if (resource := _parse_resource(child)) is not None
    )
    artist = _child_text(element, "artist") or _child_text(element, "creator")
    album_art = _child_text(element, "albumArtURI")
    return DlnaItem(
        object_id=element.attrib.get("id", ""),
        parent_id=element.attrib.get("parentID", ""),
        title=_child_text(element, "title") or "Untitled",
        upnp_class=_child_text(element, "class") or "",
        artist=artist,
        album=_child_text(element, "album"),
        album_art_uri=album_art,
        resources=resources,
    )


def parse_browse_response(xml_text: str) -> BrowseResult:
    """Parse the SOAP response and its embedded DIDL-Lite result."""
    root = ET.fromstring(xml_text)
    values = {
        element.tag.rsplit("}", 1)[-1]: element.text
        for element in root.iter()
        if element.tag.rsplit("}", 1)[-1] in {
            "Result",
            "TotalMatches",
            "NumberReturned",
            "UpdateID",
            "faultstring",
        }
    }
    if fault := values.get("faultstring"):
        raise ValueError(f"ContentDirectory SOAP fault: {fault}")
    if not values.get("Result"):
        raise ValueError("ContentDirectory response has no Result element")
    didl_root = ET.fromstring(values["Result"] or "")
    items = tuple(
        _parse_didl_item(child)
        for child in didl_root
        if child.tag.rsplit("}", 1)[-1] in {"item", "container"}
    )
    return BrowseResult(
        items=items,
        total_matches=int(values.get("TotalMatches") or 0),
        number_returned=int(values.get("NumberReturned") or len(items)),
        update_id=values.get("UpdateID"),
    )


class ContentDirectoryClient:
    """Asynchronous client for a UPnP ContentDirectory service."""

    def __init__(self, session: Any, description_url: str) -> None:
        """Create a client using a Music Assistant-owned aiohttp session."""
        self._session = session
        self.description_url = description_url
        self.control_url: str | None = None

    async def connect(self) -> None:
        """Read the device description and resolve the ContentDirectory service."""
        async with self._session.get(self.description_url) as response:
            response.raise_for_status()
            description = await response.text()
        self.control_url = parse_device_description(description, self.description_url)

    async def browse(
        self,
        object_id: str,
        starting_index: int = 0,
        requested_count: int = 100,
        browse_flag: str = "BrowseDirectChildren",
    ) -> BrowseResult:
        """Browse a page or metadata record from the ContentDirectory."""
        if not self.control_url:
            raise RuntimeError("ContentDirectory client is not connected")
        body = build_browse_request(object_id, starting_index, requested_count, browse_flag)
        async with self._session.post(
            self.control_url,
            data=body.encode("utf-8"),
            headers={
                "Content-Type": 'text/xml; charset="utf-8"',
                "SOAPAction": SOAP_ACTION,
            },
        ) as response:
            response.raise_for_status()
            response_text = await response.text()
        return parse_browse_response(response_text)

