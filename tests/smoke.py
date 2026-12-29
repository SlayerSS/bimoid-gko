import tempfile, os, time
from pathlib import Path
from unittest.mock import Mock, patch
sandbox = tempfile.TemporaryDirectory()
os.environ["HOME"] = sandbox.name
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from bimoid_gko.app import App, Person, QApplication, SettingsDialog, OwnDialog, MessageSearch, store, files, theme
from bimoid_gko.widgets import tray_icon, use_icon, ICON_KINDS
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QToolButton, QPushButton, QDialog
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
assert not d.autologin.isChecked() and not d.enter_sends.isChecked()
for name in ["away_enabled","lock_status","quiet_popups","on_top","known_only",
             "inactive_only","popup_typing","send_typing","sound_online","sound_offline"]:
    assert d.options[name].isChecked(), name
assert d.numbers["recent_count"].value()==6
d.options["popup_typing"].setChecked(False)
d.reset_options()
assert d.options["popup_typing"].isChecked()
d.notify.setCurrentIndex(1)
d.tabs.setCurrentIndex(2)
d.show()
QTest.qWait(80)
if os.getenv("BIMOID_PREVIEW"):
    d.grab().save("../settings.png")
buttons = {btn.text(): btn for btn in d.findChildren(QPushButton) if btn.parent() is d}
assert set(buttons)=={"Отмена", "Применить"}, buttons
buttons["Применить"].click()
assert d.result()==QDialog.Accepted and not d.isVisible()
a.apply_settings(d)
d.show()
d.notify.setCurrentIndex(2)
buttons["Отмена"].click()
assert d.result()==QDialog.Rejected and not d.isVisible()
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
a.cfg.update(notify=True,notify_persistent=False)
a.ev_typing("bob",-1,True)
typing = a.toasts.toasts[-1]
assert typing.typing and "Печатает" in typing.body.text()
a.ev_message("bob",-1,"one",0,1710000001)
first = a.toasts.toasts[-1]
assert not first.typing and first.body.text()=="one"
assert not first.mask().contains(first.rect().topLeft())
image = first.grab().toImage()
assert image.pixelColor(0,0).alpha()==0 and image.pixelColor(100,8).alpha()==255
first.timer.start(500)
QTest.qWait(40)
a.ev_message("bob",-1,"two",0,1710000002)
a.ev_typing("bob",-1,False)
second=a.toasts.toasts[-1]
assert first.isVisible() and first.body.text()=="one"
assert second.isVisible() and second.body.text()=="two"
assert first.geometry().bottom() < second.geometry().top()
QTest.qWait(620)
assert a.toasts.toasts==[second] and second.timer.remainingTime()>5000
a.ev_typing("bob",-1,True)
assert len(a.toasts.toasts)==2
a.ev_typing("bob",-1,False)
assert a.toasts.toasts==[second]
a.mark_read(p.key())
a.history.db.execute("DELETE FROM messages WHERE uid IS NULL")
a.history.db.commit()
a.cfg["notify"]=False
print("notifications and typing OK")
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
a.cfg.update(notify=True, notify_persistent=True, inactive_only=False)
for i in range(6):
    a.notify(Person(str(i),str(i)),"persistent")
assert len(a.toasts.toasts)==6
a.toasts.close_for(None)
assert not a.toasts.toasts
print("volatile and persistent OK")
