"""Skin artwork and status detail page."""

import sqlite3
from threading import Event

from PySide6.QtCore import QSize, QThreadPool, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFormLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.gui.artwork_worker import ArtworkWorker
from app.gui.chroma_swatches import ChromaSwatches, chroma_metadata
from app.gui.status_controls import make_status_combo, style_status
from app.models.catalog import Champion, Skin
from app.models.collection import SkinStatus
from app.storage.collection_store import CollectionStore


class SplashDisplay(QLabel):
    def __init__(self):
        super().__init__("Loading artwork…")
        self.setObjectName("skinSplash")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumHeight(160)
        self.setMinimumWidth(1)
        self.original = QPixmap()

    def set_image(self, image: QPixmap) -> None:
        self.original = image
        self._scale()

    def clear_image(self, message: str) -> None:
        self.original = QPixmap()
        self.setText(message)

    def _scale(self) -> None:
        if not self.original.isNull():
            self.setPixmap(self.original.scaled(
                self.size(), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._scale()

    def sizeHint(self) -> QSize:
        return QSize(640, 360)

    def minimumSizeHint(self) -> QSize:
        return QSize(1, 160)


class SkinDetail(QWidget):
    status_changed = Signal(int)

    def __init__(self, store: CollectionStore, parent=None):
        super().__init__(parent)
        self.store = store
        self.setObjectName("skinDetail")
        self.account_id: str | None = None
        self.champion: Champion | None = None
        self.skin: Skin | None = None
        self.version: str | None = None
        self.read_only = False
        self.request_id = 0
        self.cancelled: Event | None = None

        layout = QVBoxLayout(self)
        self.artwork = SplashDisplay()
        layout.addWidget(self.artwork, 1)
        self.retry = QPushButton("Retry artwork")
        self.retry.clicked.connect(self._load_artwork)
        self.retry.hide()
        layout.addWidget(self.retry, alignment=Qt.AlignmentFlag.AlignHCenter)
        form = QFormLayout()
        # The combo is replaced with the account's status when a skin is opened.
        self.status = make_status_combo(SkinStatus.NOT_OWNED)
        self.status.currentIndexChanged.connect(self._status_changed)
        form.addRow("Status", self.status)
        self.sets = QLabel("—")
        form.addRow("Skin sets", self.sets)
        self.chromas = ChromaSwatches()
        self.chroma_scroll = QScrollArea()
        self.chroma_scroll.setWidgetResizable(True)
        self.chroma_scroll.setWidget(self.chromas)
        self.chroma_scroll.setMaximumHeight(100)
        self.chroma_scroll.setMinimumHeight(44)
        form.addRow("Chromas", self.chroma_scroll)
        layout.addLayout(form)
        self.chroma_metadata = chroma_metadata()
        self.chroma_metadata.ready.connect(self._chromas_ready)

    def open(self, account_id: str, champion: Champion, skin: Skin, read_only: bool = False,
             version: str | None = None) -> None:
        self.account_id = account_id
        self.champion = champion
        self.skin = skin
        self.version = version
        self.read_only = read_only
        sets = self.store.skin_sets.sets_for_skin(skin.id)
        self.sets.setText(", ".join(name for _, name in sets) or "—")
        self.status.setEnabled(not read_only)
        status = self.store.skin_status(account_id, skin.id)
        self.status.blockSignals(True)
        self.status.setCurrentIndex(self.status.findData(status.value))
        self.status.blockSignals(False)
        style_status(self.status, status)
        self.chromas.set_chromas(self.chroma_metadata.get(version, champion.id).get(skin.id, ()))
        self.chroma_metadata.request(version, champion.id)
        self._load_artwork()

    def _chromas_ready(self, version: str, champion_id: int, chromas: dict) -> None:
        if self.version == version and self.champion and self.champion.id == champion_id and self.skin:
            self.chromas.set_chromas(chromas.get(self.skin.id, ()))

    def stop(self) -> None:
        if self.cancelled:
            self.cancelled.set()
        self.request_id += 1

    def _load_artwork(self) -> None:
        if self.champion is None or self.skin is None:
            return
        self.stop()
        self.cancelled = Event()
        self.artwork.clear_image("Loading artwork…")
        self.retry.hide()
        worker = ArtworkWorker(self.request_id, self.champion, self.skin, self.cancelled)
        worker.signals.ready.connect(self._artwork_ready)
        worker.signals.failed.connect(self._artwork_failed)
        QThreadPool.globalInstance().start(worker)

    def _artwork_ready(self, request_id: int, data: bytes) -> None:
        if request_id != self.request_id:
            return
        image = QPixmap()
        if not image.loadFromData(data):
            self._artwork_failed(request_id, "Image could not be decoded.")
            return
        self.artwork.set_image(image)

    def _artwork_failed(self, request_id: int, message: str) -> None:
        if request_id == self.request_id:
            self.artwork.clear_image("Artwork unavailable")
            self.artwork.setToolTip(message)
            self.retry.show()

    def _status_changed(self, index: int) -> None:
        if self.account_id is None or self.skin is None or self.read_only:
            return
        status = SkinStatus(self.status.currentData())
        try:
            self.store.set_skin_status(self.account_id, self.skin.id, status)
        except sqlite3.Error as error:
            previous = self.store.skin_status(self.account_id, self.skin.id)
            self.status.blockSignals(True)
            self.status.setCurrentIndex(self.status.findData(previous.value))
            self.status.blockSignals(False)
            style_status(self.status, previous)
            QMessageBox.warning(self, "Skin status", str(error))
            return
        style_status(self.status, status)
        self.status_changed.emit(self.skin.id)
