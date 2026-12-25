"""Keep GUI tests independent of the public thumbnail service."""

import pytest


@pytest.fixture(autouse=True)
def no_live_thumbnail_requests(monkeypatch):
    from app.gui.skin_thumbnail import SkinThumbnails
    from app.gui.chroma_swatches import ChromaMetadata
    from app.gui.main_window import MainWindow

    monkeypatch.setattr(SkinThumbnails, "request", lambda *args: None)
    monkeypatch.setattr(ChromaMetadata, "request", lambda *args: None)
    monkeypatch.setattr(MainWindow, "_start_official_sync", lambda *args: None)
