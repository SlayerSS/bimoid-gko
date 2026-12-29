Name:           bimoid-gko
Version:        0.99
Release:        3%{?dist}
Summary:        Клиент Bimoid для Red OS и Astra Linux
License:        LicenseRef-SlayerSS
URL:            https://it.nojabrsk.info/
Source0:        %{name}-%{version}.tar.gz
BuildArch:      noarch
Requires:       python3
Requires:       python3-qt5
Recommends:     qt5-qttranslations
Recommends:     python3-xlib
Recommends:     libXScrnSaver

%description
Клиент мессенджера Bimoid для Red OS и Astra Linux.
Сайт: https://it.nojabrsk.info/
Для ГБУ ЯНАО «ГКО».

Отдельные окна входа, списка контактов и переписки с вкладками,
приём и отправка файлов (напрямую, обратным соединением и через прокси),
всплывающие уведомления, значок у часов со счётчиком непрочитанных,
группы, статусы, история, офлайн-сообщения, поиск пользователей,
автозапуск при входе в систему, ярлык на рабочем столе
и отправка снимка экрана в переписку.
Протокол OBIMP. Распространение разрешено с указанием автора: SlayerSS.

%prep
%setup -q

%build

%install
rm -rf %{buildroot}
mkdir -p %{buildroot}%{_bindir}
mkdir -p %{buildroot}%{_prefix}/lib/bimoid-gko
mkdir -p %{buildroot}%{_datadir}/applications
mkdir -p %{buildroot}%{_datadir}/icons/hicolor/scalable/apps
for size in 16 22 24 32 48 64 128 256; do
    mkdir -p %{buildroot}%{_datadir}/icons/hicolor/${size}x${size}/apps
done
mkdir -p %{buildroot}/etc/xdg/autostart
cp -a bimoid_gko %{buildroot}%{_prefix}/lib/bimoid-gko/
install -m 0755 desktop-shortcut.sh %{buildroot}%{_prefix}/lib/bimoid-gko/desktop-shortcut.sh
install -m 0755 bin/bimoid-gko %{buildroot}%{_bindir}/bimoid-gko
install -m 0644 bimoid-gko.desktop %{buildroot}%{_datadir}/applications/bimoid-gko.desktop
install -m 0644 bimoid-gko.svg %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/bimoid-gko.svg
install -m 0644 bimoid-gko.svg %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/bimoid-gko-yanao.svg
for size in 16 22 24 32 48 64 128 256; do
    install -m 0644 icons/${size}.png %{buildroot}%{_datadir}/icons/hicolor/${size}x${size}/apps/bimoid-gko.png
done
install -m 0644 bimoid-gko-autostart.desktop %{buildroot}/etc/xdg/autostart/bimoid-gko.desktop

%post
/usr/bin/update-desktop-database %{_datadir}/applications &>/dev/null || :
/usr/bin/touch --no-create %{_datadir}/icons/hicolor &>/dev/null || :
/usr/bin/gtk-update-icon-cache -f %{_datadir}/icons/hicolor &>/dev/null || :
%{_prefix}/lib/bimoid-gko/desktop-shortcut.sh install &>/dev/null || :

%preun
if [ $1 -eq 0 ]; then
    %{_prefix}/lib/bimoid-gko/desktop-shortcut.sh remove &>/dev/null || :
fi

%postun
/usr/bin/update-desktop-database %{_datadir}/applications &>/dev/null || :
/usr/bin/touch --no-create %{_datadir}/icons/hicolor &>/dev/null || :
/usr/bin/gtk-update-icon-cache -f %{_datadir}/icons/hicolor &>/dev/null || :

%files
%license LICENSE
%doc README.txt
%{_bindir}/bimoid-gko
%{_prefix}/lib/bimoid-gko
%{_datadir}/applications/bimoid-gko.desktop
%{_datadir}/icons/hicolor/scalable/apps/bimoid-gko.svg
%{_datadir}/icons/hicolor/scalable/apps/bimoid-gko-yanao.svg
%{_datadir}/icons/hicolor/16x16/apps/bimoid-gko.png
%{_datadir}/icons/hicolor/22x22/apps/bimoid-gko.png
%{_datadir}/icons/hicolor/24x24/apps/bimoid-gko.png
%{_datadir}/icons/hicolor/32x32/apps/bimoid-gko.png
%{_datadir}/icons/hicolor/48x48/apps/bimoid-gko.png
%{_datadir}/icons/hicolor/64x64/apps/bimoid-gko.png
%{_datadir}/icons/hicolor/128x128/apps/bimoid-gko.png
%{_datadir}/icons/hicolor/256x256/apps/bimoid-gko.png
/etc/xdg/autostart/bimoid-gko.desktop

%changelog
* Tue Dec 15 2026 SlayerSS - 0.99-2
- Снимок экрана отправляется в переписку одним щелчком
- Пакет для Astra Linux
* Mon Dec 14 2026 SlayerSS - 0.99-1
- Клиент Bimoid для Red OS
- Распространение разрешено с указанием автора
