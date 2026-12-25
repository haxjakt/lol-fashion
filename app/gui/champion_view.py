"""Champion ownership and the editable skin status table."""

import sqlite3
from threading import Event

from PySide6.QtCore import QThreadPool, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.gui.skin_worker import SkinWorker
from app.gui.chroma_swatches import SkinNameDelegate, chroma_metadata
from app.gui.skin_thumbnail import configure_thumbnail_column, skin_thumbnails, thumbnail_item
from app.gui.status_controls import make_status_combo, style_status
from app.models.catalog import Champion, Skin, skin_display_name, split_skins_and_chromas
from app.models.collection import SkinStatus
from app.models.skin_sets import SetSource
from app.storage.collection_store import CollectionStore

class ChampionView(QWidget):
    ownership_changed = Signal()
    skin_selected = Signal(object)

    def __init__(self, store: CollectionStore, parent=None):
        super().__init__(parent)
        self.store = store
        self.setObjectName("championView")
        self.account_id: str | None = None
        self.champion: Champion | None = None
        self.version: str | None = None
        self.read_only = False
        self.request_id = 0
        self.cancelled: Event | None = None
        self.classic_skin_id: int | None = None
        self.status_widgets: dict[int, QComboBox] = {}
        self.visible_skins: list[Skin] = []

        layout = QVBoxLayout(self)
        self.owned = QCheckBox("Champion owned")
        self.owned.setObjectName("championOwned")
        self.owned.toggled.connect(self._set_champion_owned)
        layout.addWidget(self.owned)
        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.retry = QPushButton("Retry")
        self.retry.clicked.connect(self._load)
        self.retry.hide()
        layout.addWidget(self.retry)

        self.thumbnails = skin_thumbnails()
        self.thumbnails.changed.connect(self._thumbnail_changed)
        self.chroma_metadata = chroma_metadata()
        self.chroma_metadata.ready.connect(self._chromas_ready)
        self.table = QTableWidget(0, 4)
        self.table.setObjectName("skinTable")
        self.table.setHorizontalHeaderLabels(
            ["Skin Name", "Status", "Skin Sets", ""]
        )
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        configure_thumbnail_column(self.table, 3)
        header.moveSection(header.visualIndex(3), 0)
        self.name_delegate = SkinNameDelegate(self.table)
        self.table.setItemDelegateForColumn(0, self.name_delegate)
        self.table.setColumnWidth(1, 145)
        self.table.setColumnWidth(2, 110)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.cellClicked.connect(self._skin_clicked)
        layout.addWidget(self.table, 1)

    def open(self, account_id: str, version: str, champion: Champion, read_only: bool = False) -> None:
        self.stop()
        self.account_id = account_id
        self.version = version
        self.champion = champion
        self.read_only = read_only
        self.owned.blockSignals(True)
        self.owned.setChecked(self.store.champion_owned(account_id, champion.id))
        self.owned.blockSignals(False)
        self._load()

    def stop(self) -> None:
        if self.cancelled:
            self.cancelled.set()
        self.request_id += 1

    def _load(self) -> None:
        if self.champion is None or self.version is None:
            return
        self.stop()
        self.cancelled = Event()
        self.classic_skin_id = None
        self.status_widgets.clear()
        self.visible_skins.clear()
        self.owned.setEnabled(False)
        self.table.setRowCount(0)
        self.message.setText("Loading skins…")
        self.retry.hide()
        worker = SkinWorker(self.request_id, self.version, self.champion, self.cancelled)
        worker.signals.ready.connect(self._skins_ready)
        worker.signals.failed.connect(self._failed)
        QThreadPool.globalInstance().start(worker)

    def _skins_ready(self, request_id: int, skins: list[Skin]) -> None:
        if request_id != self.request_id or self.account_id is None:
            return
        visible, _ = split_skins_and_chromas(skins)
        self.visible_skins = visible
        self.name_delegate.set_chromas(
            self.chroma_metadata.get(self.version, self.champion.id) if self.champion else {}
        )
        self.classic_skin_id = next((skin.id for skin in visible if skin.num == 0), None)
        self.owned.setEnabled(self.classic_skin_id is not None and not self.read_only)
        self.table.setRowCount(len(visible))
        for row, skin in enumerate(visible):
            self.table.setItem(row, 3, thumbnail_item(self.thumbnails, self.version, skin.id))
            self.table.setRowHeight(row, max(self.table.rowHeight(row), 56))
            name = skin_display_name(self.champion, skin)
            name_item = QTableWidgetItem(name)
            name_item.setData(Qt.ItemDataRole.UserRole, skin.id)
            name_item.setToolTip(name)
            font = QFont(name_item.font())
            font.setUnderline(True)
            name_item.setFont(font)
            self.table.setItem(row, 0, name_item)
            status = self.store.skin_status(self.account_id, skin.id)
            combo = make_status_combo(status)
            combo.setEnabled(not self.read_only)
            combo.currentIndexChanged.connect(
                lambda index, widget=combo, skin_id=skin.id: self._set_skin_status(widget, skin_id)
            )
            self.table.setCellWidget(row, 1, combo)
            self.status_widgets[skin.id] = combo
            sets = self.store.skin_sets.set_sources_for_skin(skin.id)
            if sets:
                container = QWidget()
                labels = QVBoxLayout(container)
                labels.setContentsMargins(3, 3, 3, 3)
                labels.setSpacing(3)
                for _, set_name, source in sets:
                    label = QLabel(set_name)
                    label.setObjectName("customSetLabel")
                    label.setToolTip("CommunityDragon skin set" if source == SetSource.COMMUNITY_DRAGON
                                     else "Custom skin set")
                    labels.addWidget(label, alignment=Qt.AlignmentFlag.AlignLeft)
                self.table.setCellWidget(row, 2, container)
                self.table.setRowHeight(row, max(56, 25 * len(sets) + 6))
            else:
                self.table.setItem(row, 2, QTableWidgetItem("—"))
        self.message.setText(f"{len(visible)} skins")
        if self.champion:
            self.thumbnails.request(self.version, self.champion.id, [s.id for s in visible])
            self.chroma_metadata.request(self.version, self.champion.id)

    def _chromas_ready(self, version: str, champion_id: int, chromas: dict) -> None:
        if self.version == version and self.champion and self.champion.id == champion_id:
            self.name_delegate.set_chromas(chromas)

    def _thumbnail_changed(self, version: str, skin_id: int) -> None:
        if version != self.version:
            return
        for row, skin in enumerate(self.visible_skins):
            if skin.id == skin_id:
                item = self.table.item(row, 3)
                if item:
                    item.setIcon(self.thumbnails.icon(version, skin_id))
                break

    def _failed(self, request_id: int, message: str) -> None:
        if request_id == self.request_id:
            self.message.setText(f"Could not load skins. {message}")
            self.retry.show()

    def _skin_clicked(self, row: int, column: int) -> None:
        if column == 0 and 0 <= row < len(self.visible_skins):
            self.skin_selected.emit(self.visible_skins[row])

    def refresh_skin_status(self, skin_id: int) -> None:
        combo = self.status_widgets.get(skin_id)
        if combo is None or self.account_id is None:
            return
        status = self.store.skin_status(self.account_id, skin_id)
        combo.blockSignals(True)
        combo.setCurrentIndex(combo.findData(status.value))
        combo.blockSignals(False)
        style_status(combo, status)

    def _set_skin_status(self, combo: QComboBox, skin_id: int) -> None:
        if self.account_id is None or self.read_only:
            return
        status = SkinStatus(combo.currentData())
        try:
            self.store.set_skin_status(self.account_id, skin_id, status)
        except sqlite3.Error as error:
            combo.blockSignals(True)
            previous = self.store.skin_status(self.account_id, skin_id)
            combo.setCurrentIndex(combo.findData(previous.value))
            combo.blockSignals(False)
            style_status(combo, previous)
            QMessageBox.warning(self, "Skin status", str(error))
            return
        style_status(combo, status)

    def _set_champion_owned(self, owned: bool) -> None:
        if self.read_only or self.account_id is None or self.champion is None or self.classic_skin_id is None:
            return
        try:
            self.store.set_champion_with_classic(
                self.account_id, self.champion.id, self.classic_skin_id, owned
            )
        except sqlite3.Error as error:
            self.owned.blockSignals(True)
            self.owned.setChecked(self.store.champion_owned(self.account_id, self.champion.id))
            self.owned.blockSignals(False)
            QMessageBox.warning(self, "Champion ownership", str(error))
            return
        self.refresh_skin_status(self.classic_skin_id)
        self.ownership_changed.emit()
