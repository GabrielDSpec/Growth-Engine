"""Módulo da Fábrica de Vídeos Multi-Canal do Growth Engine."""

from core.video_factory.storage import (
    STORAGE_ROOT,
    create_channel,
    delete_channel,
    ensure_channel_dir,
    get_channel,
    get_channel_files,
    list_channels,
    update_channel,
)

__all__ = [
    "STORAGE_ROOT",
    "create_channel",
    "delete_channel",
    "ensure_channel_dir",
    "get_channel",
    "get_channel_files",
    "list_channels",
    "update_channel",
]
