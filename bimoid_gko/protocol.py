"""Пакеты протокола OBIMP для клиента Bimoid."""

from __future__ import annotations

import hashlib
import struct

MAGIC = 0x23
HEADER = 17
MAX_PAYLOAD = 8 * 1024 * 1024
PORT = 7023

OBIMP_GROUP = 0x0001
OBIMP_CONTACT = 0x0002
TRANSPORT_ITEM = 0x0003

STATUS_OFFLINE = -1
STATUS_ONLINE = 0
STATUS_INVISIBLE = 1
STATUS_INVISIBLE_ALL = 2
STATUS_FREE = 3
STATUS_HOME = 4
STATUS_WORK = 5
STATUS_LUNCH = 6
STATUS_AWAY = 7
STATUS_NA = 8
STATUS_OCCUPIED = 9
STATUS_DND = 10

STATUS_NAMES = {
    -1: "не в сети",
    0: "в сети",
    1: "невидимый",
    2: "невидимый для всех",
    3: "свободен для чата",
    4: "дома",
    5: "на работе",
    6: "обед",
    7: "отошёл",
    8: "недоступен",
    9: "занят",
    10: "не беспокоить",
}

HELLO_ERRORS = {
    1: "Неверное имя учётной записи",
    2: "Сервис временно недоступен",
    3: "Учётная запись заблокирована",
    4: "Неверный ключ сессии",
    5: "Слишком много клиентов",
    6: "Неверный логин",
    7: "Неверный пароль",
}

BYE_REASONS = {
    1: "Сервер выключается",
    2: "Вход с другого клиента",
    3: "Учётную запись отключили",
    4: "Некорректный номер пакета",
    5: "Некорректный тип пакета",
    6: "Некорректный подтип пакета",
    7: "Некорректный шаг протокола",
    8: "Таймаут",
    9: "Некорректное поле пакета",
    10: "Доступ запрещён",
    11: "Слишком много пакетов",
}

ADD_ERRORS = {
    1: "Неверный тип объекта",
    2: "Неверная группа",
    3: "Слишком длинное имя",
    4: "Неверное имя",
    5: "Уже есть в списке контактов",
    6: "Достигнут предел списка контактов",
    7: "Неверный запрос",
    8: "Некорректные данные контакта",
    9: "Операция недоступна",
}

DEL_ERRORS = {
    1: "Объект не найден",
    2: "Удаление недоступно",
    3: "Группа не пуста",
}

UPD_ERRORS = {
    1: "Объект не найден",
    2: "Неверная группа",
    3: "Слишком длинное имя",
    4: "Неверное имя",
    5: "Такой контакт уже есть",
    6: "Неверный запрос",
    7: "Некорректные данные контакта",
    8: "Операция недоступна",
}

DETAILS_ERRORS = {
    1: "Данные пользователя не найдены",
    2: "Слишком много запросов",
    3: "Сервис временно недоступен",
}

SEARCH_ERRORS = {
    1: "Никого не найдено",
    2: "Некорректный запрос",
    3: "Слишком много запросов",
    4: "Сервис временно недоступен",
}

GENDER = {0: "не указан", 1: "женский", 2: "мужской"}


def u8(n: int) -> bytes:
    return struct.pack(">B", n & 0xFF)


def u16(n: int) -> bytes:
    return struct.pack(">H", n & 0xFFFF)


def u32(n: int) -> bytes:
    return struct.pack(">I", n & 0xFFFFFFFF)


def u64(n: int) -> bytes:
    return struct.pack(">Q", n & 0xFFFFFFFFFFFFFFFF)


def wtld(typ: int, payload: bytes = b"") -> bytes:
    return u32(typ) + u32(len(payload)) + payload


def stld(typ: int, payload: bytes = b"") -> bytes:
    return u16(typ) + u16(len(payload)) + payload


def bex(seq: int, typ: int, sub: int, ident: int, payload: bytes = b"") -> bytes:
    return bytes([MAGIC]) + struct.pack(">IHHII", seq & 0xFFFFFFFF, typ & 0xFFFF, sub & 0xFFFF, ident & 0xFFFFFFFF, len(payload)) + payload


def utf(data: bytes) -> str:
    return data.decode("utf-8", "replace")


def take_u16(data: bytes) -> int | None:
    if len(data) < 2:
        return None
    return struct.unpack(">H", data[:2])[0]


def take_u32(data: bytes) -> int | None:
    if len(data) < 4:
        return None
    return struct.unpack(">I", data[:4])[0]


def take_u64(data: bytes) -> int | None:
    if len(data) < 8:
        return None
    return struct.unpack_from(">Q", data)[0]


def take_time(data: bytes) -> int | None:
    """8 байт: 4 пропускаются, затем секунды Unix. 0x7C52DE80 — пустая дата."""
    if len(data) < 8:
        return None
    value = struct.unpack_from(">I", data, 4)[0]
    if value in (0, 0x7C52DE80):
        return None
    return value


def parse_wtlds(data: bytes) -> dict[int, bytes]:
    out: dict[int, bytes] = {}
    i = 0
    n = len(data)
    while i + 8 <= n:
        typ, ln = struct.unpack_from(">II", data, i)
        i += 8
        if i + ln > n:
            break
        out.setdefault(typ, data[i:i + ln])
        i += ln
    return out


def parse_stlds(data: bytes) -> dict[int, bytes]:
    out: dict[int, bytes] = {}
    i = 0
    n = len(data)
    while i + 4 <= n:
        typ, ln = struct.unpack_from(">HH", data, i)
        i += 4
        if i + ln > n:
            break
        out.setdefault(typ, data[i:i + ln])
        i += ln
    return out


def pop_packet(buf: bytearray) -> tuple[int, int, int, bytes] | None:
    if len(buf) < HEADER:
        return None
    if buf[0] != MAGIC:
        raise ValueError("неверный пакет Bimoid")
    length = struct.unpack_from(">I", buf, 13)[0]
    if length > MAX_PAYLOAD:
        raise ValueError("слишком большой пакет")
    total = HEADER + length
    if len(buf) < total:
        return None
    _seq, typ, sub, ident = struct.unpack_from(">IHHI", buf, 1)
    payload = bytes(buf[HEADER:total])
    del buf[:total]
    return typ, sub, ident, payload


def login_hash(account: str, password: str, key: str) -> bytes:
    first = hashlib.md5(
        account.lower().encode("utf-8") + b"OBIMPSALT" + password.encode("utf-8")
    ).digest()
    return hashlib.md5(first + key.encode("utf-8")).digest()


def pkt_hello(seq: int, account: str) -> bytes:
    return bex(seq, 0x1, 0x1, 0, wtld(0x1, account.encode("utf-8")))


def pkt_login_md5(seq: int, account: str, password: str, key: str) -> bytes:
    body = wtld(0x1, account.encode("utf-8")) + wtld(0x2, login_hash(account, password, key))
    return bex(seq, 0x1, 0x3, 0, body)


def pkt_login_plain(seq: int, account: str, password: str) -> bytes:
    body = wtld(0x1, account.encode("utf-8")) + wtld(0x3, password.encode("utf-8"))
    return bex(seq, 0x1, 0x3, 0, body)


def pkt_empty(seq: int, typ: int, sub: int, ident: int = 0) -> bytes:
    return bex(seq, typ, sub, ident, b"")


def pkt_pong(seq: int) -> bytes:
    return pkt_empty(seq, 0x1, 0x7)


def pkt_ping(seq: int) -> bytes:
    return pkt_empty(seq, 0x1, 0x6)


def pkt_caps(seq: int) -> bytes:
    caps = b"".join(u16(x) for x in (0x1, 0x5, 0x6, 0x7, 0x8, 0xA))
    version = b"".join(u16(x) for x in (1, 0, 0, 1))
    body = (
        wtld(0x1, caps)
        + wtld(0x2, u16(0x1))
        + wtld(0x3, "Bimoid [Red OS]".encode("utf-8"))
        + wtld(0x4, version)
        + wtld(0x5, u16(52))
        + wtld(0x6, "Red OS".encode("utf-8"))
    )
    return bex(seq, 0x3, 0x3, 0, body)


def pkt_avatar_req(seq: int, avatar_hash: bytes, tid: int = -1) -> bytes:
    body = wtld(0x1, avatar_hash)
    if tid >= 0:
        body += wtld(0x1001, u32(tid))
    return bex(seq, 0x6, 0x3, 0, body)


def pkt_avatar_set(seq: int, image_data: bytes, tid: int = -1) -> bytes:
    h = hashlib.md5(image_data).digest()
    body = wtld(0x1, h) + wtld(0x2, image_data)
    if tid >= 0:
        body += wtld(0x1001, u32(tid))
    return bex(seq, 0x6, 0x5, 0, body)


def pkt_avatar_del(seq: int, tid: int = -1) -> bytes:
    body = wtld(0x1, b"")
    if tid >= 0:
        body += wtld(0x1001, u32(tid))
    return bex(seq, 0x6, 0x5, 0, body)


def pkt_status(seq: int, status: int, desc: str = "") -> bytes:
    text = desc.encode("utf-8")
    body = (
        wtld(0x1, u32(status))
        + wtld(0x2, text)
        + wtld(0x3, u32(0))
        + wtld(0x4, text)
    )
    return bex(seq, 0x3, 0x4, 0, body)


def pkt_message(seq: int, uid: int, account: str, text: str, tid: int = -1, report: bool = True) -> bytes:
    body = (
        wtld(0x1, account.encode("utf-8"))
        + wtld(0x2, u32(uid))
        + wtld(0x3, u32(1))
        + wtld(0x4, text.encode("utf-8"))
    )
    if report:
        body += wtld(0x5, b"")
    if tid >= 0:
        body += wtld(0x1001, u32(tid))
    return bex(seq, 0x4, 0x6, 0, body)


def pkt_report(seq: int, account: str, uid: int) -> bytes:
    body = wtld(0x1, account.encode("utf-8")) + wtld(0x2, u32(uid))
    return bex(seq, 0x4, 0x8, 0, body)


def pkt_typing(seq: int, account: str, value: int, tid: int = -1) -> bytes:
    body = wtld(0x1, account.encode("utf-8")) + wtld(0x2, u32(1)) + wtld(0x3, u32(value))
    if tid >= 0:
        body += wtld(0x1001, u32(tid))
    return bex(seq, 0x4, 0x9, 0, body)


def pkt_auth_reply(seq: int, account: str, code: int, tid: int = -1) -> bytes:
    body = wtld(0x1, account.encode("utf-8")) + wtld(0x2, u16(code))
    if tid >= 0:
        body += wtld(0x1001, u32(tid))
    return bex(seq, 0x2, 0xE, 0, body)


def pkt_auth_req(seq: int, account: str, reason: str, tid: int = -1) -> bytes:
    body = wtld(0x1, account.encode("utf-8")) + wtld(0x2, reason.encode("utf-8"))
    if tid >= 0:
        body += wtld(0x1001, u32(tid))
    return bex(seq, 0x2, 0xD, 0, body)


def parse_details(tlds: dict) -> dict:
    def text(key: int) -> str:
        return utf(tlds[key]) if key in tlds else ""

    info = {
        "account": text(2),
        "email_login": text(3),
        "nick": text(4),
        "first": text(5),
        "last": text(6),
        "region": text(8),
        "city": text(9),
        "zip": text(0xA),
        "address": text(0xB),
        "homepage": text(0x10),
        "about": text(0x11),
        "interests": text(0x12),
        "email": text(0x13),
        "email2": text(0x14),
        "home_phone": text(0x15),
        "work_phone": text(0x16),
        "cell_phone": text(0x17),
        "fax": text(0x18),
        "company": text(0x1A),
        "department": text(0x1B),
        "position": text(0x1C),
        "country": take_u16(tlds.get(7, b"")) or 0,
        "language": take_u16(tlds.get(0xC, b"")) or 0,
        "language2": take_u16(tlds.get(0xD, b"")) or 0,
        "gender": tlds[0xE][0] if 0xE in tlds and tlds[0xE] else 0,
        "birthday": take_time(tlds.get(0xF, b"")) or 0,
    }
    info["phone"] = info["cell_phone"] or info["work_phone"] or info["home_phone"]
    return info


def pkt_details_update(seq: int, account: str, info: dict) -> bytes:
    """Сохранение своих данных.

    Номера полей в пакете записи на сервере 2.0.49 на два меньше, чем в ответе
    на запрос сведений. Имя в поле запроса (0x5) для сервера — код страны:
    строка туда рвёт сессию.
    """
    body = wtld(0x1, account.encode("utf-8"))

    def put_text(key: int, value: str) -> None:
        nonlocal body
        body += wtld(key, (value or "").encode("utf-8"))

    put_text(0x2, info.get("nick") or "")
    put_text(0x3, info.get("first") or "")
    put_text(0x4, info.get("last") or "")
    put_text(0x6, info.get("region") or "")
    put_text(0x7, info.get("city") or "")
    put_text(0x8, info.get("zip") or "")
    put_text(0x9, info.get("address") or "")
    put_text(0xE, info.get("homepage") or "")
    put_text(0xF, info.get("about") or "")
    put_text(0x10, info.get("interests") or "")
    put_text(0x11, info.get("email") or "")
    put_text(0x12, info.get("email2") or "")
    put_text(0x13, info.get("home_phone") or "")
    put_text(0x14, info.get("work_phone") or "")
    put_text(0x15, info.get("cell_phone") or "")
    put_text(0x16, info.get("fax") or "")
    put_text(0x18, info.get("company") or "")
    put_text(0x19, info.get("department") or "")
    put_text(0x1A, info.get("position") or "")
    country = int(info.get("country") or 0)
    language = int(info.get("language") or 0)
    language2 = int(info.get("language2") or 0)
    gender = int(info.get("gender") or 0)
    born = int(info.get("birthday") or 0)
    body += wtld(0x5, u16(country))
    body += wtld(0xA, u16(language))
    body += wtld(0xB, u16(language2))
    body += wtld(0xC, u8(gender))
    body += wtld(0xD, struct.pack(">II", 0, born & 0xFFFFFFFF))
    return bex(seq, 0x5, 0x5, 0, body)


def pkt_tp_settings(seq: int, transport_id: int, password: str, host: str, port: int, settings: bytes, ident: int = 0) -> bytes:
    import base64
    secret = base64.b64encode(password.encode("utf-8"))
    body = (
        wtld(0x1, u32(transport_id))
        + wtld(0x2, secret)
        + wtld(0x3, (host or "").encode("utf-8"))
        + wtld(0x4, u32(port))
        + wtld(0x5, settings or b"")
    )
    return bex(seq, 0x8, 0x4, ident, body)


def pkt_tp_manage(seq: int, transport_id: int, code: int, status: int, extra: int = 0, desc: str = "") -> bytes:
    body = (
        wtld(0x1, u32(transport_id))
        + wtld(0x2, u16(code))
        + wtld(0x3, u32(status))
        + wtld(0x4, u32(extra))
        + wtld(0x5, desc.encode("utf-8"))
    )
    return bex(seq, 0x8, 0x6, 0, body)


def pkt_details(seq: int, account: str, ident: int, tid: int = -1) -> bytes:
    body = wtld(0x1, account.encode("utf-8"))
    if tid >= 0:
        body += wtld(0x1001, u32(tid))
    return bex(seq, 0x5, 0x3, ident, body)


def pkt_search(seq: int, account: str = "", nick: str = "", first: str = "", last: str = "", city: str = "", online: bool = False) -> bytes:
    body = b""
    if account:
        body += wtld(0x1, account.encode("utf-8"))
    if nick:
        body += wtld(0x3, nick.encode("utf-8"))
    if first:
        body += wtld(0x4, first.encode("utf-8"))
    if last:
        body += wtld(0x5, last.encode("utf-8"))
    if city:
        body += wtld(0x7, city.encode("utf-8"))
    if online:
        body += wtld(0xE, b"")
    return bex(seq, 0x5, 0x7, 0, body)


def _contact_stlds(account: str, name: str, privacy: int, auth: bool, general: bool, tid: int) -> bytes:
    body = stld(0x2, account.encode("utf-8")) + stld(0x3, name.encode("utf-8")) + stld(0x4, u8(privacy))
    if auth:
        body += stld(0x5, b"")
    if general:
        body += stld(0x6, b"")
    if tid >= 0:
        body += stld(0x1001, u32(tid))
    return body


def pkt_add_contact(seq: int, op_id: int, account: str, name: str, group_id: int, tid: int = -1) -> bytes:
    body = wtld(0x1, u16(OBIMP_CONTACT)) + wtld(0x2, u32(group_id))
    body += wtld(0x3, _contact_stlds(account, name, 0, True, False, tid))
    return bex(seq, 0x2, 0x7, op_id, body)


def pkt_modify_contact(seq: int, op_id: int, item_id: int, account: str, name: str, group_id: int, privacy: int, auth: bool, general: bool, tid: int) -> bytes:
    body = wtld(0x1, u32(item_id)) + wtld(0x2, u32(group_id))
    body += wtld(0x3, _contact_stlds(account, name, privacy, auth, general, tid))
    return bex(seq, 0x2, 0xB, op_id, body)


def pkt_remove_item(seq: int, op_id: int, item_id: int) -> bytes:
    return bex(seq, 0x2, 0x9, op_id, wtld(0x1, u32(item_id)))


def pkt_add_group(seq: int, op_id: int, name: str, parent: int = 0) -> bytes:
    body = wtld(0x1, u16(OBIMP_GROUP)) + wtld(0x2, u32(parent)) + wtld(0x3, stld(0x1, name.encode("utf-8")))
    return bex(seq, 0x2, 0x7, op_id, body)


def pkt_modify_group(seq: int, op_id: int, item_id: int, name: str, parent: int = 0) -> bytes:
    body = wtld(0x1, u32(item_id)) + wtld(0x2, u32(parent)) + wtld(0x3, stld(0x1, name.encode("utf-8")))
    return bex(seq, 0x2, 0xB, op_id, body)


def _uid(unique: bytes) -> bytes:
    return unique[:8].ljust(8, b"\x00")


def pkt_file_ask(seq: int, account: str, unique: bytes, count: int, total: int, name: str, host: str, port: int, proxy_host: str = "", proxy_port: int = 0) -> bytes:
    body = (
        wtld(0x1, account.encode("utf-8"))
        + wtld(0x2, _uid(unique))
        + wtld(0x3, u32(count))
        + wtld(0x4, u64(total))
        + wtld(0x5, name.encode("utf-8"))
    )
    if host and port:
        body += wtld(0x6, host.encode("utf-8")) + wtld(0x7, u32(port))
    if proxy_host and proxy_port:
        body += wtld(0x8, proxy_host.encode("utf-8")) + wtld(0x9, u32(proxy_port))
    return bex(seq, 0x7, 0x3, 0, body)


def pkt_file_answer(seq: int, account: str, unique: bytes, code: int, host: str = "", port: int = 0) -> bytes:
    body = (
        wtld(0x1, account.encode("utf-8"))
        + wtld(0x2, _uid(unique))
        + wtld(0x3, u16(code))
        + wtld(0x4, (host or "").encode("utf-8"))
        + wtld(0x5, u32(port))
    )
    return bex(seq, 0x7, 0x4, 0, body)


def pkt_file_control(seq: int, account: str, unique: bytes, code: int) -> bytes:
    body = (
        wtld(0x1, account.encode("utf-8"))
        + wtld(0x2, _uid(unique))
        + wtld(0x3, u16(code))
    )
    return bex(seq, 0x7, 0x5, 0, body)


def pkt_ft_hello(seq: int, account: str, unique: bytes) -> bytes:
    body = wtld(0x1, account.encode("utf-8")) + wtld(0x2, _uid(unique))
    return bex(seq, 0x7, 0x102, 0, body)


def pkt_ft_header(seq: int, account: str, unique: bytes, size: int, name: str) -> bytes:
    body = (
        wtld(0x1, account.encode("utf-8"))
        + wtld(0x2, _uid(unique))
        + wtld(0x3, u64(size))
        + wtld(0x4, name.encode("utf-8"))
    )
    return bex(seq, 0x7, 0x103, 0, body)


def pkt_ft_reply(seq: int, account: str, unique: bytes, resume: int = 0) -> bytes:
    body = (
        wtld(0x1, account.encode("utf-8"))
        + wtld(0x2, _uid(unique))
        + wtld(0x3, u64(resume))
    )
    return bex(seq, 0x7, 0x104, 0, body)


def pkt_ft_data(seq: int, account: str, unique: bytes, last_file: bool, last_part: bool, data: bytes) -> bytes:
    body = (
        wtld(0x1, account.encode("utf-8"))
        + wtld(0x2, _uid(unique))
        + wtld(0x3, b"\x01" if last_file else b"\x00")
        + wtld(0x4, b"\x01" if last_part else b"\x00")
        + wtld(0x5, data)
    )
    return bex(seq, 0x7, 0x105, 0, body)


def parse_roster(payload: bytes) -> tuple[list[dict], list[dict]]:
    tlds = parse_wtlds(payload)
    blob = tlds.get(1, b"")
    contacts: list[dict] = []
    groups: list[dict] = []
    if len(blob) < 4:
        return contacts, groups
    count = struct.unpack_from(">I", blob, 0)[0]
    pos = 4
    for _ in range(min(count, 100000)):
        if pos + 14 > len(blob):
            break
        typ, item_id, group_id, tlen = struct.unpack_from(">HIII", blob, pos)
        pos += 14
        if pos + tlen > len(blob):
            break
        fields = parse_stlds(blob[pos:pos + tlen])
        pos += tlen
        if typ == OBIMP_CONTACT:
            account = utf(fields.get(0x2, b""))
            name = utf(fields.get(0x3, b"")) or account
            privacy = fields.get(0x4, b"\x00")[:1]
            privacy_b = privacy[0] if privacy else 0
            tid = take_u32(fields[0x1001]) if 0x1001 in fields else -1
            contacts.append({
                "account": account,
                "name": name,
                "group_id": group_id,
                "item_id": item_id,
                "tid": -1 if tid is None else tid,
                "privacy": privacy_b,
                "auth": 0x5 in fields,
                "general": 0x6 in fields,
            })
        elif typ == OBIMP_GROUP:
            groups.append({
                "name": utf(fields.get(0x1, b"")) or "Группа",
                "item_id": item_id,
                "parent_id": group_id,
            })
        elif typ == TRANSPORT_ITEM:
            raw_uuid = fields.get(0x1002, b"")
            contacts.append({
                "kind": "transport",
                "item_id": item_id,
                "group_id": group_id,
                "uuid": raw_uuid.hex(),
                "account": utf(fields.get(0x1003, b"")),
                "name": utf(fields.get(0x1004, b"")) or utf(fields.get(0x1003, b"")) or "Транспорт",
            })
    return contacts, groups


def parse_item_operation(payload: bytes) -> dict | None:
    tlds = parse_wtlds(payload)
    if 1 not in tlds or 2 not in tlds:
        return None
    op = take_u16(tlds[1])
    typ = take_u16(tlds[2])
    item_id = take_u32(tlds.get(3, b"")) or 0
    group_id = take_u32(tlds.get(4, b"")) or 0
    fields = parse_stlds(tlds.get(5, b""))
    info = {"op": op, "type": typ, "item_id": item_id, "group_id": group_id}
    if typ == OBIMP_CONTACT:
        info["account"] = utf(fields.get(0x2, b""))
        info["name"] = utf(fields.get(0x3, b"")) or info["account"]
        raw = fields.get(0x4, b"\x00")
        info["privacy"] = raw[0] if raw else 0
        tid = take_u32(fields[0x1001]) if 0x1001 in fields else -1
        info["tid"] = -1 if tid is None else tid
        info["auth"] = 0x5 in fields
        info["general"] = 0x6 in fields
    elif typ == OBIMP_GROUP:
        info["name"] = utf(fields.get(0x1, b"")) or "Группа"
    return info


def selftest() -> None:
    packet = pkt_hello(0, "Test")
    assert packet[0] == MAGIC
    assert len(packet) == HEADER + 8 + 4
    assert struct.unpack_from(">I", packet, 13)[0] == len(packet) - HEADER
    digest = login_hash("User", "secret", "key")
    assert len(digest) == 16
    assert digest == hashlib.md5(
        hashlib.md5("user".encode() + b"OBIMPSALT" + b"secret").digest() + b"key"
    ).digest()
    account = "ivan".encode()
    name = "Иван".encode()
    st = stld(0x2, account) + stld(0x3, name)
    blob = u32(1) + u16(OBIMP_CONTACT) + u32(7) + u32(0) + u32(len(st)) + st
    contacts, groups = parse_roster(wtld(1, blob))
    assert contacts[0]["account"] == "ivan"
    assert contacts[0]["item_id"] == 7
    assert groups == []
    buf = bytearray(pkt_ping(3))
    got = pop_packet(buf)
    assert got is not None and got[0] == 1 and got[1] == 6 and buf == bytearray()


if __name__ == "__main__":
    selftest()
    print("protocol ok")
