"""Dialog for entering a personal account's display name."""

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QLineEdit, QVBoxLayout


class AccountNameDialog(QDialog):
    def __init__(self, title: str, name: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name_input = QLineEdit(name)
        self.name_input.setPlaceholderText("e.g. Main Account")
        self.name_input.selectAll()
        form.addRow("Display name", self.name_input)
        layout.addLayout(form)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.name_input.textChanged.connect(self._update_ok)
        self._update_ok()
        layout.addWidget(self.buttons)
        self.name_input.setFocus()

    def _update_ok(self) -> None:
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(
            bool(self.name_input.text().strip())
        )

    def display_name(self) -> str:
        return self.name_input.text().strip()
