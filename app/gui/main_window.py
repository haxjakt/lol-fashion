"""Main window and account navigation."""

import re
import sqlite3
from pathlib import Path

from PySide6.QtCore import QThreadPool, QTimer, Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QInputDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.gui.account_dialog import AccountNameDialog
from app.gui.champion_gallery import ChampionGallery
from app.gui.champion_view import ChampionView
from app.gui.match_results import FriendMatchDialog, MatchResultsPage
from app.gui.official_sets_worker import OfficialSetSignals, OfficialSetsWorker
from app.gui.account_selection_dialog import ExportDialog, ImportDialog
from app.gui.skin_detail import SkinDetail
from app.gui.skin_set_admin import SkinSetAdmin
from app.services.community_dragon import cached_catalog_version
from app.services.match_session import load_match_session
from app.models.catalog import skin_display_name
from app.models.collection import Account, AccountType
from app.services.collection_sharing import SharingError, export_collections, read_shared_collection
from app.storage.collection_store import CollectionStore


class MainWindow(QMainWindow):
    """Navigate personal accounts stored on this device."""

    def __init__(self, store: CollectionStore) -> None:
        super().__init__()
        self.store = store
        self.selected_account: Account | None = None
        self._official_sync_active = False
        self._closing = False
        self.official_signals = OfficialSetSignals(self)
        self.official_signals.ready.connect(self._official_sets_ready)
        self.official_signals.failed.connect(self._official_sets_failed)
        self.official_signals.unchanged.connect(self._official_sets_unchanged)
        self._gallery_scroll_position = 0
        self.setObjectName("collectionWindow")
        self.setWindowTitle("League of Legends Collection Manager")
        self.resize(1000, 650)

        menu_bar = self.menuBar()
        menu_bar.setObjectName("mainMenuBar")
        file_menu = menu_bar.addMenu("File")
        self.new_account_action = file_menu.addAction("New Account")
        self.new_account_action.triggered.connect(self.new_account)
        self.rename_account_action = file_menu.addAction("Rename Account")
        self.rename_account_action.triggered.connect(self.rename_account)
        self.remove_account_action = file_menu.addAction("Remove My Account")
        self.remove_account_action.triggered.connect(self.remove_personal_account)
        file_menu.addSeparator()
        self.export_action = file_menu.addAction("Export Collection")
        self.export_action.triggered.connect(self.export_collection)
        self.import_action = file_menu.addAction("Import Collection")
        self.import_action.triggered.connect(self.import_collection)
        self.remove_friend_action = file_menu.addAction("Remove Imported Collection")
        self.remove_friend_action.triggered.connect(self.remove_imported_collection)
        match_menu = menu_bar.addMenu("Match")
        self.find_matches_action = match_menu.addAction("Find Matches")
        self.find_matches_action.triggered.connect(self.find_matches)
        admin_menu = menu_bar.addMenu("Admin")
        self.manage_sets_action = admin_menu.addAction("Manage Sets")
        self.manage_sets_action.triggered.connect(self.show_skin_sets)

        sidebar = QWidget()
        sidebar.setObjectName("accountSidebar")
        sidebar_layout = QVBoxLayout(sidebar)
        personal_group = QWidget()
        personal_group.setObjectName("personalAccountsGroup")
        personal_group.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        personal_layout = QVBoxLayout(personal_group)
        personal_layout.setContentsMargins(0, 0, 0, 0)
        personal_layout.setSpacing(4)
        self.accounts_toggle = QToolButton()
        self.accounts_toggle.setObjectName("accountsToggle")
        self.accounts_toggle.setText("My Accounts")
        self.accounts_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.accounts_toggle.setCheckable(True)
        self.accounts_toggle.setChecked(True)
        self.accounts_toggle.setArrowType(Qt.ArrowType.DownArrow)
        self.accounts_toggle.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        personal_layout.addWidget(self.accounts_toggle)
        self.account_list = QListWidget()
        self.account_list.setObjectName("personalAccountList")
        self.account_list.currentItemChanged.connect(self._account_selected)
        personal_layout.addWidget(self.account_list)
        self.empty_accounts_label = QLabel("No accounts yet.")
        personal_layout.addWidget(self.empty_accounts_label)
        self.accounts_toggle.toggled.connect(self._set_accounts_expanded)

        friends_group = QWidget()
        friends_group.setObjectName("friendsGroup")
        friends_group.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        friends_layout = QVBoxLayout(friends_group)
        friends_layout.setContentsMargins(0, 0, 0, 0)
        friends_layout.setSpacing(4)
        self.friends_toggle = QToolButton()
        self.friends_toggle.setObjectName("friendsToggle")
        self.friends_toggle.setText("Friends")
        self.friends_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.friends_toggle.setCheckable(True)
        self.friends_toggle.setChecked(True)
        self.friends_toggle.setArrowType(Qt.ArrowType.DownArrow)
        self.friends_toggle.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        friends_layout.addWidget(self.friends_toggle)
        self.empty_friends_label = QLabel("No imported accounts yet.")
        friends_layout.addWidget(self.empty_friends_label)
        self.friends_list = QListWidget()
        self.friends_list.setObjectName("friendAccountList")
        self.friends_list.currentItemChanged.connect(self._friend_selected)
        friends_layout.addWidget(self.friends_list)
        self.friends_toggle.toggled.connect(self._set_friends_expanded)
        sidebar_layout.addWidget(personal_group)
        sidebar_layout.addWidget(friends_group)
        sidebar_layout.addStretch()

        content = QWidget()
        content.setObjectName("mainContent")
        content_layout = QVBoxLayout(content)
        breadcrumb = QWidget()
        breadcrumb.setObjectName("breadcrumbBar")
        breadcrumb_layout = QHBoxLayout(breadcrumb)
        breadcrumb_layout.setContentsMargins(0, 0, 0, 0)
        breadcrumb_layout.setSpacing(6)
        self.account_crumb = QToolButton()
        self.account_crumb.setObjectName("accountBreadcrumb")
        self.account_crumb.clicked.connect(self._return_to_gallery)
        self.crumb_separator = QLabel("/")
        self.champion_crumb = QToolButton()
        self.champion_crumb.setObjectName("championBreadcrumb")
        self.champion_crumb.clicked.connect(self._return_to_champion)
        self.skin_separator = QLabel("/")
        breadcrumb_layout.addWidget(self.account_crumb)
        breadcrumb_layout.addWidget(self.crumb_separator)
        breadcrumb_layout.addWidget(self.champion_crumb)
        breadcrumb_layout.addWidget(self.skin_separator)
        self.account_title = QLabel()
        self.account_title.setObjectName("accountTitle")
        breadcrumb_layout.addWidget(self.account_title)
        breadcrumb_layout.addStretch()
        self.account_prompt = QLabel()
        self.account_prompt.setObjectName("accountPrompt")
        self.gallery = ChampionGallery()
        self.gallery.champion_selected.connect(self._open_champion)
        self.gallery.catalog_loaded.connect(self._catalog_loaded_for_sets)
        self.champion_view = ChampionView(store)
        self.champion_view.ownership_changed.connect(self._refresh_ownership)
        self.champion_view.skin_selected.connect(self._open_skin)
        self.skin_detail = SkinDetail(store)
        self.skin_detail.status_changed.connect(self.champion_view.refresh_skin_status)
        self.set_admin = SkinSetAdmin(store.skin_sets)
        self.set_admin.exit_requested.connect(self._exit_set_admin)
        self.set_admin.title_changed.connect(self.account_title.setText)
        self.set_admin.refresh_official_requested.connect(lambda: self._start_official_sync(True))
        self.match_results = MatchResultsPage()
        self.match_results.back_requested.connect(self._exit_match_results)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.gallery)
        self.pages.addWidget(self.champion_view)
        self.pages.addWidget(self.skin_detail)
        self.pages.addWidget(self.set_admin)
        self.pages.addWidget(self.match_results)
        content_layout.addWidget(breadcrumb)
        content_layout.addWidget(self.account_prompt)
        content_layout.addWidget(self.pages, 1)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setObjectName("mainSplitter")
        splitter.addWidget(sidebar)
        splitter.addWidget(content)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([220, 780])
        self.setCentralWidget(splitter)
        self._refresh_accounts(self.store.last_selected_account_id())
        self._refresh_friends()
        QTimer.singleShot(0, self._start_official_sync)

    def _start_official_sync(self, force: bool = False) -> None:
        if self._official_sync_active or self._closing:
            return
        self._official_sync_active = True
        self.set_admin.refresh_official.setEnabled(False)
        self.set_admin.sync_message.setText("Checking CommunityDragon skin sets…")
        QThreadPool.globalInstance().start(OfficialSetsWorker(
            self.store.skin_sets.official_sync_version(), force, self.official_signals
        ))

    def _catalog_loaded_for_sets(self, version: str) -> None:
        if version != self.store.skin_sets.official_sync_version():
            self._start_official_sync()

    def _finish_official_sync(self) -> None:
        self._official_sync_active = False
        self.set_admin.refresh_official.setEnabled(True)

    def _official_sets_ready(self, version, definitions) -> None:
        if self._closing:
            return
        try:
            updated, skipped = self.store.skin_sets.sync_official_sets(version, definitions)
        except (ValueError, sqlite3.Error) as error:
            self._official_sets_failed(str(error))
            return
        self._finish_official_sync()
        self.set_admin.sync_message.setText(
            f"CommunityDragon {version} · {updated} sets updated · {skipped} name collisions skipped."
        )
        if self.pages.currentWidget() is self.set_admin:
            if self.set_admin.pages.currentIndex() == 0:
                self.set_admin.show_sets()
            elif self.set_admin.set_id:
                self.set_admin.open_set(self.set_admin.set_id)
        if self.gallery.version and self.gallery.version != version:
            QTimer.singleShot(0, self._start_official_sync)

    def _official_sets_failed(self, error) -> None:
        self._finish_official_sync()
        self.set_admin.sync_message.setText(f"CommunityDragon refresh unavailable. Existing sets kept. {error}")

    def _official_sets_unchanged(self) -> None:
        self._finish_official_sync()
        self.set_admin.sync_message.setText("CommunityDragon sets are up to date.")

    def _refresh_accounts(self, selected_id: str | None = None) -> None:
        self.account_list.blockSignals(True)
        try:
            self.account_list.clear()
            for account in self.store.list_accounts():
                if account.type != AccountType.PERSONAL:
                    continue
                item = QListWidgetItem(account.display_name)
                item.setData(Qt.ItemDataRole.UserRole, account.id)
                self.account_list.addItem(item)
                if account.id == selected_id:
                    self.account_list.setCurrentItem(item)
            if self.account_list.currentItem() is None and self.account_list.count():
                self.account_list.setCurrentRow(0)
        finally:
            self.account_list.blockSignals(False)
        self._size_account_list()
        self._set_accounts_expanded(self.accounts_toggle.isChecked())
        self._account_selected(self.account_list.currentItem())

    def _size_account_list(self) -> None:
        """Fit a few rows and scroll when there are more than six accounts."""
        self._size_list(self.account_list)

    @staticmethod
    def _size_list(widget: QListWidget) -> None:
        widget.ensurePolished()
        count = widget.count()
        if count:
            row_height = widget.sizeHintForRow(0)
            height = row_height * min(count, 6) + 2 * widget.frameWidth()
            widget.setFixedHeight(height)

    def _set_accounts_expanded(self, expanded: bool) -> None:
        self.accounts_toggle.setArrowType(
            Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow
        )
        self.account_list.setVisible(expanded and self.account_list.count() > 0)
        self.empty_accounts_label.setVisible(expanded and self.account_list.count() == 0)

    def _account_selected(self, item: QListWidgetItem | None, previous=None) -> None:
        if item:
            self.friends_list.blockSignals(True)
            self.friends_list.setCurrentRow(-1)
            self.friends_list.blockSignals(False)
        self.selected_account = (
            self.store.get_account(item.data(Qt.ItemDataRole.UserRole)) if item else None
        )
        self.rename_account_action.setEnabled(self.selected_account is not None)
        self.remove_account_action.setEnabled(self.selected_account is not None)
        self.remove_friend_action.setEnabled(False)
        if self.selected_account:
            self.store.set_selected_account(self.selected_account.id)
            self._show_gallery()
        else:
            self.champion_view.stop()
            self.skin_detail.stop()
            self.account_crumb.hide()
            self.crumb_separator.hide()
            self.champion_crumb.hide()
            self.skin_separator.hide()
            self.account_title.setText("My Accounts")
            self.account_prompt.setText("Create an account from the File menu to get started.")
            self.account_prompt.show()
            self.pages.hide()

    def _refresh_friends(self) -> None:
        self.friends_list.blockSignals(True)
        try:
            self.friends_list.clear()
            accounts = sorted(self.store.friend_collections(), key=lambda pair: pair[1].display_name.casefold())
            for _, account in accounts:
                item = QListWidgetItem(account.display_name)
                item.setData(Qt.ItemDataRole.UserRole, account.id)
                self.friends_list.addItem(item)
                if self.selected_account and self.selected_account.id == account.id:
                    self.friends_list.setCurrentItem(item)
        finally:
            self.friends_list.blockSignals(False)
        self._size_list(self.friends_list)
        self._set_friends_expanded(self.friends_toggle.isChecked())

    def _set_friends_expanded(self, expanded: bool) -> None:
        self.friends_toggle.setArrowType(
            Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow
        )
        self.friends_list.setVisible(expanded and self.friends_list.count() > 0)
        self.empty_friends_label.setVisible(expanded and self.friends_list.count() == 0)

    def _friend_selected(self, item: QListWidgetItem | None, previous=None) -> None:
        account_id = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not account_id:
            return
        account = self.store.get_account(account_id)
        if account is None or account.type != AccountType.FRIEND:
            return
        self.account_list.blockSignals(True)
        self.account_list.setCurrentRow(-1)
        self.account_list.blockSignals(False)
        self.selected_account = account
        self.rename_account_action.setEnabled(False)
        self.remove_account_action.setEnabled(False)
        self.remove_friend_action.setEnabled(True)
        self._show_gallery()

    def _select_friend(self, account_id: str) -> None:
        for row in range(self.friends_list.count()):
            item = self.friends_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == account_id:
                self.friends_toggle.setChecked(True)
                if self.friends_list.currentItem() is item:
                    self._friend_selected(item)
                else:
                    self.friends_list.setCurrentItem(item)
                return

    def _refresh_ownership(self) -> None:
        if self.selected_account:
            self.gallery.set_owned_ids(self.store.owned_champion_ids(self.selected_account.id))

    def find_matches(self) -> None:
        reference = self.selected_account
        if reference is None or reference.type != AccountType.PERSONAL:
            last_id = self.store.last_selected_account_id()
            reference = self.store.get_account(last_id) if last_id else None
        friends = self.store.friend_collections()
        if reference is None or not friends:
            QMessageBox.information(self, "Find Matches",
                                    "Select a personal account and import at least one friend first.")
            return
        dialog = FriendMatchDialog(friends, reference, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            session = load_match_session(self.store, reference.id, dialog.selected_ids())
        except ValueError as error:
            QMessageBox.warning(self, "Find Matches", str(error))
            return
        self.champion_view.stop()
        self.skin_detail.stop()
        self.account_crumb.hide()
        self.crumb_separator.hide()
        self.champion_crumb.hide()
        self.skin_separator.hide()
        self.account_prompt.hide()
        self.account_title.setText("Match Results")
        self.pages.setCurrentWidget(self.match_results)
        self.pages.show()
        self.match_results.open(session, self.gallery.version or cached_catalog_version())

    def _exit_match_results(self) -> None:
        self.match_results.stop()
        if self.selected_account:
            self._show_gallery()
        else:
            self._account_selected(None)

    def show_skin_sets(self) -> None:
        self.match_results.stop()
        self.champion_view.stop()
        self.skin_detail.stop()
        self.account_crumb.hide()
        self.crumb_separator.hide()
        self.champion_crumb.hide()
        self.skin_separator.hide()
        self.account_prompt.hide()
        self.pages.setCurrentWidget(self.set_admin)
        self.pages.show()
        self.set_admin.version = self.gallery.version or cached_catalog_version() or "latest"
        self.set_admin.show_sets()

    def _exit_set_admin(self) -> None:
        if self.selected_account:
            self._show_gallery()
        else:
            self._account_selected(None)

    def _show_gallery(self) -> None:
        if self.selected_account is None:
            return
        self.match_results.stop()
        self.champion_view.stop()
        self.skin_detail.stop()
        self.account_crumb.hide()
        self.crumb_separator.hide()
        self.champion_crumb.hide()
        self.skin_separator.hide()
        self.account_title.setText(self.selected_account.display_name)
        self.account_prompt.hide()
        self._refresh_ownership()
        self.pages.setCurrentWidget(self.gallery)
        self.pages.show()
        self.gallery.load()

    def _open_champion(self, champion) -> None:
        if self.selected_account is None or self.gallery.version is None:
            return
        self._gallery_scroll_position = self.gallery.scroll.verticalScrollBar().value()
        self.skin_detail.stop()
        self.champion_crumb.hide()
        self.skin_separator.hide()
        self.account_crumb.setText(self.selected_account.display_name)
        self.account_crumb.show()
        self.crumb_separator.show()
        self.account_title.setText(champion.name)
        self.champion_view.open(
            self.selected_account.id, self.gallery.version, champion,
            read_only=self.selected_account.type == AccountType.FRIEND,
        )
        self.pages.setCurrentWidget(self.champion_view)

    def _open_skin(self, skin) -> None:
        champion = self.champion_view.champion
        if self.selected_account is None or champion is None:
            return
        self.champion_crumb.setText(champion.name)
        self.champion_crumb.show()
        self.skin_separator.show()
        self.account_title.setText(skin_display_name(champion, skin))
        self.skin_detail.open(
            self.selected_account.id, champion, skin,
            read_only=self.selected_account.type == AccountType.FRIEND,
            version=self.champion_view.version,
        )
        self.pages.setCurrentWidget(self.skin_detail)

    def _return_to_champion(self) -> None:
        champion = self.champion_view.champion
        if champion is None:
            return
        self.skin_detail.stop()
        self.champion_crumb.hide()
        self.skin_separator.hide()
        self.account_title.setText(champion.name)
        self.pages.setCurrentWidget(self.champion_view)

    def _return_to_gallery(self) -> None:
        position = self._gallery_scroll_position
        self._show_gallery()

        def restore_position() -> None:
            if self.pages.currentWidget() is self.gallery:
                self.gallery.scroll.setFocus(Qt.FocusReason.OtherFocusReason)
                self.gallery.scroll.verticalScrollBar().setValue(position)

        QTimer.singleShot(0, restore_position)

    def closeEvent(self, event) -> None:
        self._closing = True
        self.gallery.stop()
        self.champion_view.stop()
        self.skin_detail.stop()
        self.match_results.stop()
        super().closeEvent(event)

    def _prompt_account_name(self, title: str, name: str = "") -> str | None:
        dialog = AccountNameDialog(title, name, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            return dialog.display_name()
        return None

    def new_account(self) -> None:
        name = self._prompt_account_name("New Account")
        if name is None:
            return
        try:
            account = self.store.create_account(name)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "New Account", str(error))
            return
        self.accounts_toggle.setChecked(True)
        self._refresh_accounts(account.id)

    def rename_account(self) -> None:
        if self.selected_account is None or self.selected_account.type != AccountType.PERSONAL:
            return
        name = self._prompt_account_name("Rename Account", self.selected_account.display_name)
        if name is None:
            return
        try:
            account = self.store.rename_personal_account(self.selected_account.id, name)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "Rename Account", str(error))
            return
        self._refresh_accounts(account.id)

    def remove_personal_account(self) -> None:
        account = self.selected_account
        if account is None or account.type != AccountType.PERSONAL:
            return
        choice = QMessageBox.question(
            self, "Remove My Account",
            f'Remove "{account.display_name}" and its local champion and skin records?\n'
            "This cannot be undone. Export a collection first if you need a backup.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if choice != QMessageBox.StandardButton.Yes:
            return
        try:
            self.store.remove_personal_account(account.id)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "Remove My Account", str(error))
            return
        self._refresh_accounts(self.store.last_selected_account_id())

    def export_collection(self) -> None:
        accounts = [a for a in self.store.list_accounts() if a.type == AccountType.PERSONAL]
        if not accounts:
            QMessageBox.information(self, "Export Collection", "Create a personal account first.")
            return
        dialog = ExportDialog(accounts, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        selected_ids = dialog.selected_ids()
        filename_hint = "collections.json"
        if len(selected_ids) == 1:
            account = self.store.get_account(selected_ids[0])
            if account:
                # Replace characters that cannot be used in Windows filenames.
                name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", account.display_name).strip(" .")
                filename_hint = f"{name or 'collection'}.json"
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export Collection", filename_hint, "JSON files (*.json)"
        )
        if not filename:
            return
        try:
            export_collections(self.store, selected_ids, Path(filename))
        except SharingError as error:
            QMessageBox.warning(self, "Export Collection", str(error))
            return
        QMessageBox.information(self, "Export Collection", "Collection exported.")

    def _choose_import_destination(self) -> AccountType | None:
        choices = ["My accounts (restore)", "Friend accounts (read-only)"]
        choice, accepted = QInputDialog.getItem(
            self, "Import Collection", "Import these accounts as", choices, 0, False
        )
        if not accepted:
            return None
        return AccountType.PERSONAL if choice == choices[0] else AccountType.FRIEND

    def import_collection(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, "Import Collection", "", "JSON files (*.json)")
        if not filename:
            return
        try:
            collection = read_shared_collection(Path(filename))
            records = collection.accounts
        except SharingError as error:
            QMessageBox.warning(self, "Import Collection", str(error))
            return
        destination = self._choose_import_destination()
        if destination is None:
            return
        if len(records) > 1:
            dialog = ImportDialog(records, self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            selected_ids = set(dialog.selected_ids())
            records = [record for record in records if record.source_id in selected_ids]
            if not records:
                return
        existing = (self.store.imported_source_ids() if destination == AccountType.FRIEND else
                    {a.id for a in self.store.list_accounts() if a.type == AccountType.PERSONAL})
        updates = set()
        for record in records:
            if record.source_id not in existing:
                continue
            choice = QMessageBox.question(
                self, "Previously imported",
                f'"{record.display_name}" already exists. Replace its local collection with this copy?\n'
                "Choose No to keep the existing collection.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if choice == QMessageBox.StandardButton.Cancel:
                return
            if choice == QMessageBox.StandardButton.Yes:
                updates.add(record.source_id)
        try:
            if destination == AccountType.PERSONAL:
                imported = self.store.import_personal_accounts(records, updates, collection.skin_sets)
            else:
                imported = self.store.import_accounts(records, None, updates, collection.skin_sets)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "Import Collection", str(error))
            return
        if destination == AccountType.PERSONAL:
            self.accounts_toggle.setChecked(True)
            self._refresh_accounts(imported[0].id if imported else self.store.last_selected_account_id())
        else:
            self._refresh_friends()
            if imported:
                self._select_friend(imported[0].id)
        QMessageBox.information(self, "Import Collection", f"{len(imported)} account(s) imported or updated.")

    def remove_imported_collection(self) -> None:
        account = self.selected_account
        if account is None or account.type != AccountType.FRIEND:
            return
        choice = QMessageBox.question(
            self, "Remove Imported Collection", f'Remove the imported copy of "{account.display_name}"?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if choice != QMessageBox.StandardButton.Yes:
            return
        try:
            self.store.remove_imported_account(account.id)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "Remove Imported Collection", str(error))
            return
        self._refresh_friends()
        self._refresh_accounts(self.store.last_selected_account_id())
