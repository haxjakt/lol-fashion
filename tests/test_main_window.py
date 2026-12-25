"""Verify the initial window without requiring a desktop display."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QSplitter, QWidget

from app.gui.main_window import MainWindow
from app.storage.collection_store import CollectionStore


@pytest.fixture(scope="module")
def application():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def prevent_network(monkeypatch):
    from app.gui.champion_gallery import ChampionGallery

    monkeypatch.setattr(ChampionGallery, "load", lambda self, refresh=False: None)


@pytest.fixture
def window(application, tmp_path):
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        widget = MainWindow(store)
        yield widget
        widget.close()


def test_window_launches(window, application):
    window.show()
    application.processEvents()
    assert window.isVisible()
    assert window.windowTitle() == "League of Legends Collection Manager"


def test_required_menus_are_present(window):
    assert [action.text() for action in window.menuBar().actions()] == [
        "File", "Match", "Admin"
    ]


def test_sidebar_groups_are_present(window):
    assert isinstance(window.centralWidget(), QSplitter)
    sidebar = window.centralWidget().widget(0)
    assert window.accounts_toggle.text() == "My Accounts"
    assert window.friends_toggle.text() == "Friends"


def test_create_select_and_rename_accounts(window, monkeypatch):
    from app.models.collection import SkinStatus

    names = iter(["Main", "Alt", "Main Renamed"])
    monkeypatch.setattr(window, "_prompt_account_name", lambda *args: next(names))
    window.new_account_action.trigger()
    main = window.selected_account
    assert main.display_name == "Main"
    window.store.set_skin_status(main.id, 103000, SkinStatus.OWNED)
    window.new_account_action.trigger()
    assert window.selected_account.display_name == "Alt"
    assert window.account_title.text() == "Alt"

    for row in range(window.account_list.count()):
        if window.account_list.item(row).text() == "Main":
            window.account_list.setCurrentRow(row)
            break
    assert window.selected_account.id == main.id
    window.rename_account_action.trigger()
    assert window.selected_account.id == main.id
    assert window.account_title.text() == "Main Renamed"
    assert window.store.skin_status(main.id, 103000) == SkinStatus.OWNED


def test_accounts_are_loaded_when_window_reopens(application, tmp_path):
    path = tmp_path / "collections.sqlite3"
    with CollectionStore(path) as store:
        store.create_account("Main")
        store.create_account("Alt")
    with CollectionStore(path) as store:
        window = MainWindow(store)
        assert [window.account_list.item(i).text() for i in range(2)] == ["Alt", "Main"]
        assert window.selected_account is not None
        window.close()


def test_cancel_does_not_create_account(window, monkeypatch):
    monkeypatch.setattr(window, "_prompt_account_name", lambda *args: None)
    window.new_account_action.trigger()
    assert window.account_list.count() == 0
    assert not window.rename_account_action.isEnabled()


def test_name_dialog_requires_nonblank_name(application):
    from PySide6.QtWidgets import QDialogButtonBox
    from app.gui.account_dialog import AccountNameDialog

    dialog = AccountNameDialog("New Account")
    ok = dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert not ok.isEnabled()
    dialog.name_input.setText("   ")
    assert not ok.isEnabled()
    dialog.name_input.setText(" Main ")
    assert ok.isEnabled()
    assert dialog.display_name() == "Main"
    dialog.close()


def test_account_list_fits_rows_and_collapses(window, application):
    window.show()
    application.processEvents()
    assert window.account_list.isHidden()
    assert not window.empty_accounts_label.isHidden()

    window.store.create_account("Main")
    window._refresh_accounts()
    one_row_height = window.account_list.height()
    assert not window.account_list.isHidden()

    for index in range(1, 3):
        window.store.create_account(f"Alt {index}")
    window._refresh_accounts()
    three_row_height = window.account_list.height()
    assert three_row_height > one_row_height
    group = window.centralWidget().widget(0).findChild(QWidget, "personalAccountsGroup")
    application.processEvents()
    assert group.height() <= window.accounts_toggle.height() + three_row_height + 8
    selected = window.selected_account

    window.accounts_toggle.click()
    assert window.account_list.isHidden()
    assert window.selected_account == selected
    window.accounts_toggle.click()
    assert not window.account_list.isHidden()

    for index in range(3, 10):
        window.store.create_account(f"Alt {index}")
    window._refresh_accounts(selected.id)
    application.processEvents()
    capped_height = window.account_list.height()
    assert capped_height > three_row_height
    assert window.account_list.verticalScrollBar().maximum() > 0


def test_last_selected_account_is_restored_after_restart(application, tmp_path):
    path = tmp_path / "collections.sqlite3"
    with CollectionStore(path) as store:
        zephyr = store.create_account("Zephyr Daughter")
        store.create_account("Secondary")
        window = MainWindow(store)
        window.show()
        for row in range(window.account_list.count()):
            if window.account_list.item(row).text() == "Zephyr Daughter":
                window.account_list.setCurrentRow(row)
                break
        assert window.selected_account.id == zephyr.id
        window.close()

    with CollectionStore(path) as store:
        window = MainWindow(store)
        assert window.selected_account.id == zephyr.id
        assert window.account_title.text() == "Zephyr Daughter"
        assert window.account_list.currentItem().text() == "Zephyr Daughter"
        window.close()
