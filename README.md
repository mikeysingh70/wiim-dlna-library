# WiiM DLNA Library for Music Assistant

A Music Assistant music provider for browsing and playing tracks exposed by a WiiM or another UPnP ContentDirectory server. It reads the server's library and artwork URLs and lets Music Assistant stream the original track resource to any player that Music Assistant supports.

The initial implementation was built by Mikey Singh with assistance from OpenAI Codex. Tested with Music Assistant 2.11.3, a WiiM Ultra USB library, and a Chromecast Kitchen display; track playback and artwork were confirmed end to end.

## Features

- Configurable server host and port.
- Reads the UPnP device description and finds the ContentDirectory service.
- Browses server folders in pages of 100 items.
- Syncs playable tracks from the `Music` → `All Music` folder.
- Provides track metadata, duration, artwork, and the original HTTP media URL.
- Lets Music Assistant route playback to its configured players.

Albums, artists, playlists, and server-side search are not yet synchronized as typed Music Assistant library items. Playback is provided by Music Assistant; this provider does not control the WiiM renderer.

## Install

This provider is distributed through the Music Assistant community catalog. Enable the community catalog in Music Assistant's Marketplace, then install **WiiM DLNA Library**. Add a provider instance with the WiiM's host and port (the default is `192.168.1.199:8200`).

For standard installation, install it from the Music Assistant community catalog once it appears in your server's Marketplace. Before it appears there, it can be loaded from this repository by a Music Assistant development server.

## Network notes

The Music Assistant server must be able to reach the WiiM on the configured HTTP port. Players must also be able to reach the stream URL advertised by Music Assistant. If Music Assistant runs in Docker, configure its streamserver publish address to a LAN-reachable IP and allow the streamserver port through the host firewall.

## Development

The protocol parser tests are offline and use synthetic UPnP responses:

```sh
python -m unittest discover -s tests -v
```

The provider adapter targets the Music Assistant 2.11.3 provider API. A separate Music Assistant server is required to test setup and playback. Do not use production server data for development testing.

## License

MIT. See [LICENSE](LICENSE).
