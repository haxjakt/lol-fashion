"""Account selection and main-window match results."""

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHeaderView, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from app.models.catalog import Champion
from app.models.collection import SkinStatus
from app.models.matching import SetKind
from app.services.data_dragon import CatalogError, DataDragon
from app.services.match_session import match_rows
from app.services.matching_engine import has_craftable, is_complete


class FriendMatchDialog(QDialog):
    def __init__(self, friends, reference, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Select friends to match")
        self.resize(360, 320)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"Reference: {reference.display_name}"))
        layout.addWidget(QLabel("Select 1–4 friend accounts."))
        self.accounts = QListWidget()
        for friend_name, account in friends:
            item = QListWidgetItem(f"{account.display_name} · {friend_name}")
            item.setData(Qt.ItemDataRole.UserRole, account.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.accounts.addItem(item)
        layout.addWidget(self.accounts)
        self.count_label = QLabel()
        layout.addWidget(self.count_label)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.accounts.itemChanged.connect(self._update)
        self._update()

    def selected_ids(self):
        return [self.accounts.item(i).data(Qt.ItemDataRole.UserRole)
                for i in range(self.accounts.count())
                if self.accounts.item(i).checkState() == Qt.CheckState.Checked]

    def _update(self, *args):
        count = len(self.selected_ids())
        self.accounts.blockSignals(True)
        for i in range(self.accounts.count()):
            item = self.accounts.item(i)
            flags = item.flags()
            enabled = count < 4 or item.checkState() == Qt.CheckState.Checked
            item.setFlags(flags | Qt.ItemFlag.ItemIsEnabled if enabled else flags & ~Qt.ItemFlag.ItemIsEnabled)
        self.accounts.blockSignals(False)
        self.count_label.setText(f"{count}/4 selected")
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(1 <= count <= 4)


class _Signals(QObject):
    matches = Signal(int, object)
    failed = Signal(int, str)
    portrait = Signal(int, int, object)


class _MatchWorker(QRunnable):
    def __init__(self, generation, session, signals):
        super().__init__()
        self.generation, self.session, self.signals = generation, session, signals

    def run(self):
        try:
            self.signals.matches.emit(self.generation, match_rows(self.session))
        except ValueError as error:
            self.signals.failed.emit(self.generation, str(error))


class _PortraitWorker(QRunnable):
    def __init__(self, generation, version, member, signals):
        super().__init__()
        self.generation, self.version, self.member, self.signals = generation, version, member, signals

    def run(self):
        content = None
        try:
            with DataDragon() as dragon:
                version = self.version or dragon.catalog()[0]
                champion = Champion(self.member.champion_id, self.member.champion_key,
                                    self.member.champion_name, "")
                skin = next((s for s in dragon.skins(version, champion) if s.id == self.member.skin_id), None)
                if skin:
                    content = dragon.skin_loading(version, champion, skin)
        except CatalogError:
            pass
        self.signals.portrait.emit(self.generation, self.member.skin_id, content)


class MatchResultsPage(QWidget):
    back_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.generation = 0
        self.session = None
        self._portrait_labels = {}
        self.signals = _Signals(self)
        self.signals.matches.connect(self._show_matches)
        self.signals.failed.connect(self._failed)
        self.signals.portrait.connect(self._portrait_ready)
        layout = QVBoxLayout(self)
        actions = QHBoxLayout()
        back = QPushButton("Back to collection")
        back.clicked.connect(self.back_requested)
        actions.addWidget(back)
        actions.addStretch()
        layout.addLayout(actions)
        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.table = QTableWidget()
        self.table.setObjectName("matchResultsTable")
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table, 1)

    def stop(self):
        self.generation += 1

    def open(self, session, version=None):
        self.stop()
        self.session, self.version = session, version
        self._portrait_labels = {}
        self.table.setRowCount(0)
        self.table.setColumnCount(0)
        self.message.setText("Finding matches…")
        QThreadPool.globalInstance().start(_MatchWorker(self.generation, session, self.signals))

    def _failed(self, generation, error):
        if generation == self.generation:
            self.message.setText(f"Could not find matches. {error}")

    def _show_matches(self, generation, rows):
        if generation != self.generation or self.session is None:
            return
        accounts = [self.session.reference.account, *(f.account for f in self.session.friends)]
        ids = [a.id for a in accounts]
        sets = {s.key: s.name + (" (Official)" if s.kind == SetKind.OFFICIAL else "")
                for s in self.session.sets}
        self.table.setColumnCount(len(accounts) + 1)
        self.table.setHorizontalHeaderLabels(["Skin set", *(a.display_name for a in accounts)])
        self.table.setRowCount(len(rows))
        self.message.setText(f"{len(rows)} matches" if rows else
                             "No shared skin sets found for these accounts.")
        for row, result in enumerate(rows):
            names = ", ".join(sets[key] for key in result.set_keys)
            completeness = "Complete" if is_complete(result.skins, ids) else "Partial"
            label = QTableWidgetItem(f"{names}\n{completeness}")
            label.setToolTip(names)
            self.table.setItem(row, 0, label)
            self.table.setRowHeight(row, 170)
            for column, account_id in enumerate(ids, 1):
                skin = result.skins.get(account_id)
                if skin is None:
                    self.table.setItem(row, column, QTableWidgetItem("—"))
                    continue
                member = self.session.members.get(skin.skin_id)
                cell = QWidget()
                layout = QVBoxLayout(cell)
                layout.setContentsMargins(3, 3, 3, 3)
                layout.setSpacing(2)
                portrait = QLabel("—")
                portrait.setAlignment(Qt.AlignmentFlag.AlignCenter)
                portrait.setFixedSize(72, 112)
                layout.addWidget(portrait, alignment=Qt.AlignmentFlag.AlignHCenter)
                name = QLabel(member.skin_name if member else str(skin.skin_id))
                name.setWordWrap(True)
                name.setAlignment(Qt.AlignmentFlag.AlignCenter)
                layout.addWidget(name)
                status = QLabel("Craftable" if skin.status == SkinStatus.CRAFTABLE else "Owned")
                status.setAlignment(Qt.AlignmentFlag.AlignCenter)
                layout.addWidget(status)
                self.table.setCellWidget(row, column, cell)
                self._portrait_labels.setdefault(skin.skin_id, []).append(portrait)
        for skin_id in self._portrait_labels:
            member = self.session.members.get(skin_id)
            if member:
                QThreadPool.globalInstance().start(
                    _PortraitWorker(generation, self.version, member, self.signals)
                )

    def _portrait_ready(self, generation, skin_id, content):
        if generation != self.generation or not content:
            return
        pixmap = QPixmap()
        if pixmap.loadFromData(content):
            pixmap = pixmap.scaled(QSize(72, 112), Qt.AspectRatioMode.KeepAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation)
            for label in self._portrait_labels.get(skin_id, []):
                label.setPixmap(pixmap)
