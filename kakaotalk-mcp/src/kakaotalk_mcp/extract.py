"""첨부파일에서 텍스트나 이미지를 꺼낸다."""

import io
import struct
import zipfile
import zlib
from pathlib import Path
from xml.etree import ElementTree

from PIL import Image, ImageOps

from .parser import decode

IMAGE = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff"}
TEXT = {".txt", ".csv", ".tsv", ".md", ".json", ".xml", ".html", ".htm", ".log", ".ics", ".vcf"}
MAX_FILE = 100 * 1024 * 1024
MAX_UNPACKED = 500 * 1024 * 1024
MAX_EDGE = 1568
MAX_PDF_IMAGES = 5


class Unreadable(Exception):
    """사용자에게 그대로 보여 줄 수 있는 실패 사유."""


def extract(path: Path, page: int = 1, as_images: bool = False) -> tuple[str, list[bytes]]:
    """(텍스트, JPEG 목록)을 돌려준다."""
    suffix = path.suffix.lower()
    if path.stat().st_size > MAX_FILE:
        raise Unreadable("100MB를 넘는 파일은 읽지 않습니다.")
    if suffix in IMAGE:
        with Image.open(path) as image:
            return "", [_jpeg(image)]
    if suffix == ".pdf":
        return _pdf(path, page, as_images)
    if suffix in TEXT:
        return decode(path.read_bytes()), []
    if suffix in {".docx", ".xlsx", ".xlsm", ".pptx", ".hwpx", ".zip"}:
        with zipfile.ZipFile(path) as archive:
            if suffix == ".zip":
                names = [f"{i.filename} ({i.file_size:,} bytes)" for i in archive.infolist()]
                return "압축 파일 목록 (내용을 읽으려면 압축을 푸세요):\n" + "\n".join(names), []
            if sum(i.file_size for i in archive.infolist()) > MAX_UNPACKED:
                raise Unreadable("압축을 풀면 500MB를 넘는 문서라 읽지 않습니다.")
            if suffix == ".hwpx":
                return _hwpx(archive), []
    if suffix == ".docx":
        return _docx(path), []
    if suffix in {".xlsx", ".xlsm"}:
        return _xlsx(path), []
    if suffix == ".pptx":
        return _pptx(path), []
    if suffix == ".hwp":
        return _hwp(path), []
    raise Unreadable(f"{suffix or '확장자 없는'} 형식은 내용 읽기를 지원하지 않습니다.")


def _jpeg(image: Image.Image) -> bytes:
    image = ImageOps.exif_transpose(image)
    image.thumbnail((MAX_EDGE, MAX_EDGE))
    if image.mode != "RGB":
        rgba = image.convert("RGBA")
        image = Image.new("RGB", rgba.size, "white")
        image.paste(rgba, mask=rgba.getchannel("A"))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    return out.getvalue()


def _pdf(path: Path, page: int, as_images: bool) -> tuple[str, list[bytes]]:
    import pypdfium2

    try:
        pdf = pypdfium2.PdfDocument(path)
    except pypdfium2.PdfiumError as error:
        raise Unreadable(f"PDF를 열 수 없습니다. 암호가 있거나 손상된 파일입니다 ({error}).")
    try:
        total = len(pdf)
        if not 1 <= page <= total:
            raise Unreadable(f"{page}쪽이 없습니다. 전체 {total}쪽입니다.")
        if not as_images:
            texts = [pdf[i].get_textpage().get_text_bounded() for i in range(page - 1, total)]
            if any(t.strip() for t in texts):
                body = "\n\n".join(f"--- {i}/{total}쪽 ---\n{t}" for i, t in enumerate(texts, page))
                empty = [str(i) for i, t in enumerate(texts, page) if not t.strip()]
                if empty:
                    body = (
                        f"텍스트가 없는 쪽: {', '.join(empty)} "
                        "(as_images=true와 page로 이미지를 볼 수 있음)\n\n" + body
                    )
                return body, []
        last = min(total, page + MAX_PDF_IMAGES - 1)
        images = []
        for i in range(page - 1, last):
            width, height = pdf[i].get_size()
            scale = MAX_EDGE / max(width, height, 1)
            images.append(_jpeg(pdf[i].render(scale=scale).to_pil()))
        note = f"PDF {page}-{last}쪽을 이미지로 표시합니다. 전체 {total}쪽."
        if last < total:
            note += f" 다음은 page={last + 1}, as_images=true."
        return note, images
    finally:
        pdf.close()


def _table(rows) -> str:
    return "\n".join(" | ".join(cell.text.replace("\n", " ") for cell in row.cells) for row in rows)


def _docx(path: Path) -> str:
    import docx
    from docx.table import Table

    parts = docx.Document(str(path)).iter_inner_content()
    return "\n".join(_table(p.rows) if isinstance(p, Table) else p.text for p in parts)


def _xlsx(path: Path) -> str:
    import openpyxl

    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        lines = []
        for sheet in book.worksheets:
            lines.append(f"--- 시트: {sheet.title} ---")
            for row in sheet.iter_rows(values_only=True):
                if any(v is not None for v in row):
                    lines.append("\t".join("" if v is None else str(v) for v in row))
        return "\n".join(lines)
    finally:
        book.close()


def _pptx(path: Path) -> str:
    import pptx

    def walk(shapes):
        for shape in shapes:
            if hasattr(shape, "shapes"):
                yield from walk(shape.shapes)
            elif shape.has_text_frame:
                yield shape.text_frame.text
            elif getattr(shape, "has_table", False):
                yield _table(shape.table.rows)

    lines = []
    for number, slide in enumerate(pptx.Presentation(str(path)).slides, 1):
        lines += [f"--- 슬라이드 {number} ---", *walk(slide.shapes)]
        if slide.has_notes_slide:
            lines.append("[노트] " + slide.notes_slide.notes_text_frame.text)
    return "\n".join(lines)


def _hwpx(archive: zipfile.ZipFile) -> str:
    sections = [
        n for n in archive.namelist() if n.startswith("Contents/section") and n.endswith(".xml")
    ]
    if not sections:
        raise Unreadable("HWPX 본문을 찾지 못했습니다. 암호가 있거나 손상된 파일입니다.")
    sections.sort(key=lambda n: int("".join(filter(str.isdigit, n)) or 0))
    out = []
    for name in sections:
        for element in ElementTree.fromstring(archive.read(name)).iter():
            tag = element.tag.rsplit("}", 1)[-1]
            if tag == "p":
                out.append("\n")
            elif tag == "t":
                out.append("".join(element.itertext()))
    return "".join(out).strip()


def _hwp(path: Path) -> str:
    import olefile

    if not olefile.isOleFile(str(path)):
        raise Unreadable("HWP 5.0 이전 형식이거나 손상된 파일입니다.")
    with olefile.OleFileIO(str(path)) as ole:
        if not ole.exists("FileHeader"):
            raise Unreadable("HWP 문서가 아닙니다.")
        flags = struct.unpack_from("<I", ole.openstream("FileHeader").read(), 36)[0]
        if flags & 2:
            raise Unreadable("암호가 걸린 HWP 파일입니다.")
        if flags & 4:
            raise Unreadable("배포용(읽기 전용) HWP 파일은 지원하지 않습니다.")
        names = [e[1] for e in ole.listdir() if e[0] == "BodyText" and len(e) == 2]
        names.sort(key=lambda n: int(n.removeprefix("Section")))
        paragraphs = []
        for name in names:
            data = ole.openstream(["BodyText", name]).read()
            if flags & 1:
                inflater = zlib.decompressobj(-15)
                data = inflater.decompress(data, MAX_UNPACKED)
            paragraphs += _hwp_paragraphs(data)
        return "\n".join(paragraphs)


def _hwp_paragraphs(data: bytes) -> list[str]:
    """HWP 5.0 레코드 스트림에서 문단 텍스트(HWPTAG_PARA_TEXT)만 꺼낸다."""
    out, pos = [], 0
    while pos + 4 <= len(data):
        header = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        tag, size = header & 0x3FF, header >> 20
        if size == 0xFFF:
            if pos + 4 > len(data):
                break
            size = struct.unpack_from("<I", data, pos)[0]
            pos += 4
        if tag == 67:
            out.append(_hwp_text(data[pos : pos + size]))
        pos += size
    return out


def _hwp_text(raw: bytes) -> str:
    out, i = bytearray(), 0
    while i + 2 <= len(raw):
        code = raw[i] | raw[i + 1] << 8
        if code >= 32:
            out += raw[i : i + 2]
            i += 2
        elif code in (0, 10, 13) or 24 <= code <= 31:  # 1글자짜리 제어 문자
            if code == 10:
                out += "\n".encode("utf-16-le")
            elif code in (30, 31):
                out += " ".encode("utf-16-le")
            i += 2
        else:  # 표·그림·탭 등은 8글자를 차지한다
            if code == 9:
                out += "\t".encode("utf-16-le")
            i += 16
    return out.decode("utf-16-le", errors="replace")
