"""Responsive, searchable champion cards for one selected account."""

from threading import Event

from PySide6.QtCore import QEvent, QThreadPool, QTimer, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.gui.catalog_worker import CatalogWorker
from app.models.catalog import Champion


class ChampionCard(QFrame):
    activated = Signal(object)

    def __init__(self, champion: Champion):
        super().__init__()
        self.champion = champion
        self.setObjectName("championCard")
        self.setFixedSize(130, 126)
        self.setAccessibleName(champion.name)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        self.icon = QLabel("—")
        self.icon.setObjectName("championIcon")
        self.icon.setFixedSize(72, 72)
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addWidget(self.icon, alignment=Qt.AlignmentFlag.AlignHCenter)
        name = QLabel(champion.name)
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name.setWordWrap(True)
        name.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addWidget(name, 1)
        self._update_state(False)

    def _update_state(self, owned: bool) -> None:
        state = "owned" if owned else "unowned"
        if self.property("collectionState") != state:
            self.setProperty("collectionState", state)
            self.style().unpolish(self)
            self.style().polish(self)
            self.update()
        description = "Owned" if owned else "Not owned"
        self.setToolTip(f"{self.champion.name} · {description}")
        self.setAccessibleDescription(description)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.activated.emit(self.champion)
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activated.emit(self.champion)
            event.accept()
            return
        super().keyPressEvent(event)

    def set_owned(self, owned: bool) -> None:
        self._update_state(owned)

    def set_icon(self, data: bytes) -> None:
        pixmap = QPixmap()
        if pixmap.loadFromData(data):
            self.icon.setPixmap(pixmap.scaled(
                self.icon.size(), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ))


class ChampionGallery(QWidget):
    champion_selected = Signal(object)
    catalog_loaded = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("championGallery")
        self.cards: dict[int, ChampionCard] = {}
        self.owned_ids: set[int] = set()
        self.version: str | None = None
        self.loading = False
        self._load_error = False
        self._stale_catalog = False
        self.cancelled: Event | None = None
        self._columns = 0
        self._layout_signature = None
        self._reflow_timer = QTimer(self)
        self._reflow_timer.setSingleShot(True)
        self._reflow_timer.timeout.connect(self._reflow)

        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setObjectName("championSearch")
        self.search.setPlaceholderText("Search champions")
        self.search.textChanged.connect(self._reflow)
        controls.addWidget(self.search, 1)
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(lambda: self.load(refresh=True))
        controls.addWidget(self.refresh_button)
        layout.addLayout(controls)
        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setObjectName("championScroll")
        self.scroll.installEventFilter(self)
        self.grid_widget = QWidget()
        self.grid = QGridLayout(self.grid_widget)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.grid.setSpacing(10)
        self.scroll.setWidget(self.grid_widget)
        layout.addWidget(self.scroll, 1)

    def load(self, refresh: bool = False) -> None:
        if self.loading or (self.version is not None and not refresh):
            return
        self.loading = True
        self._load_error = False
        self.refresh_button.setEnabled(False)
        self.message.setText("Loading champion catalog…")
        self.cancelled = Event()
        worker = CatalogWorker(refresh, self.cancelled)
        worker.signals.catalog_ready.connect(self._catalog_ready)
        worker.signals.icon_ready.connect(self._icon_ready)
        worker.signals.failed.connect(self._failed)
        worker.signals.finished.connect(self._finished)
        QThreadPool.globalInstance().start(worker)

    def stop(self) -> None:
        if self.cancelled:
            self.cancelled.set()

    def set_owned_ids(self, owned_ids: set[int]) -> None:
        self.owned_ids = owned_ids
        for champion_id, card in self.cards.items():
            card.set_owned(champion_id in owned_ids)

    def _catalog_ready(
        self, version: str, champions: list[Champion], cached_after_failure: bool
    ) -> None:
        for card in self.cards.values():
            self.grid.removeWidget(card)
            card.hide()
            card.deleteLater()
        self.cards.clear()
        self._layout_signature = None
        self.version = version
        self.catalog_loaded.emit(version)
        self._stale_catalog = cached_after_failure
        for champion in sorted(champions, key=lambda item: item.name.casefold()):
            card = ChampionCard(champion)
            card.set_owned(champion.id in self.owned_ids)
            card.activated.connect(self.champion_selected)
            self.cards[champion.id] = card
        self._reflow()

    def _icon_ready(self, champion_id: int, data: bytes) -> None:
        if champion_id in self.cards:
            self.cards[champion_id].set_icon(data)

    def _failed(self, message: str) -> None:
        self._load_error = True
        self.message.setText(f"Could not load champions. Try Refresh. {message}")

    def _finished(self, failures: int) -> None:
        self.loading = False
        self.refresh_button.setEnabled(True)
        if self.version is not None and not self._load_error:
            suffix = f" · {failures} icons unavailable" if failures else ""
            query = self.search.text().strip().casefold()
            count = sum(query in card.champion.name.casefold() for card in self.cards.values())
            self.message.setText(self._catalog_message(count) + suffix)

    def _catalog_message(self, count: int) -> str:
        message = (
            f"{count} of {len(self.cards)} champions"
            if self.search.text().strip() else f"{len(self.cards)} champions"
        )
        message += f" · Patch {self.version}"
        if self._stale_catalog:
            message += " · Refresh failed, showing cached catalog"
        return message

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reflow_timer.start(0)

    def eventFilter(self, watched, event) -> bool:
        if watched is self.scroll and event.type() == QEvent.Type.Resize:
            self._reflow_timer.start(0)
        return super().eventFilter(watched, event)

    def _reflow(self) -> None:
        if not hasattr(self, "scroll"):
            return
        # Reserve scrollbar space even before it appears, so loading or
        # refreshing the grid cannot change the number of columns.
        margins = self.grid.contentsMargins()
        available = (
            self.scroll.width()
            - 2 * self.scroll.frameWidth()
            - self.scroll.verticalScrollBar().sizeHint().width()
            - margins.left()
            - margins.right()
        )
        columns = max(1, (available + self.grid.spacing()) // (130 + self.grid.spacing()))
        query = self.search.text().strip().casefold()
        signature = (columns, query)
        if signature == self._layout_signature:
            return
        self._layout_signature = signature
        for card in self.cards.values():
            self.grid.removeWidget(card)
            card.hide()
        index = 0
        for card in self.cards.values():
            if query not in card.champion.name.casefold():
                continue
            self.grid.addWidget(card, index // columns, index % columns)
            card.show()
            index += 1
        self._columns = columns
        if self.version is not None and not self._load_error:
            self.message.setText(self._catalog_message(index))
