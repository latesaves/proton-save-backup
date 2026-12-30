"""Find, back up and restore the saves of Steam games.

There is no list of save locations per game. Instead everything a game wrote to its Proton user
folder is kept, minus known junk (shader caches, logs, temp files), plus Steam's cloud save folder.
"""
import json
import os
import re
import shutil
import time
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath

ROOT = Path.home() / ".local/share/Steam"
MANIFEST = "backup.json"
NOT_GAMES = re.compile(r"^(Proton\b|Steam Linux Runtime|Steamworks Common)")

# Inside a Proton prefix, relative to pfx/drive_c
PREFIX_FOLDERS = (
    "users/steamuser",
    "Program Files (x86)/Ubisoft/Ubisoft Game Launcher/savegames",
)
SKIP_DIRS = re.compile(
    r"^(temp|dxvk|microsoft|crashdumps|crashes|crashreportclient|cache|caches|cmscache|webcache.*"
    r"|webview2|ebwebview|gpucache|code cache|shadercache|d3dscache|logs|flingtrainer"
    r"|.* backup)$", re.I)  # "My Documents BACKUP" is an old copy left by Proton
SKIP_FILES = re.compile(r"\.(dxvk\.bin|dxvk-cache|ushaderprecache|upipelinecache|log|dmp|tmp)$"
                        r"|^(desktop\.ini|thumbs\.db)$", re.I)


class BackupError(Exception):
    pass


@dataclass
class Game:
    appid: str
    name: str
    roots: dict = field(default_factory=dict)  # name inside the zip -> folder on disk

    def files(self):
        """Yield (name inside the zip, path) for every save file."""
        for root, folder in self.roots.items():
            for current, dirs, names in os.walk(folder):  # does not follow links
                dirs[:] = sorted(d for d in dirs if not SKIP_DIRS.match(d))
                for name in sorted(names):
                    path = Path(current, name)
                    if not SKIP_FILES.search(name) and path.is_file() and not path.is_symlink():
                        yield f"{root}/{path.relative_to(folder).as_posix()}", path

    def size(self):
        return sum(path.stat().st_size for _, path in self.files())


# ---------- finding games ----------

def _value(text, key):
    match = re.search(rf'"{key}"\s+"((?:\\.|[^"\\])*)"', text, re.I)
    return re.sub(r"\\(.)", r"\1", match[1]) if match else ""


def _libraries():
    found = {ROOT}
    index = ROOT / "steamapps/libraryfolders.vdf"
    if index.exists():
        for match in re.finditer(r'"path"\s+"((?:\\.|[^"\\])*)"', index.read_text("utf-8")):
            found.add(Path(re.sub(r"\\(.)", r"\1", match[1])))
    return sorted(found)


def _account():
    folders = [f for f in ROOT.glob("userdata/[1-9]*") if (f / "config/localconfig.vdf").exists()]
    return max(folders, key=lambda f: (f / "config/localconfig.vdf").stat().st_mtime, default=None)


def games():
    """Installed games, sorted by name."""
    if not ROOT.is_dir():
        raise BackupError(f"Steam was not found in {ROOT}.")
    account = _account()
    found = {}
    for library in _libraries():
        for manifest in library.glob("steamapps/appmanifest_*.acf"):
            text = manifest.read_text("utf-8", errors="replace")
            appid, name = _value(text, "appid"), _value(text, "name")
            if not appid.isdigit() or not name or NOT_GAMES.match(name):
                continue
            game = Game(appid, name)
            drive = library / "steamapps/compatdata" / appid / "pfx/drive_c"
            for folder in PREFIX_FOLDERS:
                game.roots[f"prefix/{folder}"] = drive / folder
            if account:
                game.roots["cloud"] = account / appid / "remote"
            found[appid] = game
    return sorted(found.values(), key=lambda g: g.name.casefold())


def running(appid):
    """True if Steam is running this game."""
    marker = f"\0AppId={appid}\0".encode()
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if marker in (proc / "cmdline").read_bytes():
                return True
        except OSError:
            pass
    return False


# ---------- backups ----------

def folder_for(base, game):
    """Backup folder of a game. Matched by app id, so a renamed game keeps its backups."""
    for existing in Path(base).glob(f"* ({game.appid})"):
        return existing
    safe = re.sub(r'[/\\:*?"<>|\0]', "-", game.name).strip(". ")
    return Path(base) / f"{safe} ({game.appid})"


def backups(base, game):
    """Backup files of a game, newest first."""
    return sorted(folder_for(base, game).glob("*.zip"), key=lambda p: p.name, reverse=True)


def back_up(base, game, note=""):
    """Write one verified zip. Returns its path, or None if the game has no saves."""
    if running(game.appid):
        raise BackupError("the game is running")
    files = list(game.files())
    if not files:
        return None
    folder = folder_for(base, game)
    folder.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    stem = now.strftime("%Y-%m-%d %H-%M-%S") + (f" {note}" if note else "")
    target = folder / f"{stem}.zip"
    if target.exists():
        raise BackupError("a backup with this name already exists; try again in a second")
    part = target.with_suffix(".part")
    try:
        times = {}
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as archive:
            for name, path in files:
                times[name] = path.stat().st_mtime
                archive.write(path, name)
            archive.writestr(MANIFEST, json.dumps({
                "format": 1, "appid": game.appid, "game": game.name,
                "created": now.isoformat(timespec="seconds"), "modified": times}, indent=1))
        with zipfile.ZipFile(part) as archive:
            bad = archive.testzip()
        if bad:
            raise BackupError(f"the backup could not be verified ({bad})")
        os.replace(part, target)
    finally:
        part.unlink(missing_ok=True)
    return target


def _target(game, name):
    """Where a file from a backup belongs. Refuses anything outside the game's save folders."""
    parts = PurePosixPath(name).parts
    if name.startswith("/") or ".." in parts or "\\" in name:
        raise BackupError(f"the backup contains an unsafe path: {name}")
    for root, folder in game.roots.items():
        if name.startswith(f"{root}/"):
            target = folder / name[len(root) + 1:]
            if not target.resolve().is_relative_to(folder.resolve()):
                raise BackupError(f"the backup would write outside the save folder: {name}")
            return target
    raise BackupError(f"the backup contains an unknown folder: {name}")


def restore(base, game, backup):
    """Return saves to the state in a backup, after backing up the current state.

    Save files that are not in the backup are removed; they stay in the safety backup.
    Returns the safety backup, or None if there was nothing to keep.
    """
    if running(game.appid):
        raise BackupError("the game is running")
    with zipfile.ZipFile(backup) as archive:
        try:
            manifest = json.loads(archive.read(MANIFEST))
            appid, times = manifest["appid"], manifest["modified"]
        except (KeyError, ValueError, TypeError):
            raise BackupError("this is not a Proton Save Backup file") from None
        if appid != game.appid:
            raise BackupError("this backup belongs to another game")
        # Check everything before touching anything.
        plan = {i.filename: _target(game, i.filename) for i in archive.infolist()
                if i.filename != MANIFEST and not i.is_dir()}
        if not plan:
            raise BackupError("the backup is empty")
        if archive.testzip():
            raise BackupError("the backup file is damaged")

        safety = back_up(base, game, "before restore")

        for name, target in plan.items():
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_name(target.name + ".restoring")
            try:
                with archive.open(name) as source, open(part, "wb") as out:
                    shutil.copyfileobj(source, out)
                modified = times.get(name, time.time())
                os.utime(part, (modified, modified))
                os.replace(part, target)
            finally:
                part.unlink(missing_ok=True)
        if safety:
            with zipfile.ZipFile(safety) as kept:
                saved = set(kept.namelist())
            for name, path in list(game.files()):
                if name not in plan and name in saved:
                    path.unlink()
    return safety
