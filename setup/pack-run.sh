#!/bin/bash
# Собирает Bimoid-ВЕРСИЯ.run: двойной щелчок открывает мастер «Далее».
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
sed -i 's/\r$//' setup/wizard.py setup/pack-run.sh 2>/dev/null || true

rpmfile=$(find "$HOME/rpmbuild/RPMS" -name 'bimoid-gko-*.rpm' -printf '%T@ %p\n' | sort -n | tail -1 | cut -d' ' -f2-)
if [ -z "${rpmfile}" ] || [ ! -f "$rpmfile" ]; then
    echo "RPM не найден" >&2
    exit 1
fi
ver=$(rpm -qp --queryformat '%{VERSION}' "$rpmfile")
rel=$(rpm -qp --queryformat '%{RELEASE}' "$rpmfile")
rel="${rel%%.*}"

stage=$(mktemp -d)
cp -a setup/wizard.py "$stage/setup.py"
cp -a "$rpmfile" "$stage/package.rpm"
tar -C "$stage" -czf "$stage/payload.tar.gz" setup.py package.rpm

downloads="$HOME/Загрузки"
mkdir -p "$downloads"
out="$downloads/Bimoid-${ver}-${rel}.run"
cat > "$out" << 'EOF'
#!/bin/bash
set -euo pipefail
tmp=$(mktemp -d /tmp/bimoid-setup.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
line=$(awk 'BEGIN{n=0} /^__BIMOID_PAYLOAD__$/{n=NR+1; exit} END{print n+0}' "$0")
if [ "$line" -lt 2 ]; then
    echo "Повреждённый пакет установки" >&2
    exit 1
fi
tail -n +"$line" "$0" | tar -xz -C "$tmp"
if ! python3 -c 'import PyQt5.QtWidgets, PyQt5.QtSvg, PyQt5.QtNetwork, sqlite3' 2>/dev/null ||
   ! command -v rpm2cpio >/dev/null || ! command -v cpio >/dev/null; then
    if ! pkexec dnf -y install python3 python3-qt5 rpm cpio; then
        msg="Не удалось получить обязательные пакеты. Проверьте подключение к репозиториям РЕД ОС и права администратора."
        echo "$msg" >&2
        if command -v kdialog >/dev/null; then kdialog --error "$msg"
        elif command -v zenity >/dev/null; then zenity --error --text="$msg"
        fi
        exit 1
    fi
fi
set +e
python3 "$tmp/setup.py" "$tmp/package.rpm"
rc=$?
set -e
exit "$rc"
__BIMOID_PAYLOAD__
EOF
cat "$stage/payload.tar.gz" >> "$out"
chmod 0755 "$out"
rm -rf "$stage"

desk=""
dirs="$HOME/.config/user-dirs.dirs"
if [ -f "$dirs" ]; then
    line=$(sed -n 's/^XDG_DESKTOP_DIR="\(.*\)"$/\1/p' "$dirs" | head -n 1)
    if [ -n "$line" ]; then
        desk=$(printf '%s\n' "$line" | sed "s|\$HOME|$HOME|")
    fi
fi
if [ -z "$desk" ] || [ ! -d "$desk" ]; then
    desk="$HOME/Рабочий стол"
fi
mkdir -p "$desk"
launcher="$desk/Установить Bimoid.desktop"
cat > "$launcher" << EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=Установить Bimoid
GenericName=Мастер установки
Comment=Установка по шагам: Далее, Далее, Готово
Exec=$out
Icon=bimoid-gko
Terminal=false
StartupNotify=true
Categories=Settings;
EOF
chmod 0755 "$launcher"
if command -v gio >/dev/null 2>&1; then
    gio set "$launcher" metadata::trusted true 2>/dev/null || true
fi
echo "RUN $out"
echo "DESKTOP $launcher"
