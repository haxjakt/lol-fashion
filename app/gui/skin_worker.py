"""Load a champion's skins without blocking the desktop interface."""

from threading import Event

from PySide6.QtCore import QObject, QRunnable, Signal

from app.models.catalog import Champion
from app.services.data_dragon import CatalogError, DataDragon


class SkinSignals(QObject):
    ready = Signal(int, object)
    failed = Signal(int, str)


class SkinWorker(QRunnable):
    def __init__(self, request_id: int, version: str, champion: Champion, cancelled: Event):
        super().__init__()
        self.request_id = request_id
        self.version = version
        self.champion = champion
        self.cancelled = cancelled
        self.signals = SkinSignals()

    def run(self) -> None:
        if self.cancelled.is_set():
            return
        try:
            with DataDragon() as dragon:
                skins = dragon.skins(self.version, self.champion)
            if not self.cancelled.is_set():
                self.signals.ready.emit(self.request_id, skins)
        except CatalogError as error:
            if not self.cancelled.is_set():
                self.signals.failed.emit(self.request_id, str(error))
