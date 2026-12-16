# install_vm.py 자동 수정 (`pbx-ops vmpatch`)

OVA 배포 스크립트(install_vm.py)를 배포 환경(OS·제품·버전)에 맞게 고칠 때, 매번 손으로 하던 수정을 규칙으로 적용합니다.

> 상태: v0.2. `get_network_ifaces()` 교체 코드는 **사내 CM deploy 매뉴얼(KVM) 코드 그대로**입니다.
> 2026-12-16 실제 install_vm.py(CM OVA)로 확인: `get_network_ifaces()`(virsh iface-list 방식)가 교체되고 `os` import 는 원래 있음, 수정 후 문법 검사 통과, 두 번 실행해도 중복 적용 안 됨. 원본은 Avaya 기밀이라 레포에 넣지 않고, 자동 시험은 가상 파일([samples/vmpatch/virtual/install_vm.py](../samples/vmpatch/virtual/install_vm.py))로 합니다.

## 사용법
매뉴얼의 "sudo vi install_vm.py → def get_network 항목 변경" 단계를 대신합니다.

```bat
pbx-ops.exe vmpatch --list-rules
pbx-ops.exe vmpatch install_vm.py --dry-run                        REM CM: 바뀔 내용(diff)만 확인
pbx-ops.exe vmpatch install_vm.py                                  REM CM: 백업 후 수정
pbx-ops.exe vmpatch install_vm.py --product smgr --version 10.3    REM SMGR 10.3: 세션 타임아웃 규칙까지
```
- 윈도우 PC: OVA 에서 install_vm.py 만 꺼내(`tar -xf xxx.ova install_vm.py`, 윈도우 10 이상 기본 포함) 고친 뒤,
  호스트 staging 디렉터리에서 OVA 를 푼 다음 WinSCP 로 덮어쓰기
- 호스트에서 바로: Python 3.9 이상이면 `pip install` 후 `vm-patch install_vm.py` (호스트 Python 버전 확인 필요)
- 수정 전 `install_vm.py.bak-YYYYMMDD_HHMMSS` 백업을 만듭니다.
- 같은 파일에 다시 실행하면 "이미 적용됨"으로 표시하고 아무것도 바꾸지 않습니다.
- 줄바꿈(CRLF/LF)은 원본 그대로 유지합니다.

## 내장 규칙
| id | 조건 | 내용 |
|---|---|---|
| `network-ifaces` | 항상 | `get_network_ifaces()` 함수 전체를 매뉴얼 코드(`os.listdir('/sys/class/net')`, lo 제외)로 교체. 파일에 `import os` 가 없으면 추가 |
| `smgr103-session-timeout` | `--product smgr --version 10.3` (10.3.x 포함) | `setSessionsTimeout(...)` 호출 줄을 `pass  # pbx-ops[...]: 원래 줄` 로 바꿈. 함수 정의부는 그대로 둠 (호출 형태 미확인) |

## 안전 장치
- 바뀐 줄마다 `pbx-ops[<규칙 id>]` 표시를 남김 → 무엇을 왜 바꿨는지 파일에서 바로 보임, 중복 적용 방지
- 호출이 여러 줄에 걸쳐 있으면 자동으로 고치지 않고 중단
- 수정 후 파이썬 문법 검사에 실패하면 저장하지 않음 (원본이 문법 검사를 통과하는 경우)
- 대상 코드를 찾지 못한 규칙은 "대상 없음"으로 표시하고 종료 코드 1 → 스크립트 버전 차이 확인용

## 규칙 추가·교체 (JSON)
```json
{"rules": [
  {"id": "network-ifaces", "kind": "replace_function", "description": "현장 교체 코드",
   "function": "get_network_ifaces", "os": "rocky",
   "replacement": ["def get_network_ifaces():", "    ..."]},
  {"id": "my-rule", "kind": "comment_call", "description": "설명",
   "pattern": "\\bsomeCall\\s*\\(", "product": "smgr", "version": ["10.2", "10.3"]}
]}
```
`pbx-ops.exe vmpatch install_vm.py --rules my_rules.json ...` 내장 규칙과 id 가 같으면 덮어씁니다.

## 필요한 샘플
- 실제 install_vm.py (OVA 안의 파일, 마스킹) — 함수 위치·import 확인
