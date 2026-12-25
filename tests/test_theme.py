"""Check loading and applying editable Qt stylesheets."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication, QLabel

from app.gui.theme import DEFAULT_THEME_PATH, load_theme


@pytest.fixture
def application():
    app = QApplication.instance() or QApplication([])
    previous = app.styleSheet()
    yield app
    app.setStyleSheet(previous)


def test_default_theme_loads(application):
    assert load_theme(application)
    assert application.styleSheet() == DEFAULT_THEME_PATH.read_text(encoding="utf-8")


def test_edited_theme_changes_widget_color(application, tmp_path):
    theme = tmp_path / "custom.qss"
    theme.write_text("QLabel { color: #123456; }", encoding="utf-8")
    assert load_theme(application, theme)
    label = QLabel("Preview")
    label.ensurePolished()
    assert label.palette().color(QPalette.ColorRole.WindowText).name() == "#123456"

    theme.write_text("QLabel { color: #abcdef; }", encoding="utf-8")
    assert load_theme(application, theme)
    assert label.palette().color(QPalette.ColorRole.WindowText).name() == "#abcdef"
    label.close()


def test_missing_theme_keeps_existing_style(application, tmp_path, caplog):
    application.setStyleSheet("QLabel { color: red; }")
    assert not load_theme(application, tmp_path / "missing.qss")
    assert application.styleSheet() == "QLabel { color: red; }"
    assert "Could not load stylesheet" in caplog.text
