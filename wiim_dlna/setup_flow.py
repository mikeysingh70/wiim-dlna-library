"""Initial host and port setup for the WiiM DLNA provider."""

from __future__ import annotations

from typing import TYPE_CHECKING

from music_assistant_models.config_entries import ConfigEntry
from music_assistant_models.enums import ConfigEntryType

from .constants import CONF_HOST, CONF_PORT, DEFAULT_HOST, DEFAULT_PORT

if TYPE_CHECKING:
    from music_assistant.models.setup_flow import SetupSession


async def run_setup(session: SetupSession) -> None:
    """Collect the DLNA server host and port."""
    values = await session.form(
        [
            ConfigEntry(
                key=CONF_HOST,
                type=ConfigEntryType.STRING,
                required=True,
                default_value=DEFAULT_HOST,
            ),
            ConfigEntry(
                key=CONF_PORT,
                type=ConfigEntryType.INTEGER,
                required=True,
                default_value=DEFAULT_PORT,
            ),
        ],
        step_id="server",
        last_step=True,
    )
    await session.finish({CONF_HOST: str(values[CONF_HOST]), CONF_PORT: int(values[CONF_PORT])})

