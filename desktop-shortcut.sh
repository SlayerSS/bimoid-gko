#!/bin/sh
# desktop-shortcut.sh install|remove — ярлык Bimoid на рабочих столах пользователей.
SRC=/usr/share/applications/bimoid-gko.desktop
NAME=bimoid-gko.desktop

desktop_dir() {
    home=$1
    dirs="$home/.config/user-dirs.dirs"
    if [ -f "$dirs" ]; then
        line=$(sed -n 's/^XDG_DESKTOP_DIR="\(.*\)"$/\1/p' "$dirs" | head -n 1)
        if [ -n "$line" ]; then
            echo "$line" | sed "s|\$HOME|$home|"
            return
        fi
    fi
    for d in "$home/Рабочий стол" "$home/Desktop"; do
        if [ -d "$d" ]; then
            echo "$d"
            return
        fi
    done
}

# Основной случай — доменные учётки (каталог name@domain, номер далеко за 60000).
# getent passwd их не перечисляет, поэтому обходим /home.
for home in /home/*; do
    [ -d "$home" ] || continue
    uid=$(stat -c %u "$home")
    gid=$(stat -c %g "$home")
    [ "$uid" -ge 1000 ] || continue
    marker="$home/.config/bimoid-gko/desktop-shortcut"
    desk=$(desktop_dir "$home")
    case "$1" in
        install)
            [ -n "$desk" ] || continue
            [ -d "$desk" ] || install -d -o "$uid" -g "$gid" "$desk" || continue
            install -m 0755 -o "$uid" -g "$gid" "$SRC" "$desk/$NAME" || continue
            rm -f "$home/.cache/icon-cache.kcache"
            for d in "$home/.config" "$home/.config/bimoid-gko"; do
                [ -d "$d" ] || install -d -m 0700 -o "$uid" -g "$gid" "$d"
            done
            touch "$marker" && chown "$uid:$gid" "$marker"
            ;;
        remove)
            [ -n "$desk" ] && rm -f "$desk/$NAME"
            rm -f "$home/Рабочий стол/$NAME" "$home/Desktop/$NAME"
            rm -f "$home/.local/share/applications/$NAME"
            rm -f "$home/.config/autostart/$NAME"
            rm -f "$marker"
            ;;
    esac
done
exit 0
