"""Refresh CommunityDragon set definitions outside the GUI thread."""

from PySide6.QtCore import QObject, QRunnable, Signal

from app.services.data_dragon import CatalogError, DataDragon
from app.services.official_skin_sets import OfficialSetError, fetch_official_sets


class OfficialSetSignals(QObject):
    ready = Signal(str, object)
    unchanged = Signal()
    failed = Signal(str)


class OfficialSetsWorker(QRunnable):
    def __init__(self, last_version: str | None, force: bool, signals: OfficialSetSignals):
        super().__init__()
        self.last_version, self.force, self.signals = last_version, force, signals

    def run(self):
        try:
            with DataDragon() as dragon:
                version, champions = dragon.catalog(refresh=self.force)
            if version == self.last_version and not self.force:
                self.signals.unchanged.emit()
                return
            definitions = fetch_official_sets(version, champions, refresh=self.force)
            self.signals.ready.emit(version, definitions)
        except (CatalogError, OfficialSetError, ValueError, OSError) as error:
            self.signals.failed.emit(str(error))
