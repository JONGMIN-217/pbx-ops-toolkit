# install_vm.py 자동 수정 (`pbx-ops vmpatch`)

OVA 배포 스크립트(install_vm.py)를 배포 환경(OS·제품·버전)에 맞게 고칠 때, 매번 손으로 하던 수정을 규칙으로 적용합니다.

> 상태: v0.1. **실제 install_vm.py 를 보기 전에 만든 버전입니다.** 시험은 구조만 흉내 낸 가상 파일([samples/vmpatch/virtual/install_vm.py](../samples/vmpatch/virtual/install_vm.py))로 했습니다.
> 특히 Rocky 규칙의 교체 코드(`/sys/class/net` 에서 인터페이스 목록 읽기)는 추정입니다. 현장에서 쓰던 교체 코드가 있으면 규칙 파일로 넘겨 바꿀 수 있습니다.

## 사용법
```bat
pbx-ops.exe vmpatch --list-rules
pbx-ops.exe vmpatch install_vm.py --os rocky --product smgr --version 10.3 --dry-run   REM 바뀔 내용(diff)만 확인
pbx-ops.exe vmpatch install_vm.py --os rocky --product smgr --version 10.3             REM 백업 후 수정
```
- 윈도우 PC 에서 OVA 패키지 안의 install_vm.py 를 고친 뒤 호스트로 올리는 방식이 기본입니다.
  Python 3.9 이상이 있는 리눅스 호스트에서는 `pip install` 후 `vm-patch` 명령으로 같은 일을 할 수 있습니다.
- 수정 전 `install_vm.py.bak-YYYYMMDD_HHMMSS` 백업을 만듭니다.
- 같은 파일에 다시 실행하면 "이미 적용됨"으로 표시하고 아무것도 바꾸지 않습니다.
- 줄바꿈(CRLF/LF)은 원본 그대로 유지합니다.

## 내장 규칙
| id | 조건 | 내용 |
|---|---|---|
| `rocky-ifaces` | `--os rocky` | `get_network_ifaces()` 함수 전체를 `/sys/class/net` 기반 코드로 교체 (교체 코드는 추정) |
| `smgr103-session-timeout` | `--product smgr --version 10.3` (10.3.x 포함) | `setSessionsTimeout(...)` 호출 줄을 `pass  # pbx-ops[...]: 원래 줄` 로 바꿈. 함수 정의부는 그대로 둠 |

## 안전 장치
- 바뀐 줄마다 `pbx-ops[<규칙 id>]` 표시를 남김 → 무엇을 왜 바꿨는지 파일에서 바로 보임, 중복 적용 방지
- 호출이 여러 줄에 걸쳐 있으면 자동으로 고치지 않고 중단
- 수정 후 파이썬 문법 검사에 실패하면 저장하지 않음 (원본이 문법 검사를 통과하는 경우)
- 대상 코드를 찾지 못한 규칙은 "대상 없음"으로 표시하고 종료 코드 1 → 스크립트 버전 차이 확인용

## 규칙 추가·교체 (JSON)
```json
{"rules": [
  {"id": "rocky-ifaces", "kind": "replace_function", "description": "현장 교체 코드",
   "function": "get_network_ifaces", "os": "rocky",
   "replacement": ["def get_network_ifaces():", "    ..."]},
  {"id": "my-rule", "kind": "comment_call", "description": "설명",
   "pattern": "\\bsomeCall\\s*\\(", "product": "smgr", "version": ["10.2", "10.3"]}
]}
```
`pbx-ops.exe vmpatch install_vm.py --rules my_rules.json ...` 내장 규칙과 id 가 같으면 덮어씁니다.

## 필요한 샘플
- 실제 install_vm.py (마스킹) — 함수 이름·호출 형태 확인, Rocky 교체 코드 확인
- 현장에서 손으로 고친 부분이 있으면 고치기 전/후 비교
