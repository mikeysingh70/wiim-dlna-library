"""WiiM and UPnP ContentDirectory music source for Music Assistant 2.11.3."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Sequence
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from music_assistant_models.enums import (
    ContentType,
    ImageType,
    MediaType,
    ProviderFeature,
    StreamType,
)
from music_assistant_models.errors import MediaNotFoundError
from music_assistant_models.media_items import (
    AudioFormat,
    BrowseFolder,
    ItemMapping,
    MediaItemImage,
    MediaItemMetadata,
    MediaItemType,
    ProviderMapping,
    Track,
    UniqueList,
)
from music_assistant_models.streamdetails import StreamDetails

from music_assistant.models.music_provider import MusicProvider

from .constants import CONF_HOST, CONF_PORT, MUSIC_OBJECT_ID, PAGE_SIZE
from .dlna import ContentDirectoryClient, DlnaItem

if TYPE_CHECKING:
    from music_assistant_models.config_entries import ProviderConfig
    from music_assistant_models.provider import ProviderManifest

    from music_assistant.mass import MusicAssistant
    from music_assistant.models import ProviderInstanceType


SUPPORTED_FEATURES = {ProviderFeature.BROWSE, ProviderFeature.LIBRARY_TRACKS}


async def setup(
    mass: MusicAssistant, manifest: ProviderManifest, config: ProviderConfig
) -> ProviderInstanceType:
    """Initialize a WiiM DLNA provider instance."""
    return WiimDlnaProvider(mass, manifest, config, SUPPORTED_FEATURES)


class WiimDlnaProvider(MusicProvider):
    """Browse and stream tracks from a UPnP ContentDirectory server."""

    def __init__(
        self,
        mass: MusicAssistant,
        manifest: ProviderManifest,
        config: ProviderConfig,
        supported_features: set[ProviderFeature] | None = None,
    ) -> None:
        """Initialize provider state."""
        super().__init__(mass, manifest, config, supported_features)
        self._client: ContentDirectoryClient | None = None
        self._music_object_id = MUSIC_OBJECT_ID
        self._all_music_object_id: str | None = None
        self._items: dict[str, DlnaItem] = {}

    @property
    def is_streaming_provider(self) -> bool:
        """Return False because this provider exposes a user's own media server."""
        return False

    async def handle_async_init(self) -> None:
        """Connect to the configured server and locate its all-music container."""
        host = str(self.get_setup_value(CONF_HOST))
        port = int(self.get_setup_value(CONF_PORT))
        description_url = f"http://{host}:{port}/rootDesc.xml"
        self._client = ContentDirectoryClient(self.mass.http_session, description_url)
        await self._client.connect()

        root = await self._client.browse("0", requested_count=100)
        music = next(
            (item for item in root.items if item.is_container and item.title.casefold() == "music"),
            None,
        )
        if music is None:
            raise ValueError("No Music container was found at the configured DLNA server")
        self._music_object_id = music.object_id
        music_children = await self._client.browse(music.object_id, requested_count=100)
        all_music = next(
            (
                item
                for item in music_children.items
                if item.is_container and item.title.casefold() in {"all music", "all tracks"}
            ),
            None,
        )
        if all_music is None:
            raise ValueError("No All Music container was found under the Music container")
        self._all_music_object_id = all_music.object_id

    async def get_library_tracks(self) -> AsyncGenerator[Track]:
        """Yield tracks from the DLNA All Music container in pages."""
        if not self._client or not self._all_music_object_id:
            return
        starting_index = 0
        while True:
            result = await self._client.browse(
                self._all_music_object_id,
                starting_index=starting_index,
                requested_count=PAGE_SIZE,
            )
            if not result.items:
                return
            for item in result.items:
                if item.is_audio and item.resources:
                    yield self._to_track(item)
            starting_index += result.number_returned
            if starting_index >= result.total_matches or result.number_returned < PAGE_SIZE:
                return

    async def get_track(self, prov_track_id: str) -> Track:
        """Retrieve full track metadata from the DLNA server."""
        item = self._items.get(prov_track_id)
        if item is None:
            result = await self._require_client().browse(
                prov_track_id, requested_count=0, browse_flag="BrowseMetadata"
            )
            item = result.items[0] if result.items else None
        if item is None or not item.is_audio or not item.resources:
            raise MediaNotFoundError(f"DLNA track not found: {prov_track_id}")
        self._remember_item(item)
        return self._to_track(item)

    async def get_stream_details(
        self, item_id: str, media_type: MediaType
    ) -> StreamDetails:
        """Return the original HTTP resource URL for Music Assistant playback."""
        item = self._items.get(item_id)
        if item is None:
            await self.get_track(item_id)
            item = self._items[item_id]
        if not item.resources:
            raise MediaNotFoundError(f"DLNA track has no playable resource: {item_id}")
        return StreamDetails(
            provider=self.instance_id,
            item_id=item_id,
            path=item.resources[0].url,
            audio_format=AudioFormat(content_type=ContentType.UNKNOWN),
            media_type=media_type,
            stream_type=StreamType.HTTP,
            allow_seek=True,
            can_seek=True,
        )

    async def browse(self, path: str) -> Sequence[MediaItemType | ItemMapping | BrowseFolder]:
        """Browse a DLNA object id, returning a page and a next-page folder when needed."""
        object_id, starting_index = self._parse_path(path)
        result = await self._require_client().browse(
            object_id, starting_index=starting_index, requested_count=PAGE_SIZE
        )
        output: list[MediaItemType | ItemMapping | BrowseFolder] = []
        for item in result.items:
            if item.is_container:
                output.append(
                    BrowseFolder(
                        item_id=item.object_id,
                        provider=self.instance_id,
                        name=item.title,
                        path=f"{self.instance_id}://{item.object_id}",
                    )
                )
            elif item.is_audio and item.resources:
                self._remember_item(item)
                output.append(self._to_track(item))
        next_index = starting_index + result.number_returned
        if next_index < result.total_matches and result.number_returned:
            output.append(
                BrowseFolder(
                    item_id=f"page:{object_id}:{next_index}",
                    provider=self.instance_id,
                    name=f"More items (from {next_index + 1})",
                    path=f"{self.instance_id}://{object_id}?start={next_index}",
                )
            )
        return output

    def _remember_item(self, item: DlnaItem) -> None:
        """Cache recently browsed items without growing with the full library."""
        self._items[item.object_id] = item
        while len(self._items) > PAGE_SIZE * 4:
            self._items.pop(next(iter(self._items)))

    def _to_track(self, item: DlnaItem) -> Track:
        """Convert a DLNA audio item to a Music Assistant Track."""
        image = (
            MediaItemImage(
                type=ImageType.THUMB,
                path=item.album_art_uri,
                provider=self.instance_id,
                remotely_accessible=True,
            )
            if item.album_art_uri
            else None
        )
        artists = (
            UniqueList(
                [
                    ItemMapping(
                        item_id=f"artist:{item.artist.casefold()}",
                        provider=self.instance_id,
                        name=item.artist,
                        media_type=MediaType.ARTIST,
                    )
                ]
            )
            if item.artist
            else UniqueList()
        )
        album = (
            ItemMapping(
                item_id=f"album:{item.album.casefold()}:{(item.artist or '').casefold()}",
                provider=self.instance_id,
                name=item.album,
                media_type=MediaType.ALBUM,
                image=image,
            )
            if item.album
            else None
        )
        return Track(
            item_id=item.object_id,
            provider=self.instance_id,
            name=item.title,
            provider_mappings={
                ProviderMapping(
                    item_id=item.object_id,
                    provider_domain=self.domain,
                    provider_instance=self.instance_id,
                    available=True,
                )
            },
            artists=artists,
            album=album,
            duration=item.resources[0].duration or 0,
            metadata=MediaItemMetadata(images=UniqueList([image]) if image else UniqueList()),
        )

    def _parse_path(self, path: str) -> tuple[str, int]:
        """Parse an MA browse path into a DLNA object id and page offset."""
        value = path.split("://", 1)[-1] if "://" in path else path
        object_id, _, query = value.partition("?")
        start = 0
        for part in query.split("&"):
            key, _, raw_value = part.partition("=")
            if key == "start":
                try:
                    start = max(0, int(raw_value))
                except ValueError:
                    start = 0
        return object_id or "0", start

    def _require_client(self) -> ContentDirectoryClient:
        """Return the connected client or raise a clear provider error."""
        if self._client is None:
            raise RuntimeError("WiiM DLNA provider is not connected")
        return self._client

