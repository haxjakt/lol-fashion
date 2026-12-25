"""Load a cached or remote skin splash away from the GUI thread."""

from threading import Event

from PySide6.QtCore import QObject, QRunnable, Signal

from app.models.catalog import Champion, Skin
from app.services.data_dragon import CatalogError, DataDragon


class ArtworkSignals(QObject):
    ready = Signal(int, bytes)
    failed = Signal(int, str)


class ArtworkWorker(QRunnable):
    def __init__(self, request_id: int, champion: Champion, skin: Skin, cancelled: Event):
        super().__init__()
        self.request_id = request_id
        self.champion = champion
        self.skin = skin
        self.cancelled = cancelled
        self.signals = ArtworkSignals()

    def run(self) -> None:
        if self.cancelled.is_set():
            return
        try:
            with DataDragon() as dragon:
                image = dragon.skin_splash(self.champion, self.skin)
            if not self.cancelled.is_set():
                self.signals.ready.emit(self.request_id, image)
        except CatalogError as error:
            if not self.cancelled.is_set():
                self.signals.failed.emit(self.request_id, str(error))
