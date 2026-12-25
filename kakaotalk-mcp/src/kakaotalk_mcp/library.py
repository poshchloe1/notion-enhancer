"""지정한 폴더 안의 대화 파일과 첨부파일을 찾고 연결한다."""

import os
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .parser import Chat, decode, looks_like_chat, parse

NAME_DATE = re.compile(r"(?<!\d)(20\d{2})[-_.]?(\d{2})[-_.]?(\d{2})(?!\d)")
FILE_PREFIX = re.compile(r"^(?:파일|File) ?: ?")


class NotFound(Exception):
    pass


def nfc(text: str) -> str:
    # macOS는 한글 파일명을 자모로 풀어(NFD) 저장하는 경우가 있다.
    return unicodedata.normalize("NFC", text)


@dataclass
class File:
    id: str
    path: Path
    size: int
    modified: float

    @property
    def name(self) -> str:
        return self.id.rsplit("/", 1)[-1]

    @property
    def date(self) -> tuple[datetime, str]:
        """(날짜, 근거). 파일명에 날짜가 있으면 우선한다."""
        if m := NAME_DATE.search(self.name):
            try:
                return datetime(int(m[1]), int(m[2]), int(m[3])), "파일명"
            except ValueError:
                pass
        return datetime.fromtimestamp(self.modified), "수정일"


class Library:
    def __init__(self, roots: list[Path]):
        self.roots: list[tuple[str, Path]] = []
        for root in roots:
            root = root.expanduser().resolve()
            label = name = nfc(root.name) or "root"
            number = 2
            while label in {used for used, _ in self.roots}:
                label, number = f"{name}~{number}", number + 1
            self.roots.append((label, root))
        self._is_chat: dict[Path, tuple[tuple, bool]] = {}
        self._parsed: dict[Path, tuple[tuple, Chat]] = {}

    def scan(self) -> tuple[dict[str, File], dict[str, File]]:
        """(대화 파일, 첨부파일). 도구는 여기에 나온 파일만 열 수 있다."""
        chats: dict[str, File] = {}
        attachments: dict[str, File] = {}
        seen: set[Path] = set()
        for label, root in self.roots:
            for folder, subfolders, names in os.walk(root):
                subfolders[:] = sorted(d for d in subfolders if not d.startswith("."))
                for name in sorted(names):
                    path = Path(folder, name)
                    if name.startswith((".", "~$")) or path in seen or path.is_symlink():
                        continue
                    seen.add(path)
                    try:
                        stat = path.stat()
                    except OSError:
                        continue
                    key = nfc(f"{label}/{path.relative_to(root).as_posix()}")
                    file = File(key, path, stat.st_size, stat.st_mtime)
                    (chats if self._chat_file(file) else attachments)[key] = file
        return chats, attachments

    def _chat_file(self, file: File) -> bool:
        if file.path.suffix.lower() not in (".txt", ".csv"):
            return False
        stamp = (file.modified, file.size)
        cached = self._is_chat.get(file.path)
        if cached is None or cached[0] != stamp:
            try:
                with file.path.open("rb") as f:
                    head = f.read(16384)
            except OSError:
                return False
            # 잘린 마지막 글자 때문에 인코딩을 잘못 고르지 않도록 줄 단위로 끊는다.
            if len(head) == 16384 and not head.startswith((b"\xff\xfe", b"\xfe\xff")):
                head = head[: head.rfind(b"\n") + 1] or head
            cached = (stamp, looks_like_chat(decode(head)))
            self._is_chat[file.path] = cached
        return cached[1]

    def load(self, file: File) -> Chat:
        stamp = (file.modified, file.size)
        cached = self._parsed.get(file.path)
        if cached is None or cached[0] != stamp:
            cached = (stamp, parse(decode(file.path.read_bytes())))
            self._parsed[file.path] = cached
        return cached[1]

    def title(self, file: File) -> str:
        return self.load(file).title or Path(file.name).stem

    def find_chat(self, chats: dict[str, File], query: str) -> File:
        query = nfc(query.strip())
        if query in chats:
            return chats[query]
        titles = {key: nfc(self.title(file)) for key, file in chats.items()}
        hits = [k for k, t in titles.items() if t == query] or [
            k for k, t in titles.items() if query and query.lower() in t.lower()
        ]
        if len(hits) == 1:
            return chats[hits[0]]
        if hits:
            options = "\n".join(f"- {titles[k]} (chat={k})" for k in hits)
            raise NotFound(f"'{query}'에 해당하는 대화가 여러 개입니다. chat 값으로 지정하세요:\n{options}")
        raise NotFound(f"'{query}' 대화를 찾지 못했습니다. list_chats로 목록을 확인하세요.")


def linked(text: str, by_name: dict[str, list[str]]) -> list[str]:
    """메시지에 적힌 파일명과 이름이 같은 첨부파일의 id."""
    text = nfc(FILE_PREFIX.sub("", text.strip()))
    if len(text) > 4000:
        return []
    parts = dict.fromkeys([text, *(p.strip() for p in re.split(r"[\n,]", text))])
    return [key for part in parts for key in by_name.get(part.lower(), [])]
