"""Choose a champion and one of its skins for a custom set."""

from threading import Event

from PySide6.QtCore import QThreadPool, QTimer, Qt
from PySide6.QtWidgets import (
    QComboBox, QCompleter, QDialog, QDialogButtonBox, QFormLayout, QLabel,
    QLineEdit, QPushButton, QVBoxLayout,
)

from app.gui.set_catalog_worker import SetCatalogWorker
from app.gui.skin_search_worker import SkinSearchWorker
from app.models.catalog import Champion, Skin, skin_display_name
from app.models.skin_sets import SetMember


class SetMemberDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add Champion to Set")
        self.setMinimumWidth(440)
        self.request_id = 0
        self.cancelled: Event | None = None
        self.index_cancelled: Event | None = None
        self.index_started = False
        self.skin_index: dict[int, list[Skin]] = {}
        self.version: str | None = None
        self.champions: list[Champion] = []
        self.member: SetMember | None = None
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search champion or skin names")
        self.champion = self._completion_combo()
        self.skin = self._completion_combo()
        form.addRow("Search", self.search)
        form.addRow("Champion", self.champion)
        form.addRow("Skin", self.skin)
        layout.addLayout(form)
        self.message = QLabel("Loading champions…")
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.search_status = QLabel()
        self.search_status.setWordWrap(True)
        layout.addWidget(self.search_status)
        self.retry = QPushButton("Retry")
        self.retry.hide()
        self.retry.clicked.connect(self._retry)
        layout.addWidget(self.retry)
        self.retry_index = QPushButton("Retry skin search")
        self.retry_index.hide()
        self.retry_index.clicked.connect(self._start_index)
        layout.addWidget(self.retry_index)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)
        self.buttons.accepted.connect(self._accept_member)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.timeout.connect(self._apply_search)
        self.champion.currentIndexChanged.connect(self._champion_changed)
        self.skin.currentIndexChanged.connect(self._selection_changed)
        self.champion.editTextChanged.connect(self._selection_changed)
        self.skin.editTextChanged.connect(self._selection_changed)
        self.search.textChanged.connect(lambda: self._search_timer.start(180))
        self.resize(540, self.sizeHint().height())
        self._start()

    @staticmethod
    def _completion_combo() -> QComboBox:
        combo = QComboBox()
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        completer = QCompleter(combo.model(), combo)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        combo.setCompleter(completer)
        completer.activated[str].connect(
            lambda text: combo.setCurrentIndex(combo.findText(text))
        )
        return combo

    @staticmethod
    def _valid_choice(combo: QComboBox) -> bool:
        return combo.currentIndex() >= 0 and combo.currentText() == combo.itemText(combo.currentIndex())

    def _start(self, champion: Champion | None = None) -> None:
        if self.cancelled:
            self.cancelled.set()
        self.request_id += 1
        self.cancelled = Event()
        worker = SetCatalogWorker(self.request_id, self.cancelled, self.version, champion)
        worker.signals.ready.connect(self._ready)
        worker.signals.failed.connect(self._failed)
        QThreadPool.globalInstance().start(worker)

    def _ready(self, request_id: int, result) -> None:
        if request_id != self.request_id:
            return
        self.retry.hide()
        if self.version is None:
            self.version, champions = result
            self.champions = sorted(champions, key=lambda champion: champion.name.casefold())
            self._apply_search()
            if not self.champions:
                self.message.setText("No champions available.")
            return
        champion = self.champion.currentData()
        if champion is not None:
            self.skin_index[champion.id] = result
            self._show_skins(champion, result)

    def _show_skins(self, champion: Champion, skins: list[Skin]) -> None:
        self.skin.blockSignals(True)
        self.skin.clear()
        for skin in skins:
            self.skin.addItem(skin_display_name(champion, skin), skin)
        self.skin.blockSignals(False)
        self.message.setText("" if skins else "No skins available.")
        self._select_matching_skin()
        self._selection_changed()

    def _champion_changed(self, index: int) -> None:
        champion = self.champion.currentData()
        self.skin.clear()
        if champion is None:
            if self.cancelled:
                self.cancelled.set()
            self.request_id += 1
            self._selection_changed()
            return
        if champion.id in self.skin_index:
            if self.cancelled:
                self.cancelled.set()
            self.request_id += 1
            self._show_skins(champion, self.skin_index[champion.id])
        else:
            self.message.setText("Loading skins…")
            self.retry.hide()
            self._start(champion)
        self._selection_changed()

    def _apply_search(self) -> None:
        if self.version is None:
            return
        query = self.search.text().strip().casefold()
        current = self.champion.currentData()
        matches = [
            champion for champion in self.champions
            if not query or query in champion.name.casefold() or any(
                query in skin_display_name(champion, skin).casefold()
                for skin in self.skin_index.get(champion.id, [])
            )
        ]
        old_ids = [self.champion.itemData(i).id for i in range(self.champion.count())]
        new_ids = [champion.id for champion in matches]
        if old_ids != new_ids:
            self.champion.blockSignals(True)
            self.champion.clear()
            for champion in matches:
                self.champion.addItem(champion.name, champion)
            if current and current.id in new_ids:
                self.champion.setCurrentIndex(new_ids.index(current.id))
            self.champion.blockSignals(False)
            selected = self.champion.currentData()
            if selected != current:
                if selected:
                    self._champion_changed(self.champion.currentIndex())
                else:
                    if self.cancelled:
                        self.cancelled.set()
                    self.request_id += 1
                    self.skin.clear()
                    self.message.setText("No matching champions or skins.")
        self._select_matching_skin()
        self._selection_changed()
        if len(query) >= 2 and not self.index_started:
            self._start_index()

    def _select_matching_skin(self) -> None:
        query = self.search.text().strip().casefold()
        champion = self.champion.currentData()
        if not query or champion is None or query in champion.name.casefold():
            return
        for index in range(self.skin.count()):
            if query in self.skin.itemText(index).casefold():
                self.skin.setCurrentIndex(index)
                return

    def _start_index(self) -> None:
        if self.version is None:
            return
        if self.index_cancelled:
            self.index_cancelled.set()
        self.index_started = True
        self.index_cancelled = Event()
        remaining = [c for c in self.champions if c.id not in self.skin_index]
        self.retry_index.hide()
        self.search_status.setText("Searching skin names…")
        worker = SkinSearchWorker(self.version, remaining, self.index_cancelled)
        worker.signals.batch.connect(self._index_batch)
        worker.signals.finished.connect(self._index_finished)
        QThreadPool.globalInstance().start(worker)

    def _index_batch(self, batch) -> None:
        self.skin_index.update(batch)
        if self.search.text().strip():
            self._search_timer.start(100)

    def _index_finished(self, failures: int) -> None:
        if failures:
            self.search_status.setText(f"{failures} champions could not be searched.")
            self.retry_index.show()
        else:
            self.search_status.setText("Skin-name search ready.")
        self._search_timer.start(0)

    def _selection_changed(self, *args) -> None:
        valid = self._valid_choice(self.champion) and self._valid_choice(self.skin)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(valid)

    def _failed(self, request_id: int, message: str) -> None:
        if request_id == self.request_id:
            self.message.setText(f"Could not load catalog data. {message}")
            self.retry.show()

    def _retry(self) -> None:
        self.retry.hide()
        if self.version is None:
            self._start()
        else:
            self._champion_changed(self.champion.currentIndex())

    def _accept_member(self) -> None:
        champion = self.champion.currentData()
        skin = self.skin.currentData()
        if champion is None or skin is None or not (
            self._valid_choice(self.champion) and self._valid_choice(self.skin)
        ):
            return
        self.member = SetMember(
            champion.id, champion.key, champion.name, skin.id, skin_display_name(champion, skin)
        )
        self.accept()

    def done(self, result: int) -> None:
        if self.cancelled:
            self.cancelled.set()
        if self.index_cancelled:
            self.index_cancelled.set()
        self._search_timer.stop()
        self.request_id += 1
        super().done(result)
