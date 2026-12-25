"""Load champions or their skins for the set editor."""

from threading import Event

from PySide6.QtCore import QObject, QRunnable, Signal

from app.models.catalog import Champion, split_skins_and_chromas
from app.services.data_dragon import CatalogError, DataDragon


class SetCatalogSignals(QObject):
    ready = Signal(int, object)
    failed = Signal(int, str)


class SetCatalogWorker(QRunnable):
    def __init__(
        self, request_id: int, cancelled: Event, version: str | None = None,
        champion: Champion | None = None,
    ):
        super().__init__()
        self.request_id = request_id
        self.cancelled = cancelled
        self.version = version
        self.champion = champion
        self.signals = SetCatalogSignals()

    def run(self) -> None:
        if self.cancelled.is_set():
            return
        try:
            with DataDragon() as dragon:
                if self.champion is None:
                    result = dragon.catalog()
                else:
                    skins, _ = split_skins_and_chromas(dragon.skins(self.version, self.champion))
                    result = skins
            if not self.cancelled.is_set():
                self.signals.ready.emit(self.request_id, result)
        except CatalogError as error:
            if not self.cancelled.is_set():
                self.signals.failed.emit(self.request_id, str(error))
