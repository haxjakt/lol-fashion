# League of Legends Collection Manager

A local PySide6 desktop app for tracking champion and skin ownership, browsing
skin sets, and finding thematic matches with imported friend accounts. No Riot
login is required. Account names are local labels and statuses are entered
manually.

## Requirements

- Python 3.10 or newer with a compatible PySide6 wheel
- A desktop display
- Internet access for the first catalog, artwork and CommunityDragon downloads

## Setup on Linux

On Ubuntu or Debian, install the X11 cursor library if Qt reports that
`libxcb-cursor0` is missing.

```bash
sudo apt install libxcb-cursor0
```

Create a virtual environment and start the app.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python main.py
```

If `venv` is unavailable, install your distribution's Python venv package
first. You can also launch directly with `.venv/bin/python main.py`.

## Setup on Windows

In PowerShell, from the project directory

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

Without activation, run `.\.venv\Scripts\python.exe main.py` after installing
the dependencies with that interpreter.

## Accounts and collections

- **File → New Account** creates a personal account. Select it under **My
  Accounts** to browse the champion gallery.
- **File → Rename Account** and **Remove My Account** act on the selected
  personal account. Removal requires confirmation and deletes its local
  champion and skin records. Export first if you need a backup.
- The sidebar groups can be collapsed. The last selected personal account is
  restored on startup.
- Search the gallery by champion name. Gray cards indicate unowned champions
  and blue cards indicate owned champions.
- Open a champion to edit **Champion owned** and each skin's **Not owned**,
  **Owned**, or **Craftable** status. Marking a champion owned also marks its
  classic skin owned. Unchecking the champion clears the classic skin's owned
  status if it was owned.
- Click a skin name to open its detail page and splash artwork. The skin table
  shows a thumbnail and right-aligned chroma color circles beside the name.
  Hover a circle for its name. The detail page shows the full list of circles.
  Individual chroma ownership is not editable.

Changes save locally as you make them. Friend collections are read-only.

## Transfer or share a collection

1. On the source computer, choose **File → Export Collection** and select the
   personal accounts to include. Save the JSON file.
2. Copy the file to the destination computer. Choose **File → Import Collection**
   and select the file.
3. Choose **My accounts (restore)** for editable personal accounts or
   **Friend accounts (read-only)** for the Friends group. For a multi-account
   file, select the accounts to import.
4. If the same account ID already exists, choose whether to replace its local
   collection or keep it. Cancel leaves the import unchanged.

Names come from the file contents. A single-account export suggests the account
name as its filename. Exports include champion ownership, skin statuses and
relevant custom sets. Imported custom definitions never overwrite local sets.
Conflicting definitions are copied under a new name. Friend copies can be
removed with **File → Remove Imported Collection**.

## Skin sets

Open **Admin → Manage Sets** to see custom and CommunityDragon sets. The
**Source** column identifies each set.

- **Create Set** opens a new custom set. **Add Champion** searches champion or
  skin names and lets you choose a skin. Select a row and use **Remove Selected**
  to remove it.
- **Import Set** copies members from one or more sets into the current custom
  set. Duplicate skins are skipped. Later changes to the source do not change
  the copy.
- **Rename Set** and **Delete Set** edit custom sets. Deleting a set leaves
  ownership records intact.
- CommunityDragon sets are read-only. The app builds them from skin-line IDs
  and names, including skins belonging to multiple lines. Existing sets take
  precedence when names collide after trimming and ignoring case.

The app checks for CommunityDragon sets when the catalog version changes.
The first complete scan can take time. Use **Refresh CommunityDragon** in
Manage Sets to request a fresh scan. A failed or incomplete scan leaves
existing sets intact.

## Matching accounts

Select a personal account, then choose **Match → Find Matches** and select
one to four imported friend accounts. Results appear in the main window with
one column per account, a set label per row, loading-screen portraits, skin
names and statuses.

A complete match includes the reference account and every selected friend.
Partial matches include the reference and at least one friend. Owned and
craftable skins can match when all assigned skins share a set. Custom and
CommunityDragon sets both participate.

## Data and offline use

The app creates a blank `data/collections.sqlite3` on first startup. It stores
accounts, ownership, skin statuses, and set definitions. Back it up with the app
closed, or use Export Collection to transfer selected personal accounts.
The database and generated caches are excluded from Git.

Public catalog data and artwork are cached under `cache/data_dragon/`.
CommunityDragon metadata and thumbnails are cached under
`cache/community_dragon/`. Uncached assets require network access. The gallery's
**Refresh** checks for a newer Data Dragon catalog. Cached data remains usable
when a refresh fails. Missing artwork uses a placeholder.

The catalog comes from [Riot's Data Dragon](https://developer.riotgames.com/docs/lol).
[CommunityDragon](https://github.com/communitydragon/docs/blob/master/assets.md)
supplies skin tiles, chroma colors and skin-line metadata.

## Portable builds

A portable ZIP contains the application folder and its bundled Python and Qt
dependencies. Extract the whole ZIP and launch `LoLCollectionManager.exe` on
Windows or `LoLCollectionManager` on Linux. Keep the executable and its
supporting files together.

Build on the target operating system. PyInstaller does not cross-compile
Windows builds from Linux or Linux builds from Windows.

```bash
python -m pip install -r requirements-build.txt
python tools/build_portable.py
```

The ZIP is written to `dist/`. The extracted application's editable stylesheet
is in `themes/default.qss`. Linux builds require a compatible system and
desktop libraries. Building on an older supported Linux distribution generally
improves compatibility with newer distributions.

Bundled builds store collections and caches in the user's application-data
directory. Set `LOL_COLLECTION_DATA_DIR` to an absolute directory to override
that location. To move a collection between machines, use Export Collection
and Import Collection.

The **Portable builds** GitHub Actions workflow runs tests and builds ZIPs on
native Linux and Windows runners when `prep_100` is pushed. Download
`LoLCollectionManager-linux` or `LoLCollectionManager-windows` from the
workflow run's **Artifacts** section. Each artifact contains the portable ZIP.
The workflow also supports manual dispatch when available in GitHub Actions.

## Development

Install the runtime and test dependencies together

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

GUI tests use Qt's offscreen platform. To rebuild the PNG and Windows ICO
application icons from `assets/icon-source.png`, run

```bash
python tools/build_app_icon.py
```

The application loads `themes/default.qss` at startup. Edit it and restart
to change the appearance. If the stylesheet cannot be read, Qt's default
appearance is used.

Useful selectors include `QMainWindow#collectionWindow`,
`QWidget#accountSidebar`, `QWidget#mainContent`, `QTableWidget#skinTable` and
`QSplitter#mainSplitter`. Qt Style Sheets support a subset of CSS properties.

## Project layout

- `main.py` starts the app.
- `app/gui/` contains the desktop views and background workers.
- `app/models/` contains shared data types.
- `app/services/` contains catalog access, sharing, set synchronization and matching.
- `app/storage/` contains SQLite persistence.
- `assets/` contains the application icons and source image.
- `themes/` contains the editable Qt stylesheet.
- `tests/` contains automated checks.
- `tools/` contains the icon build script.
