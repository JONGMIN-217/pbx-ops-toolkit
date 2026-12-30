# 정기점검 보고서 채우기 (pbx-report-fill)

SAT 출력 파일(과 G450 show 출력)을 분석해서 정기점검 보고서 양식(xlsx)의 해당 칸만 채운 사본을 만든다.

## 사용
```bash
pbx-report-fill --template 양식.xlsx -o 점검결과.xlsx --date 2026-12-09 \
    list_station.txt display_alarms.txt status_trunk.txt

pbx-report-fill --template 양식.xlsx --dry-run *.txt    # 바꿀 칸만 확인
```

## 채우는 칸 (v0.1)
`점검내역` 시트에서 **Commend(F) 열의 글자**로 행을 찾아 **Status(G)** 를 채운다. 양식마다 행 번호가 달라도 된다.

현장 기준 (2026-12-09 사용자 확인)
- Status 는 '정상' 같은 글자 대신 **OK**(기본) 또는 **✓**(`--mark check`)만 쓴다.
- 알람: MAJOR 가 아닌 알람은 보고하지 않는다. MAJOR 도 현장에서 해결하고 보고서에는 쓰지 않는다.
  → MAJOR 가 남아 있으면 알람 칸을 비우고 경고, 해결 후 다시 수집하면 OK (2026-12-28 변경).
- 그 외 항목에 이상이 있으면 칸을 **비워 두고** 화면에 사유를 보여 준다 (사람이 확인 후 작성).

| Commend 열에 있는 글자 | 넣는 출력 | 이상 없을 때 | 이상 있을 때 |
|---|---|---|---|
| `display alarms` | display alarms | OK | OK + 화면 경고(MAJOR) |
| `status station` | list station (+ list registered-ip-stations) | OK | 비워 둠 + 화면 사유 |
| `list trunk-group` | status trunk (list trunk-group 만 있으면 비워 둠) | OK | 비워 둠 + 화면 사유 |
| `test singnaling-group` (SM Link) | list trunk-group + status trunk 의 SIP 그룹 | 모두 in-service 면 OK (사용자 12-28) | 비워 둠 + 화면 사유. 일부 그룹만 확인했으면 비워 두고 확인필요 |
| `list media-gateway` | status media-gateways | OK (busy-out·MINOR 알람은 참고) | 링크 down·MAJOR 면 비워 둠 + 화면 사유 |
| `show faults` (양식 오타 `show faluts` 도 찾음) | G450 CLI 출력 (show system/mgc/faults, 여러 대 가능) | OK | 한 대라도 미등록·링크 down·활성 고장·ALM LED 켜짐이면 비워 둠 + 화면 사유 |

| `status health` | status health | OK | 점유율 80% 이상이면 비워 둠 (busy-out·과부하 기록은 참고) |
| `list configuration software` | list configuration software long | OK | 메모리·디스크 버전/번역 다름, 두 번째 사본 good 아님 → 비워 둠 |
| `test license` | test 결과 화면 (TEST RESULTS, `LIC-ERR 1484 PASS`) | OK | PASS 아니면 비워 둠 + 화면 사유 |
| `display errors`, `list history` | display alarms (사용자 기준 12-23: 알람에 이상 없으면 OK) | OK | 미해결 MAJOR 알람이 있으면 비워 둠 |
| `chronyc sources` (NTP 행) | chronyc sources -v (CM·파일 서버 셸) | 동기화 중(`*`)인 서버가 있으면 OK | 없거나 최근 응답이 없으면 비워 둠 + 화면 사유 |
| `display capacity` (License 3행) | display capacity | Status 칸의 `U ( ) A ( ) Limited ( )` 에 사용·가용·한도 | 한도 90% 이상이면 값은 넣고 화면에 경고 |

License 3행은 Commend 가 모두 `#display capacity` 라 **설명(E) 칸**으로 구분한다.
- `License Station` → TOTAL LICENSED CAPACITY 의 `Station Capacity` (사용자 확인 2026-12-17)
- `Ip Stations` → CONCURRENT USAGE COUNTS 의 `IP Stations`
- `Logged-In ACD Agents` → `Logged-In ACD Agents`

양식의 Limited 값(사이트별로 미리 적힌 숫자)과 실제 한도가 다르면 실제 값으로 바꾸고 화면에 알린다. U 칸에 이미 숫자가 있으면 건드리지 않는다.

NTP 행은 CM 행과 파일 서버 행이 따로 있다. 파일 이름에 `파일서버` 또는 `file_server` 가 있으면 파일 서버 행, 없으면 CM 행에 넣는다.
파일 서버 출력은 반드시 이 이름으로 저장한다. CM 셸과 파일 서버 실출력으로 확인했다(2026-12-29). 한 파일에 두 서버의 출력이 섞이면 확인필요로 둔다.

G450 출력은 SSH 화면 텍스트(프롬프트 `호스트(super)# show ...` 포함)를 그대로 넣으면 된다. 파일 내용으로 자동 구분한다.

- `--remark`: Remark(H) 칸에 요약(내선 25개 (IP 18) 등)도 넣는다. 알람 칸은 항상 비운다.
- `점검 일자` 머리글 아래 칸에 `--date` 값 (비어 있을 때만).
- 표지 시트 `확인일자` 줄: 지난 점검 날짜(숫자)가 들어 있는 칸만 `--date` 날짜로 바꾼다. 빈 칸(고객 확인자가 직접 쓰는 칸)은 그대로. 날짜는 `2026-12-17`·`2026.12.17`·`2026/12/17` 형식, 칸 서식(mm-dd-yy 등)은 양식 그대로
- **이미 값이 있는 칸은 건드리지 않는다.** 해당 출력이 없는 항목도 비워 둔다.

## CTI 시트 (이름에 CTI 가 들어간 시트)
astramprc.sh 출력과 CTI 서버의 `top -n 1 -b`, `free -h`, `df -h` 출력을 넣으면 채운다 (한 파일이든 따로든, 프롬프트 호스트로 짝지음).
사용자 기준(2026-12-21): **Master 열에만 값·IP, Slave 열은 체크만.** Master/Slave 는 astramprc.sh 의 `server` 값으로 구분.

| Commend 열 | Master | Slave |
|---|---|---|
| `top -n 1` | `IDLE : 91.7 %, BUSY : 8.3 %` | - |
| `free -h` | `TOTAL : 3.6 G, USED : 1.5 G` | - |
| `df -h` | 디스크 칸 맨 아래 줄에 / 용량만 (`/ : 9 % ( 33 / 388 G)`), 위 /data·/log 칸은 양식 그대로 (모든 솔루션 공통 기준) | - |
| `astractl.sh status X` | PID 가 있으면 정상 체크. 0 이고 사이트 설정 '0이어도 되는 프로세스'면 비움, 아니면 비우고 화면 경고 | Master 가 정상이면 정상 체크 |
| `vipctl.sh` | Active 체크 + `[ IP ]` (astramprc.sh 의 vip, 없으면 address) | Standby 체크 |

체크박스는 양식의 Wingdings 글자(빈 네모 ¨ → 체크 þ)를 바꾸고 글꼴 서식은 그대로 둔다.
System Occupancy 행은 채우지 않는다 (사용자 12-21: 점유율은 패스). 정기점검 탭 요약만 있다.

## 녹취(VTM) 시트 (이름에 '녹취' 또는 VTM 이 들어간 시트)
녹취 서버에서 양식 Commend 열의 명령을 차례로 실행한 출력(한 파일, 프롬프트로 이어 붙임)을 넣으면 채운다.
`last`·`ss` 명령이나 `ps … sql` 이 들어 있으면 녹취 서버 출력으로 본다 (없으면 CTI 출력으로 처리).
협력업체 시스템이라 사내 실샘플이 없어 가상 샘플(`samples/linux/virtual/vtm_check.txt`)로만 시험했다.

| Commend | Master 칸 |
|---|---|
| `top -n 1` / `free -h` / `df -h` | CTI 시트와 같은 형식 (디스크는 / 만 맨 아래 줄에) |
| `last -F reboot \| head -5` | 비워 둠. 화면 확인 사항에 최근 재기동 시각 |
| `ps -ef \| grep -i sql` | 비워 둠. 확인 사항에 sql 프로세스 (grep 자신 제외) |
| `ss -nlpt` | 비워 둠. 확인 사항에 LISTEN 포트·프로세스 |

재기동·DB·포트 칸에 무엇을 적을지(체크·OK·값)는 사용자 확인 후 정한다. 정기점검 탭 '서버 자원' 상세에도 같은 요약이 붙는다.

## 양식 보존
openpyxl 로 저장하면 양식의 그림(wmf 로고)이 빠지는 문제가 있어, xlsx 안의 해당 시트 XML 셀만 고치고
나머지 파일은 바이트 그대로 복사한다. 원본 양식은 수정하지 않는다(결과는 별도 파일).

## 사이트별 양식 등록과 양식 보호 (사용자 12-22)
점검 문서는 사이트마다 다르므로 미리 등록해 두고 쓴다. 등록한 양식은 절대 고치지 않고, 정해진 칸에만 결과를 넣는다.

```
python -m pbx_ops.report_fill.templates register 사이트이름 양식.xlsx   # 읽기 전용 사본 + 지문(SHA-256)
python -m pbx_ops.report_fill.templates fields 사이트이름              # 입력 가능한 칸 목록
python -m pbx_ops.report_fill --site 사이트이름 --date 2026-12-22 출력파일들...
```

- 저장 위치: `%APPDATA%\pbx-ops\templates\<사이트>\` (점검 PC 에만, 레포에 넣지 않음)
- 쓸 때마다 지문을 다시 확인해, 등록 뒤 바뀐 양식은 쓰지 않는다.
- 입력 가능한 칸(`report_fill/fields.py`): 점검내역 항목 행(구분 열 A/U)의 Status·Remark 칸과 점검 일자,
  표지 확인일자(이미 날짜가 있는 칸), CTI·녹취 시트 항목 행의 Master/Slave 칸. 칸 종류는 결과(OK/✓)·계산 값·체크·Remark·날짜.
- 쓰기 전에 목록 밖 칸은 버리고, 쓴 뒤에는 결과 파일을 양식과 비교해 목록 밖이 하나라도 다르면 결과 파일을 지운다
  (`report_fill/guard.py`). `--template` 으로 직접 준 양식에도 같은 보호가 걸린다.

## 승인 화면 (정기점검 탭 → [보고서 입력 승인…])
프로그램은 입력 가능한 칸마다 넣을 값과 근거(알람 목록, 재기동 이력, 프로세스, 포트 등)를 제안하고,
**작업자가 승인한 칸만** 문서에 넣는다 (`report_fill/review.py`, 화면 `gui/review_dialog.py`).

- 고를 수 있는 값은 정해진 것만 (사용자 결정 12-22): 결과 칸 OK/✓, 체크 칸은 양식의 체크 항목(정상·장애, Active, Standby),
  값·날짜 칸은 출력에서 계산한 값 하나. 직접 입력 칸은 없고, Remark 칸은 승인 화면에서 다루지 않는다.
- 분류: 자동(이상 없음) / 확인필요(MAJOR 알람, 미기동 프로세스, 재기동 이력 등 판단 필요) / 수동(자동 수집 출력이 없는 칸, 육안 점검 등).
- 수동 칸이라도 Commend 의 명령과 이름이 같은 출력 파일이 있으면(자동 수집 파일 이름 규칙: `display errors` → `display_errors.txt`,
  셸 명령은 `shell_` 접두어 허용) 그 원본 앞부분 15줄을 근거로 보여 준다. 판정·자동 승인은 하지 않는다 (구분 칸 '수동(출력)').
  ASA 로 직접 저장할 때도 파일 이름을 명령 이름으로 하면 같은 효과.
- AES·CTI 링크 행: 양식에는 `test …` 로 적혀 있지만 실제로는 test 를 하지 않고 연결 상태만 본다 (사용자 12-28).
  - CTI 행: `status aes cti` 의 모든 링크가 established, Mnt Busy 가 no 면 OK
  - AES 행: `status aes link`·`cti`·`interface` 를 모두 읽었고 이상이 없을 때만 OK. 끊긴 AES 는 link 목록에서 빠지므로
    interface 의 연결 수, cti 의 AES 이름과 맞춰 본다. 하나라도 없으면 비워 두고 이유를 보여 준다
  - 정상 화면은 사내 CM 실출력으로 확인(2026-12-28). 끊긴 화면은 실출력이 없어, 정상 글자와 다르면 모두 확인필요로 둔다
  - 파일 이름은 상관없다. 형식을 읽지 못한 출력은 원본을 근거로 보여 준다
- Server Time 행(`display time`): 자동 수집이 명령을 보내고 받은 PC 시각을 결과 파일 끝에 적어 두고, CM 시각과 차이가 60초 이내면 OK.
  60초는 임시 기준(`cm_sat/rules.py` TIME_LIMIT). ASA 로 저장한 파일은 비교할 시각이 없어 확인필요로 둔다
- Save 행(`save translation all`): 결과가 Success, Error Code 0 이면 OK. 저장 명령이라 자동 수집은 실행하지 않는다.
  작업자가 ASA 로 저장한 결과 파일을 넣었을 때만 판정한다
- [정상 항목 모두 승인] 은 '자동' 칸만 승인한다. 확인필요·수동 칸은 하나씩 고르고 승인.
- 사이트를 고르고 [사이트에 등록] 을 누르면 그 양식이 등록되고, 이후 그 사이트는 등록 양식(지문 확인)을 쓴다.
- 자동 수집 탭의 사이트 추가·수정 창에도 '점검 문서 양식' 줄이 있다: [양식 파일 선택…] / [등록 해제] → [저장] 때 반영.
  사이트 이름을 바꾸면 양식도 새 이름으로 옮기고, 사이트를 지우면 등록 양식도 함께 지운다.
- 저장은 양식 보호(guarded_write)를 거쳐 새 파일로만.

## 데이터 원칙
양식에는 고객사명이 들어 있으므로 레포에 넣지 않는다. 테스트는 같은 열 배치의 일반 양식을 코드로 만들어 쓴다.

## 다음 단계
- 녹취(VTM) 시트 실샘플로 형식 확인
- CTI·녹취 시트

## OK 를 표시하는 기준 (사용자 2026-12-28)
결과를 모두 읽고 정상임을 확인한 항목만 OK 입니다. 정기점검 표와 점검 문서에 같이 적용합니다.
- 명령 실패, 빈 결과, 해석 못 한 줄이 있는 결과, 필요한 명령이 빠진 결과(G450 은 `show system`·`show mgc`·`show faults` 모두, AES·SM 은 `statapp`)는 **확인필요**. 점검 문서 칸은 비워 둠
- 내선은 `list registered-ip-stations` 가 있어야 OK (IP 단말 등록 확인). 트렁크는 모든 그룹의 `status trunk` 가 있어야 OK
- 미해결 MAJOR 알람이 있으면 알람 칸도 비워 둠. 해결 후 다시 수집
- 정상 기준이 없는 명령(`list trunk-group`, `display holiday-table`, `uptime` 등)은 **판정 안 함**. 표에 한 줄로 나오고, 고르면 원문을 보여 줌
- CM `server`(두 서버 하드웨어·프로세스 okay, 이중화 링크 up, MAJOR 없음), `statapp`(모두 UP, 역할 일치), `almdisplay`(MAJOR 없음)는 모두 읽혔을 때만 OK
- 녹취 재기동·포트 칸은 값을 고르지 않고 근거만 보여 줌
