"""Manage custom skin sets in the main window."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout, QHeaderView, QMessageBox, QPushButton, QStackedWidget,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QInputDialog, QDialog, QLabel,
)

from app.gui.account_selection_dialog import AccountSelectionDialog
from app.gui.set_member_dialog import SetMemberDialog
from app.gui.skin_thumbnail import configure_thumbnail_column, skin_thumbnails, thumbnail_item
from app.models.skin_sets import SetSource
from app.storage.skin_set_store import SkinSetStore


class SkinSetAdmin(QWidget):
    exit_requested = Signal()
    title_changed = Signal(str)
    refresh_official_requested = Signal()

    def __init__(self, store: SkinSetStore, parent=None):
        super().__init__(parent)
        self.store = store
        self.setObjectName("skinSetAdmin")
        self.set_id: str | None = None
        self.version: str | None = "latest"
        self.thumbnails = skin_thumbnails()
        self.thumbnails.changed.connect(self._thumbnail_changed)
        self.pages = QStackedWidget()
        layout = QVBoxLayout(self)
        layout.addWidget(self.pages)

        list_page = QWidget()
        list_layout = QVBoxLayout(list_page)
        list_actions = QHBoxLayout()
        create = QPushButton("Create Set")
        create.clicked.connect(self.create_set)
        list_actions.addWidget(create)
        self.refresh_official = QPushButton("Refresh CommunityDragon")
        self.refresh_official.clicked.connect(self.refresh_official_requested)
        list_actions.addWidget(self.refresh_official)
        list_actions.addStretch()
        back = QPushButton("Back to collection")
        back.clicked.connect(self.exit_requested)
        list_actions.addWidget(back)
        list_layout.addLayout(list_actions)
        self.sync_message = QLabel()
        self.sync_message.setWordWrap(True)
        list_layout.addWidget(self.sync_message)
        self.sets_table = QTableWidget(0, 3)
        self.sets_table.setObjectName("skinSetsTable")
        self.sets_table.setHorizontalHeaderLabels(["Skin set", "Skins", "Source"])
        self.sets_table.verticalHeader().hide()
        self.sets_table.horizontalHeader().setStretchLastSection(True)
        self.sets_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.sets_table.cellClicked.connect(self._open_row)
        list_layout.addWidget(self.sets_table)
        self.pages.addWidget(list_page)

        editor = QWidget()
        editor_layout = QVBoxLayout(editor)
        actions = QHBoxLayout()
        self.delete_button = QPushButton("Delete Set")
        self.delete_button.setObjectName("deleteSetButton")
        self.delete_button.clicked.connect(self.delete_set)
        actions.addWidget(self.delete_button)
        rename = self.rename_button = QPushButton("Rename Set")
        rename.clicked.connect(self.rename_set)
        actions.addWidget(rename)
        add = self.add_button = QPushButton("Add Champion")
        add.clicked.connect(self.add_member)
        actions.addWidget(add)
        self.import_button = QPushButton("Import Set")
        self.import_button.clicked.connect(self.import_sets)
        actions.addWidget(self.import_button)
        remove = self.remove_button = QPushButton("Remove Selected")
        remove.clicked.connect(self.remove_member)
        actions.addWidget(remove)
        actions.addStretch()
        back_to_sets = QPushButton("Back to sets")
        back_to_sets.clicked.connect(self.show_sets)
        actions.addWidget(back_to_sets)
        editor_layout.addLayout(actions)
        self.members_table = QTableWidget(0, 3)
        self.members_table.setObjectName("skinSetMembersTable")
        self.members_table.setHorizontalHeaderLabels(["Champion", "Skin", ""])
        self.members_table.verticalHeader().hide()
        self.members_table.horizontalHeader().setStretchLastSection(False)
        self.members_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        configure_thumbnail_column(self.members_table, 2)
        self.members_table.horizontalHeader().moveSection(2, 0)
        self.members_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.members_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        editor_layout.addWidget(self.members_table)
        self.pages.addWidget(editor)

    def show_sets(self) -> None:
        self.set_id = None
        sets = self.store.list_sets()
        self.sets_table.setRowCount(len(sets))
        for row, skin_set in enumerate(sets):
            item = QTableWidgetItem(skin_set.name)
            item.setData(Qt.ItemDataRole.UserRole, skin_set.id)
            self.sets_table.setItem(row, 0, item)
            self.sets_table.setItem(row, 1, QTableWidgetItem(str(len(skin_set.members))))
            self.sets_table.setItem(row, 2, QTableWidgetItem(
                "CommunityDragon" if skin_set.source == SetSource.COMMUNITY_DRAGON else "Custom"
            ))
        self.pages.setCurrentIndex(0)
        self.title_changed.emit("Skin Sets")

    def create_set(self) -> None:
        name, accepted = QInputDialog.getText(self, "Create Set", "Skin set name")
        if not accepted:
            return
        try:
            skin_set = self.store.create_set(name)
        except ValueError as error:
            QMessageBox.warning(self, "Create Set", str(error))
            return
        self.open_set(skin_set.id)

    def _open_row(self, row: int, column: int) -> None:
        item = self.sets_table.item(row, 0)
        if item:
            self.open_set(item.data(Qt.ItemDataRole.UserRole))

    def open_set(self, set_id: str) -> None:
        skin_set = self.store.get_set(set_id)
        if skin_set is None:
            self.show_sets()
            return
        self.set_id = set_id
        editable = skin_set.source == SetSource.CUSTOM
        for button in (self.delete_button, self.rename_button, self.add_button, self.remove_button):
            button.setEnabled(editable)
        self.import_button.setEnabled(editable and any(s.id != set_id for s in self.store.list_sets()))
        self.members_table.setRowCount(len(skin_set.members))
        for row, member in enumerate(skin_set.members):
            self.members_table.setItem(row, 2, thumbnail_item(self.thumbnails, self.version, member.skin_id))
            self.members_table.setRowHeight(row, 56)
            champion = QTableWidgetItem(member.champion_name)
            champion.setData(Qt.ItemDataRole.UserRole, member.skin_id)
            self.members_table.setItem(row, 0, champion)
            self.members_table.setItem(row, 1, QTableWidgetItem(member.skin_name))
        self.pages.setCurrentIndex(1)
        self.title_changed.emit(skin_set.name + (" · CommunityDragon" if not editable else ""))
        champions: dict[int, list[int]] = {}
        for member in skin_set.members:
            champions.setdefault(member.champion_id, []).append(member.skin_id)
        for champion_id, skin_ids in champions.items():
            self.thumbnails.request(self.version, champion_id, skin_ids)

    def _thumbnail_changed(self, version: str, skin_id: int) -> None:
        if version != self.version:
            return
        for row in range(self.members_table.rowCount()):
            item = self.members_table.item(row, 2)
            if item and item.data(Qt.ItemDataRole.UserRole) == skin_id:
                item.setIcon(self.thumbnails.icon(version, skin_id))
                break

    def rename_set(self) -> None:
        skin_set = self.store.get_set(self.set_id) if self.set_id else None
        if not skin_set:
            return
        name, accepted = QInputDialog.getText(self, "Rename Set", "Skin set name", text=skin_set.name)
        if accepted:
            try:
                self.store.rename_set(skin_set.id, name)
            except ValueError as error:
                QMessageBox.warning(self, "Rename Set", str(error))
                return
            self.open_set(skin_set.id)

    def add_member(self) -> None:
        if not self.set_id:
            return
        dialog = SetMemberDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.member:
            try:
                self.store.add_member(self.set_id, dialog.member)
            except ValueError as error:
                QMessageBox.warning(self, "Add Champion", str(error))
                return
            self.open_set(self.set_id)

    def remove_member(self) -> None:
        row = self.members_table.currentRow()
        if self.set_id and row >= 0:
            skin_id = self.members_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
            self.store.remove_member(self.set_id, skin_id)
            self.open_set(self.set_id)

    def import_sets(self) -> None:
        if not self.set_id:
            return
        sources = [(s.id, s.name) for s in self.store.list_sets() if s.id != self.set_id]
        if not sources:
            return
        dialog = AccountSelectionDialog("Import Set", sources, False, self)
        dialog.layout().insertWidget(0, QLabel("Select sets to copy into this set."))
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            added = self.store.merge_sets(self.set_id, dialog.selected_ids())
        except ValueError as error:
            QMessageBox.warning(self, "Import Set", str(error))
            return
        self.open_set(self.set_id)
        QMessageBox.information(self, "Import Set", f"Added {added} skin entries. Existing entries were kept.")

    def delete_set(self) -> None:
        skin_set = self.store.get_set(self.set_id) if self.set_id else None
        if not skin_set:
            return
        choice = QMessageBox.question(
            self, "Delete Set", f'Delete "{skin_set.name}"? Ownership records will be kept.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if choice == QMessageBox.StandardButton.Yes:
            self.store.delete_set(skin_set.id)
            self.show_sets()
