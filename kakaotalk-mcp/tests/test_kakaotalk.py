import asyncio
import struct
import sys
import unicodedata
import zipfile

import docx
import openpyxl
import pptx
import pytest
from mcp import Client, StdioServerParameters
from PIL import Image

from kakaotalk_mcp.extract import _hwp_paragraphs
from kakaotalk_mcp.library import Library
from kakaotalk_mcp.parser import looks_like_chat, parse
from kakaotalk_mcp.server import build

IOS = """홍길동, 김철수 님과 카카오톡 대화
저장한 날짜 : 2024. 3. 17. 오후 11:30

2024년 3월 14일 목요일
2024. 3. 14. 오후 12:05, 홍길동 : 견적서 보냅니다
단가: 확인 부탁
[김철수] [오전 9:00] 붙여 넣은 PC 대화
2024. 3. 14. 오후 7:13, 김철수 : 견적서.pdf

2024년 3월 15일 금요일
2024. 3. 15. 오전 12:01, 김철수 : 사진.jpg
2024. 3. 15. 오전 12:02, 이영희님이 들어왔습니다.
"""
ANDROID = """영업팀 3 카카오톡 대화
저장한 날짜 : 2024년 3월 17일 오후 11:30


2024년 3월 14일 오후 7:12
2024년 3월 14일 오후 7:12, 회원님 : 안녕 : 하세요
"""
PC = """홍길동 님과 카카오톡 대화
저장한 날짜 : 2024-03-17 23:30:00

--------------- 2024년 3월 14일 목요일 ---------------
[홍길동] [오후 7:12] 안녕
2024. 3. 14. 오후 1:00, 남 : 붙여 넣은 모바일 대화
[홍길동 [대표]] [오전 12:30] 대괄호 이름
홍길동님이 나갔습니다.
"""


def rows(text):
    return [(f"{m.time:%Y-%m-%d %H:%M}", m.sender, m.text) for m in parse(text).messages]


def test_ios():
    assert parse(IOS).title == "홍길동, 김철수"
    assert rows(IOS) == [
        ("2024-03-14 12:05", "홍길동",
         "견적서 보냅니다\n단가: 확인 부탁\n[김철수] [오전 9:00] 붙여 넣은 PC 대화"),
        ("2024-03-14 19:13", "김철수", "견적서.pdf"),
        ("2024-03-15 00:01", "김철수", "사진.jpg"),
        ("2024-03-15 00:02", None, "이영희님이 들어왔습니다."),
    ]


def test_android():
    assert parse(ANDROID).title == "영업팀 3"
    assert rows(ANDROID) == [("2024-03-14 19:12", "회원님", "안녕 : 하세요")]


@pytest.mark.parametrize(
    "line",
    [
        "오후 7:12, 2024년 3월 14일, A : hi",
        "March 14, 2024 at 7:12\u202fPM, A : hi",
        "March 14, 2024, 7:12 PM, A : hi",
        "2024. 3. 14. 19:12, A : hi",
    ],
)
def test_mobile_variants(line):
    assert looks_like_chat(line)
    assert rows(line) == [("2024-03-14 19:12", "A", "hi")]


def test_windows():
    assert rows(PC.replace("\n", "\r\n")) == [
        ("2024-03-14 19:12", "홍길동",
         "안녕\n2024. 3. 14. 오후 1:00, 남 : 붙여 넣은 모바일 대화"),
        ("2024-03-14 00:30", "홍길동 [대표]", "대괄호 이름"),
        ("2024-03-14 00:30", None, "홍길동님이 나갔습니다."),
    ]
    english = "--------------- Thursday, March 14, 2024 ---------------\n[A] [7:12 PM] hi"
    assert rows(english) == [("2024-03-14 19:12", "A", "hi")]


def test_mac_csv():
    text = 'Date,User,Message\n2024-03-14 19:12:05,"홍길동","첫 줄\n둘째 ""줄"""\n'
    assert rows(text) == [("2024-03-14 19:12", "홍길동", '첫 줄\n둘째 "줄"')]


def test_plain_text_is_not_a_chat():
    assert not looks_like_chat("회의록\n2024. 3. 14. 회의 내용\n- 안건 : 가격")


def test_hwp_records():
    table = struct.pack("<H", 11) + b"\0" * 12 + struct.pack("<H", 11)
    body = "표".encode("utf-16-le") + table + "뒤\r".encode("utf-16-le")
    record = struct.pack("<I", 67 | len(body) << 20) + body
    long = "가" * 3000
    raw = long.encode("utf-16-le")
    record += struct.pack("<II", 67 | 0xFFF << 20, len(raw)) + raw
    assert _hwp_paragraphs(record) == ["표뒤", long]


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "KakaoTalk"
    root.mkdir()
    (tmp_path / "secret.txt").write_text("비밀")
    (root / "link.txt").symlink_to(tmp_path / "secret.txt")
    (root / "ios.txt").write_text(IOS, encoding="utf-8")
    (root / "pc.txt").write_text(PC, encoding="utf-8-sig")
    (root / "memo.txt").write_bytes("완성형 메모".encode("cp949"))
    Image.new("RGBA", (3000, 100), "red").save(root / "KakaoTalk_20240314_191200123.png")
    Image.new("RGB", (50, 50)).save(root / unicodedata.normalize("NFD", "사진.jpg"))
    Image.new("RGB", (100, 100)).save(root / "견적서.pdf")
    (root / "깨짐.pdf").write_bytes(b"nope")
    (root / "긴글.md").write_text("가" * 40_001, encoding="utf-8")
    (root / "영상.mp4").write_bytes(b"0")
    d = docx.Document()
    d.add_paragraph("앞")
    d.add_table(1, 2).cell(0, 1).text = "칸"
    d.add_paragraph("끝")
    d.save(root / "a.docx")
    book = openpyxl.Workbook()
    book.active.append(["품목", None, 3])
    book.save(root / "a.xlsx")
    deck = pptx.Presentation()
    deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text = "제목"
    deck.save(root / "a.pptx")
    with zipfile.ZipFile(root / "a.hwpx", "w") as z:
        z.writestr("Contents/section0.xml",
                   '<s xmlns:hp="x"><hp:p><hp:run><hp:t>한글</hp:t></hp:run></hp:p>'
                   "<hp:p><hp:run><hp:t>문서</hp:t></hp:run></hp:p></s>")
    return root


def call(target, *calls):
    async def run():
        async with Client(target) as client:
            return [await client.call_tool(name, args) for name, args in calls]

    return asyncio.run(run())


def text(result):
    assert not result.is_error, result
    return result.content[0].text


def test_reading_and_search(folder):
    listing, recent, after, around, hits, day, ambiguous = call(
        build(Library([folder])),
        ("list_chats", {}),
        ("read_messages", {"chat": "김철수", "limit": 2}),
        ("read_messages", {"chat": "KakaoTalk/ios.txt", "after": 0, "limit": 1}),
        ("read_messages", {"chat": "김철수", "around": 1, "limit": 3}),
        ("search_messages", {"query": "견적서 단가"}),
        ("read_messages", {"chat": "김철수", "since": "2024-03-15", "until": "2024-03-15"}),
        ("read_messages", {"chat": "홍길동,"}),
    )
    assert "대화 2개" in text(listing)
    assert "#2 " in text(recent) and "#3 " in text(recent) and "before=2" in text(recent)
    # 파일명이 자모로 풀려 있어도 메시지와 연결된다
    assert "{첨부: KakaoTalk/사진.jpg}" in text(recent)
    assert "{첨부: KakaoTalk/견적서.pdf}" in text(after) and "after=1" in text(after)
    assert [f"#{n} " in text(around) for n in range(4)] == [True, True, True, False]
    assert "1개 중 1개" in text(hits) and "#0 " in text(hits)
    assert "2개 중 2개" in text(day)
    assert not ambiguous.is_error


def test_attachments(folder):
    def read(name, **kw):
        return ("read_attachment", {"attachment": name, **kw})

    by_date, png, nfd, scan, memo, long, rest, word, sheet, deck, hwpx = call(
        build(Library([folder])),
        ("list_attachments", {"since": "2024-03-14", "until": "2024-03-14"}),
        read("KakaoTalk_20240314_191200123.png"), read("사진.jpg"), read("견적서.pdf"),
        read("memo.txt"), read("긴글.md"), read("긴글.md", offset=40_000),
        read("a.docx"), read("a.xlsx"), read("a.pptx"), read("a.hwpx"),
    )
    assert "1개 중 1개" in text(by_date)
    for result in (png, nfd, scan):
        assert not result.is_error and result.content[1].mime_type == "image/jpeg"
    assert "완성형 메모" in text(memo)
    assert "offset=40000" in text(long) and text(rest).endswith("\n가")
    assert "앞\n | 칸\n끝" in text(word)
    assert "품목\t\t3" in text(sheet)
    assert "제목" in text(deck)
    assert "한글\n문서" in text(hwpx)


def test_refusals(folder):
    results = call(
        build(Library([folder])),
        *(("read_attachment", {"attachment": a}) for a in
          ["../secret.txt", "KakaoTalk/../secret.txt", str(folder.parent / "secret.txt"),
           "link.txt", "깨짐.pdf", "영상.mp4"]),
        ("read_messages", {"chat": "없는 대화"}),
        ("read_messages", {"chat": "김철수", "since": "어제"}),
    )
    assert all(r.is_error for r in results)
    assert "비밀" not in str(results)


def test_stdio(folder):
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "kakaotalk_mcp.server", str(folder)]
    )
    (result,) = call(server, ("list_chats", {"query": "김철수"}))
    assert "대화 1개" in text(result)
