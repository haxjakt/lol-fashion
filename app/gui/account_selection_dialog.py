"""Choose accounts for collection import and export."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QListWidget, QListWidgetItem, QVBoxLayout

from app.models.collection import Account
from app.models.sharing import SharedAccount


class AccountSelectionDialog(QDialog):
    def __init__(
        self, title: str, entries: list[tuple[str, str]], checked: bool, parent=None
    ):
        super().__init__(parent)
        self.setWindowTitle(title)
        layout = QVBoxLayout(self)
        self.accounts = QListWidget()
        for account_id, name in entries:
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, account_id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            self.accounts.addItem(item)
        layout.addWidget(self.accounts)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.accounts.itemChanged.connect(self._update_ok)
        self._update_ok()
        layout.addWidget(self.buttons)

    def selected_ids(self) -> list[str]:
        return [
            self.accounts.item(row).data(Qt.ItemDataRole.UserRole)
            for row in range(self.accounts.count())
            if self.accounts.item(row).checkState() == Qt.CheckState.Checked
        ]

    def _update_ok(self, *args) -> None:
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(bool(self.selected_ids()))


class ExportDialog(AccountSelectionDialog):
    def __init__(self, accounts: list[Account], parent=None):
        super().__init__("Export Collection", [(a.id, a.display_name) for a in accounts], False, parent)


class ImportDialog(AccountSelectionDialog):
    def __init__(self, accounts: list[SharedAccount], parent=None):
        super().__init__("Import Collection", [(a.source_id, a.display_name) for a in accounts], True, parent)
