# Windows에서 매일 쓰기

내보내기 없이, 열려 있는 PC 카카오톡 창을 Claude가 읽게 하는 설정입니다. 서버 두 개를 함께 씁니다.

| 이름 | 역할 | 만든 곳 |
|---|---|---|
| `kakaotalk-live` | 열린 대화창 읽기, 받은 파일 저장 | [kakaotalk-win](https://github.com/Kwon-Sungeon/kakaotalk-mcp-win32message) 0.3.0 (비공식, MIT) |
| `kakaotalk-files` | 저장된 PDF·Office·한글 파일 읽기 | 이 폴더의 서버 |

## 1. 준비

1. PowerShell에서 uv를 설치하고 창을 닫았다가 다시 엽니다.

   ```powershell
   winget install --id=astral-sh.uv -e
   ```

2. 이 저장소를 내려받아 압축을 풉니다.
3. `Win+V` 클립보드 기록과 기기 간 동기화를 끕니다. 설정 > 시스템 > 클립보드에 있습니다. 대화를 복사해 읽는 방식이라, 켜 두면 읽은 대화가 기록에 남을 수 있습니다.

## 2. 내려받기 확인

PowerShell에서 실행합니다. 카카오톡이 켜져 있어야 하고, 결과에 `warnings`가 있으면 읽어 봅니다.

```powershell
uvx --from "kakaotalk-win @ https://github.com/Kwon-Sungeon/kakaotalk-mcp-win32message/releases/download/v0.3.0/kakaotalk_win-0.3.0-py3-none-any.whl#sha256=693a201b8d55bff8149b66599e35f50cbd002bb2ccb78983a7d4b7986559cdec" kakaotalk-win status
```

주소 끝의 `sha256`은 코드를 점검한 파일과 같은지 확인하는 값입니다. 파일이 바뀌면 설치가 중단됩니다.

## 3. Claude Desktop에 등록

설정 > 개발자 > 구성 편집에서 아래를 넣습니다. 이미 `mcpServers`가 있으면 그 안에 두 항목만 더합니다. `C:/...` 경로 두 곳을 실제 경로로 바꿉니다. 문서 폴더가 OneDrive에 있으면 `C:/Users/이름/OneDrive/문서/카카오톡 받은 파일`과 같은 꼴입니다.

```json
{
  "mcpServers": {
    "kakaotalk-live": {
      "command": "uvx",
      "args": [
        "--from",
        "kakaotalk-win @ https://github.com/Kwon-Sungeon/kakaotalk-mcp-win32message/releases/download/v0.3.0/kakaotalk_win-0.3.0-py3-none-any.whl#sha256=693a201b8d55bff8149b66599e35f50cbd002bb2ccb78983a7d4b7986559cdec",
        "kakaotalk-win", "mcp"
      ]
    },
    "kakaotalk-files": {
      "command": "uv",
      "args": [
        "run", "--no-dev", "--directory", "C:/저장소/경로/kakaotalk-mcp",
        "kakaotalk-mcp", "C:/Users/이름/Documents/카카오톡 받은 파일"
      ]
    }
  }
}
```

Claude Desktop을 트레이 아이콘에서 완전히 종료한 뒤 다시 엽니다.

## 4. 보내기 도구 차단

`kakaotalk-live`에는 메시지를 보내는 도구도 들어 있습니다. 쓰기 전에 아래 네 개를 차단합니다.

- `kakaotalk_win_send`
- `kakaotalk_win_send_file`
- `kakaotalk_win_create_room`
- `kakaotalk_win_invite`

**Claude Desktop**: 설정의 커넥터(도구 권한) 화면에서 네 도구를 차단으로 바꿉니다. 메뉴 위치는 버전에 따라 다릅니다. 차단 항목이 없으면 "항상 허용"을 누르지 말고 매번 승인을 묻는 상태로 둡니다.

**Claude Code**: 사용자 설정 파일 `~/.claude/settings.json`에 넣습니다.

```json
{
  "permissions": {
    "deny": [
      "mcp__kakaotalk-live__kakaotalk_win_send",
      "mcp__kakaotalk-live__kakaotalk_win_send_file",
      "mcp__kakaotalk-live__kakaotalk_win_create_room",
      "mcp__kakaotalk-live__kakaotalk_win_invite"
    ]
  }
}
```

`kakaotalk_win_open`도 승인을 묻는 상태로 두는 것이 좋습니다. 닫힌 방을 열면 상대에게 읽음으로 표시됩니다.

## 5. 매일 쓰는 법

카카오톡을 켜고 볼 대화방을 창으로 열어 둡니다. 최소화해도 됩니다.

- "최근 3시간 카톡을 방별로 요약해 줘. 닫힌 방은 열지 마."
- "영업팀 방에 올라온 견적서를 저장하고, 그 파일명으로 내용을 읽어서 단가를 정리해 줘."
- "거래처 방에 올라온 사진을 보여 주고 내용을 읽어 줘."

오래된 대화 전체는 [대화 내보내기](README.md#1-대화-내보내기)가 정확합니다.

## 점검 결과와 남은 위험

0.3.0의 배포 파일을 풀어 저장소 코드와 비교하고, 읽기·파일 저장 경로를 중심으로 읽었습니다.

- 외부로 데이터를 보내는 코드, 카카오톡 메모리나 DB를 읽는 코드는 찾지 못했습니다.
- 화면 글자 인식에는 Windows 내장 기능을 PowerShell로 실행합니다.
- 화면 캡처 임시 파일은 응답을 만든 뒤 지웁니다.
- 함께 설치되는 외부 패키지(`mcp` 등)는 점검 범위가 아닙니다.
- 비공식 도구라 [카카오 운영정책](https://talksafety.kakao.com/policy/stability/abnormalusage)에 따른 이용 제한 가능성이 남아 있습니다.
- Claude가 읽은 내용은 Anthropic으로 전송됩니다.
