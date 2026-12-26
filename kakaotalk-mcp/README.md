# kakaotalk-mcp

카카오톡에서 **내보낸 대화**와 **첨부파일**을 Claude가 읽게 하는 MCP 서버입니다. 내 컴퓨터에서 실행되고, 읽기만 합니다. 메시지 전송 기능은 없습니다.

카카오톡에는 개인 대화를 읽는 공식 API가 없어, 공식 기능인 "대화 내보내기" 파일을 사용합니다. 내보낸 시점까지의 대화만 읽을 수 있으므로, 새 대화가 필요하면 다시 내보냅니다. Windows에서 내보내기 없이 매일 쓰려면 [WINDOWS.md](WINDOWS.md)를 보세요.

## 1. 대화 내보내기

내 문서(`Documents`) 아래에 `KakaoTalk` 폴더를 만들고 내보낸 파일을 넣습니다. 하위 폴더도 읽습니다.

| 기기 | 방법 | 첨부파일 |
|---|---|---|
| Windows | 채팅방 메뉴 > 대화 내용 > 내보내기 (`Ctrl+S`) | 채팅방에서 따로 저장한 파일을 같은 폴더에 넣기 |
| Mac | 채팅방 설정에서 대화 내용 저장 (CSV) | 위와 같음 |
| Android | 채팅방 설정 > 대화 내용 내보내기 > 모든 메시지 | 함께 저장됨. 폴더째 컴퓨터로 복사 |
| iPhone | 채팅방 설정 > 대화 내용 내보내기 | 함께 나오지 않은 파일은 따로 저장해 넣기 |

메뉴 이름은 카카오톡 버전에 따라 조금 다릅니다. zip으로 받았다면 압축을 풉니다.

## 2. 설치

[uv](https://docs.astral.sh/uv/getting-started/installation/)를 설치하고 이 저장소를 내려받습니다.

**Claude Desktop**: 설정 > 개발자 > 구성 편집에서 아래 내용을 넣고 앱을 완전히 종료한 뒤 다시 엽니다. 경로 두 곳은 실제 경로로 바꿉니다. Windows에서는 `C:/Users/이름/...`처럼 `/`를 씁니다.

```json
{
  "mcpServers": {
    "kakaotalk": {
      "command": "uv",
      "args": [
        "run", "--no-dev", "--directory", "/저장소/경로/kakaotalk-mcp",
        "kakaotalk-mcp", "/내/문서/KakaoTalk"
      ]
    }
  }
}
```

**Claude Code**:

```sh
claude mcp add --scope user kakaotalk -- uv run --no-dev --directory /저장소/경로/kakaotalk-mcp kakaotalk-mcp /내/문서/KakaoTalk
```

폴더는 여러 개를 이어 적을 수 있습니다. 생략하면 `Documents/KakaoTalk`과 `Documents/카카오톡 받은 파일`을 읽습니다. 내 컴퓨터의 파일을 읽는 서버라 웹이나 휴대폰의 Claude에서는 직접 연결되지 않습니다.

## 3. 사용

"영업팀 대화에서 지난주 내용 요약해 줘", "견적서 파일 찾아서 단가 정리해 줘"처럼 말하면 됩니다.

| 도구 | 역할 |
|---|---|
| `list_chats` | 대화 목록, 기간, 메시지 수 |
| `read_messages` | 기간·보낸 사람별로 대화 읽기 |
| `search_messages` | 전체 또는 특정 대화에서 키워드 검색 |
| `list_attachments` | 파일명·날짜로 첨부파일 찾기 |
| `read_attachment` | 첨부파일 내용 읽기 |

읽을 수 있는 첨부파일: 사진(jpg, png, gif, webp, bmp, tiff), PDF(스캔본은 이미지로 표시), docx, xlsx, pptx, hwp, hwpx, txt, csv 등 텍스트. zip은 목록만 보여 줍니다.

## 한계

- 동영상, 음성, HEIC 사진, 구형 Office(doc, xls, ppt), 암호가 걸린 문서, 배포용 hwp는 읽지 못합니다.
- 메시지와 첨부파일은 파일명이 같을 때만 자동으로 연결됩니다. PC에서 내보낸 대화에는 사진이 "사진"으로만 남아, 날짜로 짐작해야 합니다.
- PC 형식의 여러 줄 메시지 안에 `[이름] [오전 9:00] ...` 꼴의 줄이 있으면 별도 메시지로 인식합니다. 모바일 형식도 마찬가지입니다.

## 개인정보

서버는 네트워크를 쓰지 않으며 지정한 폴더 밖의 파일은 열지 않습니다. 다만 Claude가 도구로 읽은 대화와 첨부파일은 Claude 대화의 일부로 Anthropic에 전송됩니다. 필요한 대화만 폴더에 넣으세요. 내보낸 파일은 이 저장소 안에 두지 마세요.

## 개발

```sh
uv run pytest
```
