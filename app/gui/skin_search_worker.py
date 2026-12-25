"""Build a searchable index of champion skin names in the background."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Event

from PySide6.QtCore import QObject, QRunnable, Signal

from app.models.catalog import Champion, split_skins_and_chromas
from app.services.data_dragon import CatalogError, DataDragon


class SkinSearchSignals(QObject):
    batch = Signal(object)
    finished = Signal(int)


class SkinSearchWorker(QRunnable):
    def __init__(self, version: str, champions: list[Champion], cancelled: Event):
        super().__init__()
        self.version = version
        self.champions = champions
        self.cancelled = cancelled
        self.signals = SkinSearchSignals()

    def run(self) -> None:
        failures = 0
        batch = []
        try:
            with DataDragon() as dragon:
                def load(champion):
                    if self.cancelled.is_set():
                        return []
                    skins, _ = split_skins_and_chromas(dragon.skins(self.version, champion))
                    return skins

                with ThreadPoolExecutor(max_workers=8) as executor:
                    futures = {executor.submit(load, champion): champion.id for champion in self.champions}
                    for future in as_completed(futures):
                        if self.cancelled.is_set():
                            for pending in futures:
                                pending.cancel()
                            break
                        try:
                            batch.append((futures[future], future.result()))
                        except CatalogError:
                            failures += 1
                        if len(batch) >= 16:
                            self.signals.batch.emit(batch)
                            batch = []
                if batch and not self.cancelled.is_set():
                    self.signals.batch.emit(batch)
        finally:
            if not self.cancelled.is_set():
                self.signals.finished.emit(failures)
