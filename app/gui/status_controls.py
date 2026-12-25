"""Shared labels and appearance for skin status controls."""

from PySide6.QtWidgets import QComboBox

from app.models.collection import SkinStatus

STATUS_LABELS = {
    SkinStatus.NOT_OWNED: "Not owned",
    SkinStatus.OWNED: "Owned",
    SkinStatus.CRAFTABLE: "Craftable",
}


def style_status(combo: QComboBox, status: SkinStatus) -> None:
    state = {
        SkinStatus.NOT_OWNED: "unowned",
        SkinStatus.OWNED: "owned",
        SkinStatus.CRAFTABLE: "craftable",
    }[status]
    combo.setProperty("collectionState", state)
    combo.style().unpolish(combo)
    combo.style().polish(combo)
    combo.update()


def make_status_combo(status: SkinStatus) -> QComboBox:
    combo = QComboBox()
    for value, label in STATUS_LABELS.items():
        combo.addItem(label, value.value)
    combo.setCurrentIndex(combo.findData(status.value))
    style_status(combo, status)
    return combo
