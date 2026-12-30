#!/bin/sh
# Adds Proton Save Backup to the application menu (runs from this folder).
set -e
dir=$(cd "$(dirname "$0")" && pwd)
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$apps"
cat > "$apps/proton-save-backup.desktop" <<END
[Desktop Entry]
Type=Application
Name=Proton Save Backup
Comment=Back up and restore the saves of Steam games
Exec=/usr/bin/python3 "$dir/proton_save_backup.py"
Icon=document-save
Categories=Game;
END
echo "Installed: $apps/proton-save-backup.desktop"
