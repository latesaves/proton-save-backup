#!/usr/bin/env python3
"""Back up and restore the saves of Steam games."""
import json
import os
import sys
from pathlib import Path

from PySide6.QtCore import QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFileDialog, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
    QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

import saves

SETTINGS = (Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
            / "proton-save-backup/settings.json")
DEFAULT_FOLDER = Path.home() / "Game Save Backups"


def human(size):
    for unit in ("B", "KB", "MB"):
        if size < 1000:
            return f"{size:.0f} {unit}"
        size /= 1000
    return f"{size:.1f} GB"


def backup_label(path):
    date, clock, *note = path.stem.split(" ", 2)
    return f"{date} {clock.replace('-', ':')}{'  (' + note[0] + ')' if note else ''}"


class Job(QThread):
    """Runs a generator of status messages outside the UI thread."""
    message = Signal(str)

    def __init__(self, parent, steps):
        super().__init__(parent)
        self.steps = steps

    def run(self):
        try:
            for text in self.steps:
                self.message.emit(text)
        except Exception as e:  # shown to the user instead of dying silently in a thread
            self.message.emit(f"Failed: {e}")


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Proton Save Backup")
        self.resize(760, 520)
        self.folder = self.load_folder()
        self.games = saves.games()
        self.job = None

        self.table = QTableWidget(len(self.games), 3)
        self.table.setHorizontalHeaderLabels(["Game", "Saves", "Last backup"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(1, 120)
        self.table.setColumnWidth(2, 260)

        self.where = QLabel(wordWrap=True)
        self.change = QPushButton("Change folder…")
        self.open = QPushButton("Open folder")
        self.restore = QPushButton("Restore…")
        self.selected_only = QPushButton("Back up selected")
        self.all = QPushButton("Back up all", default=True)
        self.status = QLabel(wordWrap=True)

        place = QHBoxLayout()
        place.addWidget(self.where, 1)
        place.addWidget(self.change)
        place.addWidget(self.open)
        actions = QHBoxLayout()
        actions.addWidget(self.restore)
        actions.addStretch()
        actions.addWidget(self.selected_only)
        actions.addWidget(self.all)
        layout = QVBoxLayout(self)
        layout.addLayout(place)
        layout.addWidget(self.table)
        layout.addWidget(self.status)
        layout.addLayout(actions)

        self.change.clicked.connect(self.change_folder)
        self.open.clicked.connect(self.open_folder)
        self.restore.clicked.connect(self.restore_clicked)
        self.selected_only.clicked.connect(lambda: self.start(self.back_up(self.selected())))
        self.all.clicked.connect(lambda: self.start(self.back_up(self.games)))
        self.table.itemSelectionChanged.connect(self.update_buttons)
        self.refresh()

    # ---------- settings ----------

    @staticmethod
    def load_folder():
        try:
            return Path(json.loads(SETTINGS.read_text("utf-8"))["folder"])
        except (OSError, ValueError, KeyError, TypeError):
            return DEFAULT_FOLDER

    def change_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Where to keep backups", str(self.folder))
        if not path:
            return
        self.folder = Path(path)
        try:
            SETTINGS.parent.mkdir(parents=True, exist_ok=True)
            SETTINGS.write_text(json.dumps({"folder": path}), "utf-8")
            self.status.setText("Existing backups were not moved.")
        except OSError as e:
            self.status.setText(f"Could not remember the folder: {e}")
        self.refresh()

    def open_folder(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder)))

    # ---------- display ----------

    def refresh(self):
        self.where.setText(f"Backups: {self.folder}")
        for row, game in enumerate(self.games):
            size = game.size()
            existing = saves.backups(self.folder, game)
            for column, text in enumerate((
                    game.name,
                    human(size) if size else "None found",
                    backup_label(existing[0]) if existing else "Never")):
                self.table.setItem(row, column, QTableWidgetItem(text))
        self.update_buttons()

    def selected(self):
        return [self.games[i.row()] for i in self.table.selectionModel().selectedRows()]

    def update_buttons(self):
        idle = self.job is None
        chosen = self.selected()
        self.all.setEnabled(idle)
        self.change.setEnabled(idle)
        self.selected_only.setEnabled(idle and bool(chosen))
        self.restore.setEnabled(
            idle and len(chosen) == 1 and bool(saves.backups(self.folder, chosen[0])))

    # ---------- work ----------

    def start(self, steps):
        self.job = Job(self, steps)
        self.job.message.connect(self.status.setText)
        self.job.finished.connect(self.finished)
        self.update_buttons()
        self.job.start()

    def finished(self):
        self.job = None
        self.refresh()

    def closeEvent(self, event):
        if self.job:  # never stop halfway through a restore
            self.status.setText("Please wait until this is finished.")
            event.ignore()

    def back_up(self, games):
        done, problems = 0, []
        for game in games:
            yield f"Backing up {game.name}…"
            try:
                done += saves.back_up(self.folder, game) is not None
            except (saves.BackupError, OSError) as e:
                problems.append(f"{game.name}: {e}")
        text = f"Backed up {done} game{'s' if done != 1 else ''}."
        yield text + (" Skipped: " + "; ".join(problems) + "." if problems else "")

    def restore_clicked(self):
        game = self.selected()[0]
        existing = saves.backups(self.folder, game)
        labels = [backup_label(p) for p in existing]
        label, ok = QInputDialog.getItem(self, "Restore", f"Backup of {game.name}:", labels, 0, False)
        if not ok:
            return
        if QMessageBox.question(
                self, "Restore this backup?",
                f"{game.name} will go back to {label}.\n\nIts current saves are backed up first, "
                "then replaced.") != QMessageBox.StandardButton.Yes:
            return
        self.start(self.restore_steps(game, existing[labels.index(label)]))

    def restore_steps(self, game, backup):
        yield f"Restoring {game.name}…"
        saves.restore(self.folder, game, backup)
        yield (f"Restored {game.name}. If Steam reports a cloud conflict when you start it, "
               "choose the local files.")


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Proton Save Backup")
    app.setDesktopFileName("proton-save-backup")
    app.setWindowIcon(QIcon.fromTheme("document-save"))
    try:
        window = Window()
    except (saves.BackupError, OSError) as e:
        QMessageBox.critical(None, "Proton Save Backup", str(e))
        return 1
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
