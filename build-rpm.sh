#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
sed -i 's/\r$//' bimoid_gko/*.py bin/bimoid-gko *.spec *.desktop *.txt *.svg *.sh render_icons.py setup/*.py setup/*.sh 2>/dev/null || true
find bimoid_gko -type d -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true
chmod 0755 bin/bimoid-gko desktop-shortcut.sh
python3 render_icons.py
NAME=bimoid-gko
VER=$(sed -n 's/^Version:[[:space:]]*//p' "${NAME}.spec" | head -1)
rm -rf "/tmp/${NAME}-${VER}"
mkdir -p "/tmp/${NAME}-${VER}/bin"
cp -a bimoid_gko "/tmp/${NAME}-${VER}/"
cp -a bin/bimoid-gko "/tmp/${NAME}-${VER}/bin/"
cp -a "${NAME}.desktop" "${NAME}-autostart.desktop" "${NAME}.svg" desktop-shortcut.sh README.txt LICENSE "/tmp/${NAME}-${VER}/"
cp -a icons "/tmp/${NAME}-${VER}/"
mkdir -p "$HOME/rpmbuild/SOURCES" "$HOME/rpmbuild/SPECS" "$HOME/rpmbuild/BUILD" "$HOME/rpmbuild/RPMS" "$HOME/rpmbuild/SRPMS"
rm -f "$HOME/rpmbuild/SOURCES/${NAME}-${VER}.tar.gz"
tar -C /tmp -czf "$HOME/rpmbuild/SOURCES/${NAME}-${VER}.tar.gz" "${NAME}-${VER}"
cp "${NAME}.spec" "$HOME/rpmbuild/SPECS/"
rpmbuild -bb "$HOME/rpmbuild/SPECS/${NAME}.spec"
find "$HOME/rpmbuild/RPMS" -name "${NAME}-*.rpm" -print
