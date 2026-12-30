# Proton Save Backup

**A Linux desktop app that backs up and restores the saves of your Steam games.**

Proton hides Windows saves deep inside Steam's folders. This app finds them, keeps dated backups as ordinary
`.zip` files, and puts them back when you need them.

> **This app runs on Linux only.** It does not run on Windows or macOS.

Made for the [Late Saves](https://www.youtube.com/@latesaves) YouTube channel.

![Proton Save Backup window](docs/screenshot.png)

## Requirements

| What | Details |
|---|---|
| **Linux** | With a graphical desktop. Developed and tested on Fedora with KDE Plasma (Wayland). |
| **Steam for Linux** | The native package, installed in `~/.local/share/Steam`. **Flatpak Steam is not supported.** Log in at least once first. |
| **Python 3** | Already present on most distributions. |
| **PySide6** | See below. |

Installing PySide6:

| Distribution | Command |
|---|---|
| Fedora | `sudo dnf install python3-pyside6` |
| Arch and derivatives | `sudo pacman -S pyside6` |
| Debian / Ubuntu (recent releases) | `sudo apt install python3-pyside6.qtwidgets` |

Only the Fedora command has been tested. Package names can differ on other distributions.

## Install

```sh
git clone https://github.com/latesaves/proton-save-backup.git
cd proton-save-backup
./install.sh
```

This adds **Proton Save Backup** to your application menu. The app runs from the cloned folder, so keep it; if you
move it, run `./install.sh` again.

To run it without installing: `python3 proton_save_backup.py`

**Update:** `git pull` in the folder.

**Uninstall:** delete the folder and `~/.local/share/applications/proton-save-backup.desktop`. Your backups are not deleted.

## Use

- **Back up all** or **Back up selected** makes a new dated `.zip` for each game.
- **Restore…** returns one game to a backup you choose.
- **Change folder…** picks where backups are kept. The default is `~/Game Save Backups`. For real safety, use
  another drive or a synced folder.

Old backups are never deleted automatically. Remove the ones you don't need from the backup folder.

**What restoring does:** the current saves are backed up first, marked *before restore*. Then the save files are
made the same as in the backup, so newer save files are removed. To undo it, restore the *before restore* backup.
Close the game first; the app refuses to touch a running game.

**Steam Cloud:** after a restore, Steam may report a conflict when you start the game. Choose the **local** files.

## What is included

There is no per-game list of save locations. For each installed game the app keeps:

- everything the game wrote to its Proton user folder (Documents, Saved Games, AppData)
- Ubisoft Connect's save folder in the game's Proton prefix
- Steam's own cloud-save folder for the game

Shader caches, logs, crash reports and temporary files are left out. Settings files are usually included too.

**What it can't find:**

- saves a game keeps in its own install folder
- saves of native Linux games stored elsewhere in your home, unless they use Steam's cloud-save folder
- saves that exist only on the publisher's servers
- games that aren't installed, or non-Steam shortcuts

Those games show **None found**, or could be only partly covered. **Check one backup of a game you care about**
before you rely on it: it's a normal `.zip`. If you need a tool with a large database of save locations, use
[Ludusavi](https://github.com/mtkennerly/ludusavi).

## Development

| File | Purpose |
|---|---|
| `proton_save_backup.py` | The window |
| `saves.py` | Finds, backs up and restores saves |

Run the tests with `python3 -m unittest`.

## License

[MIT](LICENSE). Not affiliated with Valve or Steam.
