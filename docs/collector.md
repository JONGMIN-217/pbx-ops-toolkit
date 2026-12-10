# SSH 자동 수집기 (`pbx-ops collect`)

정해진 조회 명령을 CM 에 SSH 로 실행해서 결과를 점검 PC 폴더에 저장합니다.
사람이 ASA 에서 하나씩 export 하던 일을 줄이는 것이 목적이고, 저장된 파일은 이후 분석(`sat`)·보고서 채우기(`report`)에 씁니다.

> 상태: v0.1. **모의 장비로만 시험했고 실장비 확인 전입니다.** 특히 SAT 세션의 OSSI 응답 형식은 공개 자료 기반 추정입니다.

## 흐름
```
site.ini (점검 PC 에만 보관)
   │  명령 검사: SAT 는 list/display/status 만, 셸은 허용 목록만 (위반 시 접속 전에 중단)
   ▼
SSH 접속 ── SAT 포트(기본 5022): 터미널 타입 ossi → 명령마다 OSSI 요청/응답
        └─ 셸 포트(기본 22): 허용된 조회 명령 실행
   ▼
out/<사이트>/<YYYYMMDD_HHMM>/
   list_station.txt         ASA "export fields to file" 모양(머리 1줄 + 따옴표 CSV)
   list_station.ossi.txt    OSSI 응답 원문 (형식 확인·문제 분석용)
   shell_df_h.txt           셸 명령 출력
   manifest.json            명령별 성공/실패, 레코드 수 (IP·계정 미기록)
```

## 사용법 (윈도우 점검 PC)
```bat
pbx-ops.exe collect --config site.ini --dry-run     REM 접속 없이 실행할 명령만 확인
pbx-ops.exe collect --config site.ini               REM 비밀번호 입력 후 수집
pbx-ops.exe collect --check-ssh                     REM exe 에 SSH 모듈이 들어 있는지 확인
```
- 설정 예시: [samples/collect/site.example.ini](../samples/collect/site.example.ini)
- 비밀번호는 설정 파일에 쓸 수 없습니다(쓰면 오류). 실행 시 입력하거나 `--password-env 변수명`.
- 처음 접속하는 장비는 호스트 키 지문을 보여 주고 `yes` 입력 시 설정 파일 옆 `known_hosts` 에 저장합니다.
  `host_key = strict` 면 저장된 키가 없을 때 접속하지 않습니다.
- 명령 하나가 실패해도 나머지는 계속 실행하고, 끝에 실패 목록을 보여 줍니다(종료 코드 1).

## 안전 장치
| 항목 | 내용 |
|---|---|
| SAT 명령 | 첫 단어 `list` / `display` / `status` 만. change·add·remove·busyout·reset·save 등은 설정 단계에서 거부 |
| 셸 명령 | 허용 목록(`df -h`, `uptime`, `chronyc sources -v` 등)과 일부 접두어(`tail -n <숫자> <경로>`, `cat /etc/...`)만. `; | & > < $ \` ..` 포함 시 거부 |
| 이중 검사 | 설정 검사와 별도로 SAT 세션이 명령 보내기 직전에 한 번 더 검사 |
| 접속 정보 | 레포·결과 파일·manifest 에 남기지 않음. 비밀번호는 메모리에만 |
| 데이터 이동 | 결과는 점검 PC 안에만 저장. 외부 전송 기능 없음 |

허용 셸 명령은 `src/pbx_ops/collect/safety.py` 한 곳에서 관리합니다.

## 확인 필요 (추정 사항)
1. SSH 5022 접속 후 터미널 타입 질문 문구와 `ossi` 응답 가능 여부 (버전별 차이 가능)
2. OSSI 응답의 필드 순서가 ASA "export fields to file" 과 같은지 → 다르면 명령별 필드 ID 매핑 추가
3. 로그오프 시 확인 질문 여부
4. 셸 쪽 실제 사용 명령 목록 (현재는 예시)

필요한 샘플: 사내 테스트 CM 에서 SSH 5022 로 접속해 터미널 타입 `ossi` 로 `list station` 을 실행한 화면(마스킹).

## 테스트
- `tests/test_collect.py`: 명령 제한, 설정, OSSI 파싱, 모의 채널로 수집 전체 흐름 (paramiko 없이 실행)
- `tests/test_collect_ssh.py`: 로컬에 띄운 가짜 CM SSH 서버에 paramiko 로 실제 접속 (paramiko 있을 때만)
