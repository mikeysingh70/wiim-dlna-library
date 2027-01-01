"""Offline tests for the UPnP ContentDirectory parser and request builder."""

from __future__ import annotations

import unittest
import importlib.util
import sys
from pathlib import Path

_DLNA_PATH = Path(__file__).parents[1] / "wiim_dlna" / "dlna.py"
_SPEC = importlib.util.spec_from_file_location("wiim_dlna_protocol", _DLNA_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_DLNA = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _DLNA
_SPEC.loader.exec_module(_DLNA)
build_browse_request = _DLNA.build_browse_request
parse_browse_response = _DLNA.parse_browse_response
parse_device_description = _DLNA.parse_device_description


DEVICE_DESCRIPTION = """<?xml version="1.0"?>
<root xmlns="urn:schemas-upnp-org:device-1-0">
  <device><serviceList><service>
    <serviceType>urn:schemas-upnp-org:service:ContentDirectory:1</serviceType>
    <controlURL>/ctl/ContentDir</controlURL>
  </service></serviceList></device>
</root>"""

BROWSE_RESPONSE = """<?xml version="1.0"?>
<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/">
  <s:Body><u:BrowseResponse xmlns:u="urn:schemas-upnp-org:service:ContentDirectory:1">
    <Result>&lt;DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/"&gt;
      &lt;item id="1$4$B" parentID="1$4"&gt;
        &lt;dc:title&gt;Voices Carry&lt;/dc:title&gt;
        &lt;upnp:class&gt;object.item.audioItem.musicTrack&lt;/upnp:class&gt;
        &lt;upnp:artist&gt;'Til Tuesday&lt;/upnp:artist&gt;
        &lt;upnp:album&gt;Voices Carry&lt;/upnp:album&gt;
        &lt;upnp:albumArtURI&gt;http://192.168.1.199:8200/AlbumArt/cover.jpg&lt;/upnp:albumArtURI&gt;
        &lt;res protocolInfo="http-get:*:audio/mpeg:*" duration="00:04:20.000"&gt;http://192.168.1.199:8200/MediaItems/40.mp3&lt;/res&gt;
      &lt;/item&gt;
    &lt;/DIDL-Lite&gt;</Result>
    <NumberReturned>1</NumberReturned><TotalMatches>1</TotalMatches><UpdateID>7</UpdateID>
  </u:BrowseResponse></s:Body>
</s:Envelope>"""


class DlnaTests(unittest.TestCase):
    """Verify ContentDirectory request and response handling."""

    def test_control_url_is_resolved(self) -> None:
        self.assertEqual(
            parse_device_description(
                DEVICE_DESCRIPTION, "http://192.168.1.199:8200/rootDesc.xml"
            ),
            "http://192.168.1.199:8200/ctl/ContentDir",
        )

    def test_request_escapes_object_id_and_includes_paging(self) -> None:
        request = build_browse_request("1&2", starting_index=100, requested_count=100)
        self.assertIn("<ObjectID>1&amp;2</ObjectID>", request)
        self.assertIn("<StartingIndex>100</StartingIndex>", request)
        self.assertIn("<RequestedCount>100</RequestedCount>", request)

    def test_nested_didl_response_parses_track_urls_and_metadata(self) -> None:
        result = parse_browse_response(BROWSE_RESPONSE)
        self.assertEqual(result.total_matches, 1)
        self.assertEqual(len(result.items), 1)
        item = result.items[0]
        self.assertEqual(item.object_id, "1$4$B")
        self.assertEqual(item.title, "Voices Carry")
        self.assertEqual(item.artist, "'Til Tuesday")
        self.assertEqual(item.album, "Voices Carry")
        self.assertEqual(item.resources[0].duration, 260)
        self.assertEqual(
            item.resources[0].url,
            "http://192.168.1.199:8200/MediaItems/40.mp3",
        )


if __name__ == "__main__":
    unittest.main()
