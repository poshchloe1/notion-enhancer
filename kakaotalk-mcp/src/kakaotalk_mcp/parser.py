"""카카오톡 '대화 내보내기' 파일(txt, csv) 파서."""

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime

MONTHS = {
    name: number
    for number, name in enumerate(
        "January February March April May June July August "
        "September October November December".split(),
        1,
    )
}
_MONTH = "|".join(MONTHS)
_KO_DATE = r"(?P<y>\d{4})(?:년|\.) ?(?P<mo>\d{1,2})(?:월|\.) ?(?P<d>\d{1,2})(?:일|\.)"
_EN_DATE = rf"(?P<mon>{_MONTH}) (?P<d>\d{{1,2}}), (?P<y>\d{{4}})"
_TIME = r"(?:(?P<ko>오전|오후) ?)?(?P<h>\d{1,2}):(?P<mi>\d{2})(?: ?(?P<en>AM|PM))?"

# 모바일: 줄마다 날짜와 시간이 모두 있다.
MOBILE = [
    re.compile(rf"^{_KO_DATE},? {_TIME}(?P<rest>[,:] .*|,)?$"),
    re.compile(rf"^{_TIME}, {_KO_DATE}(?P<rest>[,:] .*|,)?$"),
    re.compile(rf"^{_EN_DATE}(?:,| at) {_TIME}(?P<rest>[,:] .*|,)?$"),
]
MOBILE_DIVIDER = re.compile(
    rf"^(?:{_KO_DATE} [월화수목금토일]요일)$|^\w+day, (?:{_MONTH}) \d{{1,2}}, \d{{4}}$"
)
# Windows: 날짜는 구분선에만 있고, 줄에는 이름과 시간만 있다.
PC_MESSAGE = re.compile(rf"^\[(?P<sender>.+?)\] \[{_TIME}\](?: (?P<text>.*))?$")
PC_DIVIDER = re.compile(r"^-{5,} (?P<date>.+?) -{5,}$")
PC_SYSTEM = re.compile(
    r"^.{1,200}(?:님이 (?:들어왔습니다|나갔습니다)|님을 (?:초대했습니다|내보냈습니다)"
    r"|메시지를 가렸습니다)\.?$"
)
SENDER = re.compile(r"^(?P<sender>.+?) :(?: (?P<text>.*))?$")
TITLE = [
    re.compile(r"^(?P<t>.+?) ?님과 카카오톡 대화$"),
    re.compile(r"^(?P<t>.+?) 카카오톡 대화$"),
    re.compile(r"^KakaoTalk Chats with (?P<t>.+)$"),
]
CSV_HEADER = re.compile(r'^"?Date"?,"?User"?,"?Message"?\s*$')


@dataclass
class Message:
    time: datetime
    sender: str | None  # None이면 입장/퇴장 같은 시스템 메시지
    text: str


@dataclass
class Chat:
    title: str | None
    messages: list[Message]


def decode(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp949", errors="replace")


def _clean(line: str) -> str:
    # 일부 기기는 시간과 AM/PM 사이에 폭이 좁은 공백(U+202F)을 넣는다.
    return line.replace("\u202f", " ").replace("\u200e", "")


def _date(m: re.Match) -> date | None:
    parts = m.groupdict()
    month = MONTHS[parts["mon"]] if parts.get("mon") else int(parts["mo"])
    try:
        return date(int(parts["y"]), month, int(parts["d"]))
    except ValueError:
        return None


def _combine(day: date | None, m: re.Match) -> datetime | None:
    hour, minute = int(m["h"]), int(m["mi"])
    half = m["ko"] or m["en"]
    if half in ("오전", "AM") and hour == 12:
        hour = 0
    elif half in ("오후", "PM") and hour < 12:
        hour += 12
    if day is None or hour > 23 or minute > 59:
        return None
    return datetime(day.year, day.month, day.day, hour, minute)


def _mobile_line(line: str) -> tuple[datetime, str | None] | None:
    for pattern in MOBILE:
        if m := pattern.match(line):
            when = _combine(_date(m), m)
            return (when, m["rest"]) if when else None
    return None


def _title(line: str) -> str | None:
    for pattern in TITLE:
        if m := pattern.match(line.strip()):
            return m["t"]
    return None


def looks_like_chat(head: str) -> bool:
    """파일 앞부분만 보고 카카오톡 대화 파일인지 판별한다."""
    lines = [_clean(line) for line in head.splitlines()[:30]]
    if not lines:
        return False
    if CSV_HEADER.match(lines[0]) or any(_title(line) for line in lines[:3]):
        return True
    for line in lines:
        if (m := _mobile_line(line)) and m[1] and SENDER.match(m[1][2:]):
            return True
    return any(PC_DIVIDER.match(x) for x in lines) and any(
        PC_MESSAGE.match(x) for x in lines
    )


def parse(text: str) -> Chat:
    first = text.split("\n", 1)[0]
    if CSV_HEADER.match(first.strip()):
        return _parse_csv(text)
    return _parse_txt(text)


def _parse_csv(text: str) -> Chat:
    messages = []
    # 긴 메시지가 기본 필드 한도(128KB)에 걸리지 않게 한다.
    csv.field_size_limit(10_000_000)
    for row in csv.DictReader(io.StringIO(text, newline="")):
        try:
            when = datetime.fromisoformat((row.get("Date") or "").strip())
        except ValueError:
            continue
        messages.append(
            Message(
                when.replace(tzinfo=None),
                row.get("User") or None,
                (row.get("Message") or "").replace("\r\n", "\n"),
            )
        )
    return Chat(None, messages)


def _parse_txt(text: str) -> Chat:
    title: str | None = None
    messages: list[Message] = []
    # 처음 인식된 형식으로 고정한다. 모바일 대화 안에 PC 형식 대화를
    # 복사해 붙여 넣은 경우(또는 그 반대)를 새 메시지로 오인하지 않기 위해서다.
    mode: str | None = None
    day: date | None = None

    for number, raw in enumerate(text.replace("\r\n", "\n").split("\n")):
        line = _clean(raw)
        if number < 3 and title is None and (found := _title(line)):
            title = found
            continue

        if mode != "mobile" and (m := PC_DIVIDER.match(line)):
            parsed = re.search(_KO_DATE, m["date"]) or re.search(_EN_DATE, m["date"])
            if parsed and (new_day := _date(parsed)):
                mode, day = "pc", new_day
                continue
        if mode == "pc":
            if (m := PC_MESSAGE.match(line)) and (when := _combine(day, m)):
                messages.append(Message(when, m["sender"], m["text"] or ""))
                continue
            if PC_SYSTEM.match(line):
                last = messages[-1].time if messages else None
                same_day = last is not None and last.date() == day
                when = last if same_day else datetime(day.year, day.month, day.day)
                messages.append(Message(when, None, line))
                continue
        else:
            if m := _mobile_line(line):
                when, rest = m
                if rest and rest[2:].strip():
                    mode = "mobile"
                    if s := SENDER.match(rest[2:]):
                        messages.append(Message(when, s["sender"], s["text"] or ""))
                    else:
                        messages.append(Message(when, None, rest[2:]))
                continue  # 내용 없는 시각은 날짜 구분선
            if MOBILE_DIVIDER.match(line):
                continue

        if messages:
            messages[-1].text += "\n" + raw

    for message in messages:
        message.text = message.text.rstrip()
    return Chat(title, messages)
