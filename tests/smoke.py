import tempfile, os, time
from pathlib import Path
from unittest.mock import Mock, patch
sandbox = tempfile.TemporaryDirectory()
os.environ["HOME"] = sandbox.name
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from bimoid_gko.app import App, Person, QApplication, SettingsDialog, OwnDialog, MessageSearch, store, files, theme
from bimoid_gko.widgets import tray_icon, use_icon, ICON_KINDS
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QToolButton
q = QApplication([])
App.boot = lambda self: None
theme.apply(q, "light", "", 10)
a = App(q, False)
with patch("bimoid_gko.app.Session") as session:
    a.start_session("localhost", 1, "demo", "", 0, False)
    session.return_value.start.assert_called_once()
    a.stop_session()
a.state="offline"
a.login = "demo"
a.cfg.update(sound=False, check_updates=False, recent_count=6)
a.tray = Mock()
a.tray.isVisible.return_value = True
p = Person("bob", "Борис")
a.people[p.key()] = p
d = SettingsDialog(a.roster, a.cfg)
assert d.tabs.count() == 8
d.notify.setCurrentIndex(1)
d.tabs.setCurrentIndex(2)
d.show()
QTest.qWait(80)
if os.getenv("BIMOID_PREVIEW"):
    d.grab().save("../settings.png")
a.apply_settings(d)
d.hide()
assert store.Config()["notify_persistent"]
own = OwnDialog(a.roster)
own.fill({"nick":"Борис","email2":"test@example.org"})
assert own.values()["email2"]=="test@example.org"
assert own.values()["nick"] == "Борис"
for kind in ICON_KINDS:
    use_icon(kind)
    assert tray_icon(True).pixmap(24).toImage().pixelColor(12,2).name() == "#00b653"
    assert tray_icon(False).pixmap(24).toImage().pixelColor(12,2).name() == "#092ad6"
print("settings profile icons OK")
a.ev_message("bob",-1,"Привет, ПРИМЕР <b>текст</b>",1,1710000000)
assert p.unread == 1 and a.tray_blink.isActive() and a.tray_green
toast = a.toasts.toasts[-1]
assert not toast.timer.isActive()
if os.getenv("BIMOID_PREVIEW"):
    toast.grab().save("../toast.png")
QTest.qWait(950)
assert not a.tray_green
toast.findChild(QToolButton).click()
assert p.unread and not a.toasts.toasts
a.mark_read(p.key())
assert not a.tray_blink.isActive() and not a.tray_green
a.cfg["notify_persistent"] = False
a.notify(p,"text")
assert a.toasts.toasts[-1].timer.isActive()
a.toasts.close_for(None)
a.cfg["notify"] = False
a.notify(p,"text")
assert not a.toasts.toasts
print("notifications OK")
for i in range(2,421):
    a.history.append("bob",-1,dict(kind="msg",uid=i,text="item",mine=False,t=1710000000+i))
a.history.append("other",-1,dict(kind="msg",uid=500,text="пример",mine=True,t=1710000000))
search = MessageSearch(a)
search.query.setText("пРимер")
QTest.qWait(350)
assert search.results.count()==2, search.results.count()
if os.getenv("BIMOID_PREVIEW"):
    search.show()
    QTest.qWait(120)
    search.grab().save("../search.png")
search.scope.setCurrentIndex(1)
QTest.qWait(350)
assert search.results.count()==1
search.choose()
key, mid = search.hit
a.open_chat(key)
page = a.chat.page(key)
page.show_context(a.history.context(key,mid), mid)
QTest.qWait(150)
assert not page.archive.isHidden()
page.leave_context()
page.reply("ответ")
assert page.input.message_text()=="ответ"
page.populate_replies()
assert page.quick.menu().actions()
print("search 421, replies OK")
a.cfg["contacts_only"]=True
a.ev_message("spam",-1,"blocked",501,1710000000)
assert ("spam",-1) not in a.people
a.cfg.update(contacts_only=False, challenge=True, question="2+3?",answers="5")
a.ev_message("spam",-1,"pending",502,1710000000)
a.ev_message("spam",-1,"5",503,1710000000)
assert a.people[("spam",-1)].unread==1
root = Path(sandbox.name)
for name in ("keep","old","busy"):
    path = root/name
    path.touch()
    os.utime(path,(1,1))
assert files.purge_older(root,1,{str(root/"busy")},[str(root/"busy"),str(root/"old")])==1
assert (root/"keep").exists() and (root/"busy").exists()
print("filter and files OK")
a.cfg.update(challenge=False,history_other=False,recent_count=0)
a.ev_message("temp",-1,"private",602,1710012345)
person = a.people["temp",-1]
assert not a.history.read("temp",-1)
a.open_chat(person.key())
assert a.chat.page(person.key()).empty.isHidden()
a.cfg.update(notify=True, notify_persistent=True)
for i in range(6):
    a.notify(Person(str(i),str(i)),"persistent")
assert len(a.toasts.toasts)==6
a.toasts.close_for(None)
assert not a.toasts.toasts
print("volatile and persistent OK")
