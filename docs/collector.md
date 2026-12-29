# SSH 자동 수집기 (`pbx-ops collect`)

정해진 조회 명령을 CM 과 G450·AES·SM·Astra CTI·녹취 서버에 SSH 로 실행해서 결과를 점검 PC 폴더에 저장합니다.
사람이 ASA 에서 하나씩 export 하던 일을 줄이는 것이 목적이고, 저장된 파일은 이후 분석(`sat`)·보고서 채우기(`report`)에 씁니다.

> 상태: v0.2. SAT 는 **sunt 화면 방식**이 기본입니다 (사내 CM 에 ossi 터미널 타입이 없음, 2026-12-10 확인).
> 화면 구조는 사내 CM(SSH 5022, sunt) PuTTY 로그([samples/collect/real/list_station_sunt.log](../samples/collect/real/list_station_sunt.log), 마스킹)로 맞췄고, 그 로그를 재생한 결과가 ASA "export screen capture" 분석 결과와 같습니다(테스트로 확인).
> 실장비 자동 실행은 아직 안 해 봤습니다. 다음 페이지 키(F7)는 사용자 PuTTY 설정(기본값 ESC[n~)과 같은 값입니다.

## 흐름
```
site.ini (점검 PC 에만 보관)
   │  명령 검사: SAT 는 list/display/status 만, 셸은 허용 목록만 (위반 시 접속 전에 중단)
   ▼
SSH 접속 ── SAT 포트(기본 5022): 터미널 타입 sunt → 명령 입력 → 화면 읽기 → 다음 페이지(F7) 반복 → Command: 프롬프트로 끝 판단
        └─ 셸 포트(기본 22): 허용된 조회 명령 실행
   ▼
out/<사이트>/<YYYYMMDD_HHMM>/
   list_station.txt         화면 텍스트 (ASA "export screen capture" 와 같은 모양 → sat·report 에 그대로 사용)
   list_station.sunt.log    받은 원문 (제어 문자 포함, 문제 분석용)
   shell_df_h.txt           셸 명령 출력
   manifest.json            명령별 성공/실패, 레코드 수 (IP·계정 미기록)
```

## 사용법 (윈도우 점검 PC)
```bat
pbx-ops.exe collect --config site.ini --dry-run     REM 접속 없이 실행할 명령만 확인
pbx-ops.exe collect --config site.ini               REM 비밀번호 입력 후 수집
pbx-ops.exe collect --check-ssh                     REM exe 에 SSH 모듈이 들어 있는지 확인
pbx-ops.exe collect --config site.ini --analyze --template 양식.xlsx   REM 수집 → 분석 → 보고서 한 번에
```
- 설정 예시: [samples/collect/site.example.ini](../samples/collect/site.example.ini)
- 비밀번호는 설정 파일에 쓸 수 없습니다(쓰면 오류). 실행 시 입력하거나 `--password-env 변수명`.
- SAT(5022)에서 PIN 을 묻는 계정: 화면은 CM 줄의 'SAT PIN' 칸, 명령은 비밀번호 다음 질문 또는 `--pin-env 변수명`. 묻지 않는 계정이면 빈칸으로 둡니다. 틀리면 다시 보내지 않고 멈춥니다
- 처음 접속하는 장비는 호스트 키 지문을 보여 주고 `yes` 입력 시 설정 파일 옆 `known_hosts` 에 저장합니다.
  `host_key = strict` 면 저장된 키가 없을 때 접속하지 않습니다.
- 명령 하나가 실패해도 나머지는 계속 실행하고, 끝에 실패 목록을 보여 줍니다(종료 코드 1).

### 수집 → 분석 → 보고서 한 번에
- `--analyze`: 수집한 SAT 결과(화면/fields 텍스트)를 분석해 저장 폴더에 `analysis.md`, `analysis.json` 저장.
  맨 위 '항목별 요약'에 인증서도 한 줄 (가장 빠른 만료일, 90일 이내·읽기 실패가 있으면 확인필요)
- `--template 양식.xlsx`: 같은 결과로 점검 보고서 양식을 채워 `저장폴더/점검보고서_YYYYMMDD.xlsx` 로 저장 (원본 양식은 그대로).
  점검 일자 칸이 비어 있으면 수집 날짜를 넣음. `--report-out` 으로 경로 지정, `--mark check` 면 Status 를 ✓ 로
- 백업: 셸 명령에 `ls -l /var/home/ftp/pub/` 를 넣으면 xln_<호스트>_<HHMMSS>_<YYYYMMDD>.tar.gz 중 가장 최근 날짜를 '백업' 한 줄로 (파일명 날짜 기준). 확인필요: 백업 파일 없음, 또는 점검 주기 기준 초과 — `[site] cycle = monthly`(매월, 3개월) | `quarterly`(분기, 6개월). 화면에서는 정기점검 탭·사이트 설정의 '점검 주기'로 고름. 화면 정기점검 탭에도 같은 줄이 나옴
- 양식 파일이 없으면 **접속하기 전에** 멈춤
- 인증서는 아직 보고서 칸과 연결하지 않음 (양식의 인증서 행 확인 후). 상세는 폴더의 `cert_dates.txt`

## 화면에서 쓰기 (`pbx-ops-gui.exe` → 자동 수집 탭)
- [추가]로 사이트 이름·CM 주소·계정·포트·명령을 넣으면 점검 PC 사용자 폴더(`%APPDATA%\pbx-ops\sites\<이름>.ini`)에 저장. 설정 파일을 손으로 만들 필요 없음
- 기본 명령이 채워져 있음 (list station, display alarms, list registered-ip-stations, list trunk-group, status media-gateways, display holiday-table 1, display time, status aes link·cti·interface / server, statapp, almdisplay, tlscertmanage -l, df -h, chronyc sources -v, 백업 폴더 목록). 트렁크는 `status trunk all` 로 전체 조회(아래)
- 변경 명령은 저장 단계에서 거절
- '솔루션별 실행 명령'에서 솔루션마다 실행하는 명령을 봄. CM 은 고칠 수 있고 나머지는 정해져 있음
- 솔루션(CM, G450 자동 찾기, G450, AES, SM, Astra CTI, 녹취)마다 한 줄에 주소·포트·계정·비밀번호를 넣음. SAT PIN 은 CM·CM Standby 줄에만 있음. 비밀번호는 서로 물려쓰지 않음
- 비밀번호·PIN 저장: 윈도우 암호화(DPAPI)로 설정 파일 옆 `<이름>.secrets` 에 저장. 같은 PC 의 같은 윈도우 계정에서만 풀림. 칸을 비우고 저장하면 지워지고, 사이트를 삭제하면 같이 삭제. '설정 파일 직접 선택'으로 연 설정은 저장하지 않음
- [비밀번호 보기]를 누르면 비밀번호·PIN 이 보이고, 다시 누르거나 10초가 지나면 가려짐
- 자동 수집 탭에서 수집할 솔루션을 체크로 고름. 솔루션마다 상태(대기·수집 중·완료·일부 실패·실패)가 나옴
- 일부만 다시 수집하면 나머지는 같은 날 앞 수집의 결과를 새 폴더로 가져옴. 정기점검 탭에는 전체가 들어감. 날짜가 다르면 섞지 않음

## CM 외 장비
사이트 [수정] 창의 '솔루션 추가'에서 종류를 누르고 이름·주소·계정·비밀번호를 넣으면, CM 다음에 차례로 수집합니다. 명령은 종류마다 정해져 있고 바꿀 수 없습니다(`collect/devices.py`).

| 종류 (`type`) | 실행하는 조회 명령 | 결과 파일 |
|---|---|---|
| CM Standby (`cm2`) | `server`, `statapp` | `cm_standby_<이름>.txt` |
| G450 (`g450`) | `show system`, `show mgc`, `show faults` | `g450_<이름>.txt` |
| AES (`aes`) | `swversion`, `statapp` | `aes_<이름>.txt` |
| SM (`sm`) | `swversion`, `statapp` | `sm_<이름>.txt` |
| Astra CTI (`astra`) | `astramprc.sh` / `top -b -n 1`, `free -h`, `df -h` | `astra_<이름>.txt`, `astra_resource_<이름>.txt` |
| 녹취 (`vtm`) | `top -b -n 1`, `free -h`, `df -h`, `last -F reboot`, `ps -ef \| grep -i sql`, `ss -nlpt` | `vtm_<이름>.txt` |

- PuTTY 처럼 대화형으로 접속해 명령을 치고, 프롬프트가 다시 나오면 다음 명령을 보냅니다. 페이지 안내가 나오면 스페이스로 넘깁니다
- 저장 파일의 호스트 이름 자리에는 사이트 설정의 장비 이름이 들어갑니다
- 비밀번호는 장비마다 따로 넣습니다. 명령 버전에서 `--password-env VAR` 를 쓰면 장비 비밀번호는 `VAR_<장비 이름>`, G450 자동 찾기는 `VAR_gateways` 에서 읽습니다
- 한 장비가 실패해도 다음 장비로 넘어갑니다. 장비 종류를 잘못 골라 결과가 읽히지 않으면 실패로 표시합니다
- SMGR 은 웹에서만 점검하므로 수집 대상이 아닙니다
- 상태: 실샘플 출력을 돌려주는 가상 장비로만 시험했습니다. 로그인 화면과 G450 페이지 안내 문구는 실장비에서 확인이 필요합니다

### CM Standby (이중화)
- 솔루션 추가에서 'CM Standby'를 넣으면 그 서버에서는 셸(22)로 `server`, `statapp` 만 실행합니다. SAT 명령은 Active 에서만 실행합니다
- 등록한 뒤 절체될 수 있어, SAT 명령 전에 CM 줄 서버의 `statapp` 으로 역할을 확인합니다(프로세스 대부분이 `UP STANDBY` 면 Standby). 반대로 되어 있으면 SAT·셸 명령은 CM Standby 줄의 서버에서, `server`·`statapp` 은 CM 줄의 서버에서 실행합니다. 이때 SAT PIN 은 CM Standby 줄의 값을 씁니다
- `server`, `statapp` 을 찾지 못하면(command not found) CM 명령 폴더(`/opt/ecs/bin` 등)를 경로에 더해, 그래도 없으면 로그인 셸로 다시 실행합니다. `tlscertmanage -l` 은 CM 에 별칭으로 등록돼 있어 실제 경로(`sudo /opt/ecs/sys/tlscertmanage -l`)로 실행합니다. sudo 가 비밀번호를 물으면 사이트 설정에 넣은 CM 비밀번호를 한 번 보내고, 틀리면 다시 보내지 않고 실패로 표시합니다. CM Active 의 셸 명령도 같습니다. 끝내 없으면 실패로 표시합니다
- 역할을 알 수 없으면 등록한 대로 진행하고 로그에 남깁니다
- 명령 버전의 CM Standby PIN 은 실행 시 입력하거나 `--pin-env VAR` 이면 `VAR_STANDBY` 에서 읽습니다
- 정기점검 표에 'CM Standby' 한 줄이 나옵니다. 프로세스 DOWN, Active·Standby 한 대씩이 아님, 이중화 링크 이상, 결과를 읽지 못함은 확인필요입니다
- 상태: 사내 이중화 CM 에서 수집·판정 확인 (2026-12-28)

### G450 자동 찾기
사이트 [수정] 창에서 'G450 자동 찾기'를 추가하고 게이트웨이 공통 계정·비밀번호를 넣으면 주소를 등록하지 않아도 됩니다(설정 파일: `[gateways] username = …`).
1. CM SAT 에서 `list media-gateway` 를 실행해 주소를 얻습니다 (명령 목록에 없어도 실행)
2. 등록된(Reg y) G450·G430 마다 접속해 `show system`, `show mgc`, `show faults` 를 실행합니다
- 비밀번호는 게이트웨이 전체에 한 칸입니다. 비밀번호가 다른 장비는 'G450'으로 따로 추가하세요(같은 주소는 한 번만 수집)
- 미등록이거나 다른 기종이면 접속하지 않고 '수집 실패'로 표시합니다. 정기점검 표에는 '게이트웨이 등록' 행도 나옵니다

## 중지와 접속 실패
- [중지]: 진행 중인 화면을 취소하고 logoff 한 뒤 멈춥니다. 받은 결과는 폴더에 남지만 정기점검 탭에는 넣지 않습니다
- 접속 실패: 포트마다 한 번만 시도하고(최대 10초) 원인을 한 줄로 보여 줍니다. 로그인 실패는 계정 잠금을 막기 위해 다른 포트로도 다시 시도하지 않습니다

## 정기점검 탭 자동 기입
- 수집이 끝나면 사이트(점검 주기·Astra 목록·등록 양식), 결과 파일, 점검 일자가 정기점검 탭에 들어갑니다
- 나중에 정기점검 탭에서 사이트만 골라도 가장 최근 수집 결과를 불러옵니다. 다른 날 결과는 [수집 결과 열기…]
- 다른 사이트로 바꾸면 앞 사이트의 결과는 빠집니다. 직접 넣은 파일이 있으면 자동으로 섞지 않습니다
- 실패한 명령은 표에 '수집 실패' 행(확인필요)으로 나옵니다
- 점검 문서 입력은 그대로 [보고서 입력 승인…]에서 작업자가 승인한 칸만 들어갑니다

## 트렁크 그룹 전체 조회
그룹 번호를 몰라도 되고, 일부만 뽑을 필요가 없습니다. SAT 명령에 한 줄만 넣습니다.

| 설정에 적는 줄 | 하는 일 |
|---|---|
| `status trunk all` | `list trunk-group` 에서 찾은 모든 그룹에 `status trunk <번호>` 실행 (새 사이트 기본값) |
| `status trunk sip` | SIP 그룹만 (SM 연결 확인) |

- 이 두 줄은 CM 명령이 아니라 수집기가 풀어서 실행하는 표시입니다. CM 에는 `list trunk-group`, `status trunk <번호>` 만 보냅니다
- 멤버 0개 그룹은 건너뜁니다. 이미 조회한 그룹은 다시 조회하지 않습니다
- 한 그룹이 실패해도 다음 그룹으로 넘어갑니다. 두 그룹이 연속 응답 없으면 나머지는 조회하지 않고 실패로 남깁니다
- 정기점검 탭의 '트렁크' 항목을 고르면 그룹별 상태가 비정상, 확인 안 함, 정상 순으로 나옵니다
- 전에 만든 사이트 설정에는 이 줄이 없습니다. 사이트 [수정]의 [빠진 기본 명령 추가]를 누르세요
- `terminal = sunt` 에서만 됩니다. 가상 화면으로 시험했고 실장비에서는 아직 확인하지 않았습니다

## 안전 장치
| 항목 | 내용 |
|---|---|
| SAT 명령 | 첫 단어 `list` / `display` / `status` 만. change·add·remove·busyout·reset·save 등은 설정 단계에서 거부 |
| 셸 명령 | 허용 목록(`server`, `statapp`, `almdisplay`, `tlscertmanage -l`, `df -h` 등). openssl 은 `/etc/opt/ecs/certs`·`/etc/aaa` 의 .crt/.pem 에 조회 옵션만과 일부 접두어(`tail -n <숫자> <경로>`, `cat /etc/...`)만. `; | & > < $ \` ..` 포함 시 거부 |
| 이중 검사 | 설정 검사와 별도로 SAT 세션이 명령 보내기 직전에 한 번 더 검사 |
| 접속 정보 | 레포·결과 파일·manifest 에 남기지 않음. 비밀번호는 윈도우 암호화 파일에만 (명령 버전은 저장 안 함) |
| 데이터 이동 | 결과는 점검 PC 안에만 저장. 외부 전송 기능 없음 |

허용 셸 명령은 `src/pbx_ops/collect/safety.py` 한 곳에서 관리합니다.

## sunt 화면 방식
- 로그인 후 계정에 따라 "Pin: " 질문 → PIN 전송 (사내 CM 로그에서 확인한 순서)
- 이어서 "Terminal Type (...): [513]" 에 `sunt` 응답 → 24행 `Command: ` 프롬프트
- 명령마다 23행 안내가 "press NEXT PAGE to continue"(display alarms 결과는 "NEXT PAGE for next page") 면 그 화면(1~22행)을 저장하고 다음 페이지 키 전송
- 24행에 `Command: ` 가 다시 그려지면 명령 끝. 23행 메시지("Command successfully completed", "... is an invalid entry" 등)로 성공/실패 판단
- 페이지 상한(기본 200)을 넘으면 취소 키(F1)로 중단
- `display alarms` 처럼 결과 전에 조건 입력 화면이 나오면 기본값 그대로 제출 키(F3) 전송
- `Page 1 of 14` 처럼 안내 없이 멈춘 화면은 마지막 쪽까지 넘기고 취소 키(F1)로 나옴. 쪽이 넘어가지 않으면 실패로 표시 (실장비 미확인)
- display alarms 결과의 마지막 쪽("... complete, or PREV PAGE for previous page")은 저장하고 취소 키(F1)로 나옴
- 명령이 오류로 끝나면 친 글자가 명령줄에 남으므로 취소 키(F1)로 지우고 다음 명령을 보냄
- `long` 을 받지 않는 CM 이면 `long` 을 빼고 한 번 더 실행
- 응답이 끊긴 명령에서 받은 원문은 `<명령>_failed.sunt.log` 로 저장 (원인 확인용)
- 명령이 응답 시간을 넘기면 취소 키(F1)로 프롬프트에 돌아온 뒤 다음 명령을 실행. 돌아오지 못하면 남은 명령은 보내지 않고 실패로 표시
- 끝나면 `logoff` → "Proceed With Logoff" 에 `y`
- 설정: `[sat] terminal = sunt`(기본), `next_page_key = esc[18~`(PuTTY 기본 F7), `cancel_key = esc[11~`(F1), `submit_key = esc[13~`(F3). ossi 를 지원하는 장비는 `terminal = ossi`

## 확인 필요
1. 다음 페이지·취소 키 값: 사용자가 PuTTY 기본(ESC[n~)으로 페이지를 넘기므로 같은 값 사용. 실장비 자동 실행에서 안 넘어가면 `next_page_key` 조정
2. 셸 쪽 명령: status summary=`server`, process status=`statapp`, current alarms=`almdisplay` 확인(허용 목록 반영). 인증서: `tlscertmanage -l` 은 CA 경로·issuer 만 나오므로, 목록의 파일마다 `openssl x509 -noout -subject -enddate -in <경로>` 로 만료일을 읽어 `cert_dates.txt` 로 저장(만료일 빠른 순, 90일 이내 '확인필요'). 서버/애플리케이션 인증서는 같은 저장소의 `ID/` 폴더(`ls -l` 로 .crt/.pem 찾기)에서 읽고 '구분'에 ID 로 표시(`*chain*` 은 '체인'). `default.crt` 는 사용하지 않는 기본 인증서라 제외(모든 사이트가 SMGR 발급 인증서를 server.crt 로 사용). dadmin 으로 openssl 조회 가능 확인(사내 CM). 백업 이력 명령은 확인 중

## 테스트
- `tests/test_collect_devices.py`: CM 외 장비 (실샘플 출력을 돌려주는 가상 장비), 중지, 설정, 비밀번호 규칙
- `tests/test_sunt.py`: 화면 해석기, sunt 세션(여러 페이지·한 페이지·오류·페이지 상한·logoff), 분석기 연결 (가상 sunt 스트림 `tests/sunt_fake.py`), 실샘플 로그 재생 → ASA 화면 캡처 샘플과 레코드 일치
- `tests/test_collect.py`: 명령 제한, 설정, OSSI 파싱, 모의 채널로 수집 전체 흐름 (paramiko 없이 실행)
- `tests/test_collect_ssh.py`: 로컬에 띄운 가짜 CM SSH 서버에 paramiko 로 실제 접속, ossi·sunt 둘 다 (paramiko 있을 때만)
