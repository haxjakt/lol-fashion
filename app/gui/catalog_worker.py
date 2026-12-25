"""Load catalog data and icons outside the GUI thread."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Event

from PySide6.QtCore import QObject, QRunnable, Signal

from app.services.data_dragon import CatalogError, DataDragon


class CatalogSignals(QObject):
    catalog_ready = Signal(str, object, bool)
    icon_ready = Signal(int, bytes)
    failed = Signal(str)
    finished = Signal(int)


class CatalogWorker(QRunnable):
    def __init__(self, refresh: bool, cancelled: Event):
        super().__init__()
        self.refresh = refresh
        self.cancelled = cancelled
        self.signals = CatalogSignals()

    def run(self) -> None:
        failures = 0
        try:
            with DataDragon() as dragon:
                version, champions = dragon.catalog(refresh=self.refresh)
                if self.cancelled.is_set():
                    return
                self.signals.catalog_ready.emit(version, champions, dragon.last_refresh_failed)

                def fetch_icon(champion):
                    if self.cancelled.is_set():
                        return None
                    return dragon.champion_icon(version, champion)

                with ThreadPoolExecutor(max_workers=8) as executor:
                    futures = {
                        executor.submit(fetch_icon, champion): champion.id
                        for champion in champions
                    }
                    for future in as_completed(futures):
                        if self.cancelled.is_set():
                            for pending in futures:
                                pending.cancel()
                            break
                        try:
                            image = future.result()
                            if image is not None:
                                self.signals.icon_ready.emit(futures[future], image)
                        except CatalogError:
                            failures += 1
        except CatalogError as error:
            if not self.cancelled.is_set():
                self.signals.failed.emit(str(error))
        finally:
            if not self.cancelled.is_set():
                self.signals.finished.emit(failures)
