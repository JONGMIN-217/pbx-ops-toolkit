# PROGRESS

예약 실행이 이어받는 작업 기록. 실행마다 맨 위 "현재 상태"를 갱신하고 "실행 기록"에 한 줄 추가한다.

## 현재 상태
- PR은 작업별로 나눈다 (사용자 지시 2026-12-09). 브랜치: `claude/<작업명>`
  - PR #1~#3, #5~#9, #12 머지 완료 (SAT 분석기, holiday-table, 점검 보고서 채우기, 윈도우 exe, 다중 형식, SSH 수집기 v0.1·v0.2(sunt), install_vm.py 수정 v0.1·v0.2)
- 공통 파일(PROGRESS.md, README.md, pyproject.toml)은 PR끼리 충돌할 수 있음 → 먼저 머지된 쪽 기준으로 나머지 PR에 main 을 merge 해서 해결
- 다음 실행이 할 일: 아래 "다음 할 일" 맨 위부터 1건
- ★ 방향: 앞으로의 작업은 모두 윈도우 프로그램으로 → 아래 '화면(GUI) 프로그램 — 최우선' 절 순서를 따른다

## 백로그 (우선순위 순)
1. CM SAT 출력(list/status 명령) 분석기 — v0.1 + 실샘플(list station, display alarms) 보정 완료
2. 정기점검 결과 → 점검 보고서 양식(엑셀) 채우기 도구 — 양식 수령(2026-12-09). 양식은 고객사명 포함이라 레포에 넣지 않고 실행 시 경로로 받음
3. ✅ G450·AES·SM 상태 출력 요약기 — G450 show system(PR #31)·show mgc·show faults(PR #32), AES·SM swversion·statapp(PR #34). 모두 정기점검 탭에 합침
4. ~~KVM VM 생성 명령(virt-install) 생성기~~ 제외 (사용자 12-15: VM 은 install_vm.py 또는 Cockpit 으로 생성). 배포 입력값 사전 검사는 PR #28 로 완료

### 추가 후보 (사용자 실무 목록, 2026-12-09 추가. 고객사명은 일반화)
- A. ✅ v0.1 완료 (PR #2) **CM holiday-table 입력값 생성기** ★효과 큼: 공휴일 목록 → 주말 낀 연속일을 기간으로 묶어 테이블 한도(15줄) 이내로 출력. 여러 고객사에서 반복 (손으로 13줄로 묶은 사례 있음)
- B. **install_vm.py 자동 수정 스크립트** ★효과 큼: OVA 배포 스크립트를 OS/버전별 규칙으로 일괄 수정. 알려진 규칙: Rocky Linux에서 `get_network_ifaces()` 교체, SMGR 10.3에서 `setSessionsTimeout` 호출 주석 처리. 백업 생성·변경 diff 출력·멱등성 필수
- C. **IVR 공휴일 ivr_conf.ini 갱신 도구**: 날짜 붙은 백업 파일명 생성 → 공휴일 줄 추가 → 형식 검사. 3개 사이트 반복 (A의 공휴일 목록 재사용)
- D. **배포 입력값 사전 검사** (✅ PR #28 VM 배포 탭 '배포 전 검사'): 디스크 여유 공간(64GB 중 56GB 사용으로 배포 실패 사례), DNS 0.0.0.0 금지(SMGR 검증 실패 사례), CM 이중화 상대 IP에 호스트 IP 입력 실수 검출, VM별 브리지·대역 대조(관리용 VM이 다른 브리지에 붙어 통신 불가 사례)
- E. ✅ **Astra CTI 프로세스 점검 판정** (PR #33): 사이트별 0 허용 목록
### 입력 형식·자동 수집 (사용자 요청 2026-12-09)
- F. **입력 형식 자동 판별 + 다중 형식 파서**: 지금은 ASA(Avaya Site Administration) Report의 "export screen capture to file"(화면 그대로, 80열, CRLF, "Voice System name:" 머리) 기준.
  "export fields to file", "export data" 형식도 같은 분석기로 처리. 파일 내용으로 형식을 판별해 공통 레코드(dict)로 변환 → 판정·보고서 코드는 그대로 재사용
  - ✅ 샘플 받음(2026-12-09): 같은 명령을 fields / export data 형식으로 → PR #6 에서 반영 완료
- G. **자동 수집 도구 (사용자 PC/사내망에서 실행)**: 사람이 뽑지 않아도 정해진 명령 출력을 모아 분석기·보고서 채우기까지 연결
  - 사용자 환경(2026-12-09 확인): 평소 CM 은 ASA(SAT)와 웹으로 작업, SSH 는 ASA 에서 못 보는 정보가 필요할 때만.
    자동화 경로는 Claude 가 선택 → **SSH 로 통일** (SAT 명령은 SSH 의 SAT 세션, 그 외 정보는 리눅스 셸 명령)
  - 점검 PC: 고객사 대부분 폐쇄망 점검 전용 PC, **Python 미설치**. 원격 점검 사이트만 Python 가능할 수 있음
    → 배포는 **Python 없이 도는 단일 실행 파일(윈도우 .exe, PyInstaller)** 이 기본. Python 있는 곳은 pip 설치도 지원
  - 수집 흐름: 설정 파일(사이트·명령 목록) → SSH 접속 → 조회 명령 실행 → 사이트/날짜 폴더에 저장 → 분석 → 보고서 양식 채우기
  - 안전: list/display/status 등 **조회 명령만 허용**(change/add/remove/busyout 등 차단), 명령 목록은 설정 파일
  - 접속 정보(IP·계정·비밀번호)는 레포에 넣지 않음: 실행 시 입력 또는 점검 PC 로컬 설정 파일
  - 클라우드 작업은 실제 장비에 접속하지 않음 → 수집기는 가상 응답(모의 SSH 세션)으로 테스트
- (제외) 업무 캘린더 동기화: 다른 예약 작업으로 이미 운영 중 / 경비 엑셀 입력: 개인 업무라 이 레포 범위 밖

## 화면(GUI) 프로그램 — 최우선 (사용자 결정 2026-12-11)
- 모든 기능은 `pbx-ops-gui.exe`(tkinter, src/pbx_ops/gui/) 안에서 쓰게 만든다. 새 도구도 탭으로 추가, 합칠 만한 탭은 합친다.
- 확정: 정기점검 탭 = 분석 + 보고서 채우기 한 화면. 점검과 holiday-table 은 같은 프로그램(같이 쓰는 일이 대부분).
- 뼈대: PR #21 (탭 4개, 끌어다 놓기, exe 빌드). 결과는 아직 글자 표.
- 다음 순서:
  1-1. ✅ 최근 CM 백업 날짜 한 줄 (PR #25). ✅ 확인필요 기준 = 점검 주기별(사용자 12-14): 매월 점검 3개월, 분기 점검 6개월 초과. 사이트 설정 `cycle`, 정기점검 탭·사이트 창 '점검 주기' (PR #29)
  1. ✅ 정기점검 결과를 항목별 OK/확인필요 표(Treeview)로, 항목 선택·더블클릭 시 상세 (PR #24, gui/model.py 는 tkinter 없이 시험)
  2. ✅ 자동 수집: 사이트 목록을 프로그램 안에서 추가·수정·삭제 (PR #26, %APPDATA%\pbx-ops\sites\<이름>.ini, 비밀번호는 12-28 부터 윈도우 암호화로 저장, 저장 전 조회 명령 검사)
  3. ✅ holiday: 연도별 공휴일 목록 내장(holiday/builtin.py, 지금은 확인된 2027만) + 추가 휴일 칸, CLI `--year`/`--extra` (PR #27). 2028 은 공식 월력요항 발표(보통 6월) 후 추가
  4. 이후 백로그는 처음부터 탭으로 (합칠 만하면 기존 탭에)
     - ✅ G450 요약: 별도 탭 대신 정기점검 탭에 합침 — show system (PR #31), show mgc·show faults (PR #32)
     - ✅ 배포 전 입력값 검사(후보D) = VM 배포 탭 안 '배포 전 검사' (PR #28). install_vm.py 수정과 한 탭으로 합침.
- 역할: 화면 구성·탭 배치 변경은 화면 스레드, 야간 작업은 엔진 기능 + 탭 연결(새 도구 탭 추가 포함). 둘 다 이 절을 먼저 갱신하고 진행

## 다음 할 일
- ★★ [방향 2026-12-28 사용자] 자동 수집을 모든 솔루션의 기본 입력으로, 정기점검 탭은 수집 결과로 자동 기입. G450·AES·SM·Astra CTI·녹취 구현함(실장비 미확인). 다음: ① 실장비 결과로 보정 (SMGR 은 웹에서만 점검하므로 제외, 사용자 12-28 — 샘플 요청 안 함). 새 장비 종류는 collect/devices.py 의 PROFILES 에 추가
- ★★ [방향 전환 2026-12-22 사용자] 점검 문서 입력을 '작업자 승인' 방식으로: 프로그램이 상세(재기동 이력·알람 등)를 보여 주고, 작업자가 승인하면 OK 등 정해진 답을 문서에 넣음. 점검 문서는 사이트별 등록, 등록 양식은 절대 수정 불가, 정해진 결과 입력만.
  1. ✅ 양식 등록소·입력 칸 목록·양식 보호 (PR #43, CLI 만)
  2. ✅ 승인 화면 (PR #44): 칸마다 제안 값 + 근거 + 승인, 승인한 칸만 guarded_write. 정상 항목 일괄 승인, 확인필요·수동은 개별. 값은 정해진 것만(사용자 12-22 결정: OK/✓·양식 체크 항목·계산 값, 직접 입력 없음, Remark 제외). 정기점검 탭 [사이트에 등록] 으로 양식 등록
  3. ✅ 사이트 설정 창에서 양식 등록·교체·해제 (PR #45). 점검 주기·Astra 0 허용과 한 창. 이름 바꾸면 양식도 옮김, 사이트 삭제 시 양식도 삭제
  4. 수동 칸 줄이기: ✅ 1차(PR #46) 명령 이름과 같은 출력 파일이 있으면 원본 앞부분을 근거로 표시('수동(출력)'). ✅ 2차(PR #47) test license 해석·판정(실샘플), display errors·list history 는 알람 기준 OK(사용자 12-23). ✅ 3차(PR #50) `chronyc sources -v` → NTP 두 행(CM / 파일 서버) 판정. 실출력 확인 12-29. ✅ 4차(PR #51) AES·CTI 링크 행은 `status aes link/cti/interface` 출력 원본을 근거로 표시(사용자 12-28: test 는 안 하고 연결만 확인). 다음: 남은 것은 '필요한 실샘플 > 지금 필요한 것' 실샘플 받으면 해석·판정
- ★ [G] SSH 수집기: v0.2 sunt 화면 방식 머지(PR #12), 실샘플 재생 테스트 PR #13. 다음: ① 사용자 실장비에서 1회 실행 확인 ② 셸 허용 목록: server·statapp·almdisplay·tlscertmanage -l + CA·ID(서버/애플리케이션) 인증서별 openssl 만료일 반영(PR #14). 백업: 웹 Backup Now(Full Backup, sftp, /var/home/ftp/pub) → 폴더의 xln_<호스트>_<HHMMSS>_<YYYYMMDD>.tar.gz 가 백업 파일(사용자 확인 12-11). 다음: `ls -l /var/home/ftp/pub/` 로 최근 백업 날짜를 항목별 요약·GUI 결과에 한 줄 ③ ✅ 수집 → 분석 → 보고서 한 번에 `collect --analyze --template` (PR #15, #14 위에 쌓음). 인증서·백업은 양식에 행이 있어도 웹으로 점검(사용자 12-11) → 보고서 칸 연결 안 함
- ✅ [F] 다중 형식 파서 머지 완료 (PR #6). (12-10 23:27 실행: 실샘플 없이 열 이름 추측은 위험해 건너뜀) 남은 것: export data 다른 항목(trunk-group, route-pattern 등 사용자가 보여 준 목록) 파서, export data extra 열 활용 점검 항목
0. [백로그2] 점검 보고서 채우기 v0.1 완료(PR #3). ✅ 점검 일자(--date), ✅ G450 두 행(#list media-gateway ← status media-gateways, #show faults ← G450 show 출력) (PR #36). ✅ display capacity(License 3행)·status health·list configuration software (PR #37). ✅ 표지 확인일자 (PR #38). System Occupancy 행은 채우지 않음(사용자 12-21 '패스', 탭 요약만). ✅ CTI 시트 (PR #41: Master 값·IP, Slave 체크만, 디스크는 / 만 맨 아래 칸에, /data·/log 칸은 양식 그대로 — 사용자 12-21). ✅ 녹취(VTM) 시트 v0.1 (PR #42: top/free/df 는 CTI 와 같은 칸 형식, last·ps·ss 는 칸 비우고 확인 사항·탭 상세에 요약만, 가상 샘플). 다음: 재기동·DB·포트 칸 적는 방식 사용자 확인 → 반영. 참고: '점검내역' 시트의 Commend 열(#display alarms 등) 텍스트로 행을 찾아 Status/Remark 칸만 채움. 양식 구조: 표지 / 점검내역(C:구분 D:Item E:Description F:Commend G:Status H:Remark) / CTI / 녹취 시트
1. ~~[후보A] holiday-table 생성기~~ 완료 (PR #2). 사용자 확인 필요: 설명 칸 글자 수·한글 가능 여부, 12/31~01/01 1줄 입력 가능 여부
2. ~~[후보B] install_vm.py 자동 수정~~ v0.1 머지(PR #8), v0.2 사내 매뉴얼 교체 코드 반영. ✅ 실파일로 확인(12-16): get_network_ifaces 147행 교체, os import 있음, 재적용 방지
3. ~~[백로그1→2] `--format json` + 점검 항목별 정상/이상 요약~~ 완료 (PR #16). ✅ collect --analyze 가 analysis.json 도 저장, 인증서도 항목별 요약에 한 줄 (PR #17)
4. [백로그3] G450 상태 요약: show system ✅(PR #31), show mgc·show faults ✅(PR #32). show voip-dsp·show utilization 은 필요 시
5. ~~[백로그4] virt-install 생성기~~ 제외 (사용자 12-15: install_vm.py 또는 Cockpit 사용). 후보D 배포 전 검사는 PR #28
6. ⏸ [후보C] IVR ivr_conf.ini 갱신 도구 — 보류 (사용자 12-16: EPM 사이트 휴일 설정은 언제 줄 수 있을지 모름). 사용자가 다시 꺼낼 때까지 진행·샘플 요청 안 함
7. ✅ [백로그3] AES / SM 상태 요약 (PR #34)

## 필요한 실샘플 (마스킹 후 붙여 넣기)
샘플 수집 리마인더(다른 프로젝트 예약)는 이 목록의 "지금 필요한 것" 위에서부터 3개만 요청한다. 사내 테스트 환경 출력이면 충분.

### 지금 필요한 것 (우선순위 순)
- (없음)
- 여기 올리는 항목은 승인 화면에서 아직 '수동'인 점검내역 행 중 명령 출력으로 판정할 수 있는 것. 열 이름·정상 화면을 추측하지 않으려고 실샘플을 기다림 (12-23 기준). 육안(FAN·LED·전원)·웹 화면(AES OAM, SM·SMGR 메뉴) 행과 설정 확인 행(list cor·ars·route-pattern 등)은 계속 작업자 확인으로 둠
- (`status cdr-link` 는 샘플을 뽑을 곳이 없어 보류, 요청 중단. 사용자 2026-12-28)
- (ivr_conf.ini 공휴일 부분은 후보C 보류로 요청 중단, 2026-12-16)

### 이미 받은 것 (다시 요청하지 않음)
- 2026-12-30: `status media-gateways` 경고 100건 이상 화면(원본 로그 포함, 마스킹할 곳 없음) → samples/cm_sat/real/status_media_gateways_warning100.txt
- 2026-12-30: SM 2대 `swversion`·`statapp`, 녹취 1대 `top`·`free`·`df`·`last`·`ps`·`ss` 자동 수집 실출력 → 판정·보고서 칸 맞음 확인. 레포에는 올리지 않음(사용자 승인 전). Astra CTI 는 나중에 받기로 함
- 2026-12-30: `almdisplay` CommunicaMgr 알람이 있는 화면 → 해석 추가
- 2026-12-29: `chronyc sources -v`(CM 셸, 파일 서버. 둘 다 동기화 화면) → 판정 맞음 확인. 레포에는 올리지 않음(사용자 승인 전)
- 2026-12-28: `display time`, `save translation all`(성공 화면) (사내 CM, 마스킹할 곳 없음) → samples/cm_sat/real
- 2026-12-28: `status aes link`·`cti`·`interface`(사내 CM, AES 2대 정상 화면). 마스킹본 사용자 승인 → samples/cm_sat/real
- 2026-12-28: `list media-gateway`(사내 CM, G450 1대). 마스킹본 사용자 승인 → samples/cm_sat/real/list_media_gateway.txt
- 2026-12-23: `test license`(정상 화면, 마스킹 없음). display errors·list history 는 샘플 대신 기준: 알람 이상 없으면 OK
- 2026-12-18: `list measurements occupancy summary`(3페이지), CTI(Astra) `top`/`free`/`df`(호스트명 astra01·계정 cti 로 마스킹). 녹취(VTM)는 협력업체 시스템이라 사내 샘플 없음, 형식은 같음(사용자)
- 2026-12-17: `display capacity`(14페이지), `status health`, `list configuration software long` (사내 CM, 마스킹할 곳 없음) → samples/cm_sat/real
- 2026-12-16: AES·SM `swversion`·`statapp` (호스트명·계정 마스킹) → samples/aura/real
- 2026-12-16: `status trunk 96`(255멤버 전부 OOS/FE-idle), `astramprc.sh`(사내 테스트, 0 인 프로세스 많음. 사이트마다 CTI 기능별로 다름), install_vm.py 원본(Avaya 기밀 → 레포에 넣지 않음, vmpatch 로 함수 교체·재적용 방지 확인만)
- 2026-12-15: G450 `show system`·`show mgc`·`show faults` (다른 G450, 한 파일에 이어 붙음). 장비명·시리얼·MAC·IP 마스킹, 사용자 승인 → samples/g450/real/show_system_mgc_faults.txt
- 2026-12-14: `list trunk-group`, `status media-gateways` (screen capture), G450 `show system` (SSH 화면 텍스트). 사내 테스트 트렁크라 내용 확인 불필요(사용자). 마스킹본 project-files samples-review/2026-12-14/, 사용자가 확인 생략 → 커밋 가능. 백업 확인필요 기준(매월 3개월/분기 6개월)
- 2026-12-09: `list station`, `display alarms` (screen capture), 같은 명령 + `display holiday-table 1` 의 export fields / export data, export data 항목 목록, 점검 보고서 양식(한 사이트 기준)
- 2026-12-11: 백업 파일 형식(xln_*.tar.gz, 그대로 사용), `list registered-ip-stations`, `status trunk 80` (screen capture, 전부 in-service, 마스킹본 samples/cm_sat/real 에 커밋), 백업 폴더 `ls -l /var/home/ftp/pub` (웹 Backup Now 화면 경로)
- 2026-12-10: sunt 화면 스크린샷, sunt PuTTY 로그(SSH 5022, list station 4페이지·logoff), 사내 CM deploy 매뉴얼의 install_vm.py 수정 코드, 셸 점검 명령 출력·tlscertmanage·인증서 폴더/ID 파일 목록·openssl 출력
- 더 필요 없음: ossi 터미널 화면(사내 CM 에 없음), 현장에서 고친 install_vm.py 전/후(매뉴얼로 대체)

## 결정 사항
- 사용자 기준(2026-12-09): MAJOR 아닌 알람은 보고 안 함. MAJOR 도 현장에서 해결하고 보고서에는 기재 안 함. 보고서 Status 는 '정상' 대신 'OK' 또는 체크 표시만
- 사용자 확인(2026-12-09): 알람 등급 매핑(MAJOR=심각/MINOR=경고/WARNING=주의) 적절. 포트 미할당(X)은 '정보'로 낮춤. 펌웨어는 설치 후 거의 업그레이드 안 하므로 `--min-release`는 기본 꺼둠 유지
- 환경: 사이트별 버전 천차만별, 신규 도입은 최신 버전. G450은 거의 모든 사이트에서 사용
- Python 3.9+, 표준 라이브러리만 (점검 PC 추가 설치 없이 실행)
- 판정 기준은 `src/pbx_ops/cm_sat/rules.py` 한 곳에서 관리
- 샘플 IP는 RFC 5737 문서용 대역만 사용, 고객사명·계정 금지
- 브랜치: 작업별 `claude/<작업명>`, PR base 는 항상 main, PR 만 생성(머지는 사용자). 예약 작업 브랜치는 `claude/project-thread-wsy4u4` (2026-12-24 변경)

## 실행 기록
| 일시 (KST) | 백로그 | 내용 | PR |
|---|---|---|---|
| 2026-12-30 11:20 | 실장비 결과 | almdisplay 의 CommunicaMgr 표(MO·On Bd 열) 해석 추가: MAJOR 없으면 OK. chronyc 목록이 비었을 때 문구와 개수 불일치 검사. status media-gateways 는 경고 100건 이상이면 CM 이 줄을 깨뜨려 보냄(원본 로그로 확인) → 화면 합계로 판정 | 별도 PR |
| 2026-12-29 13:50 | 사용자 샘플 | `chronyc sources -v` 실출력(CM·파일 서버)으로 NTP 두 행 OK 확인. -v 와 -y 를 이어 붙이면 서버 수가 두 배로 나오던 것 수정, 출력이 여러 번이면 모두 동기화여야 OK, 두 서버가 섞인 파일은 확인필요 | 별도 PR |
| 2026-12-29 09:40 | 실장비 결과 | 0.1.167 사내 CM: status trunk all·status aes 3개 수집·판정 정상(사용자). display time 은 화면 제목 DATE AND TIME 을 못 읽어 확인필요 → 수정. 정기점검 표에 솔루션 칸, 상세에 해석 못 한 줄 표시 | 별도 PR |
| 2026-12-28 17:50 | 실샘플 | `display time` → Server Time 행(수집 PC 시각과 60초 이내면 OK, 임시 기준), `save translation all` → Save 행(파일이 있을 때만, 자동 실행 안 함). 사이트 설정에 [빠진 기본 명령 추가] 버튼 | 별도 PR (#65 위) |
| 2026-12-28 17:30 | 실샘플 | `status aes link/cti/interface` 해석·판정(parsers/aesvcs.py), 보고서 AES·CTI Link 행 자동 판정, 자동 수집 기본 명령에 추가. 끊긴 화면은 실출력 없음 | 별도 PR |
| 2026-12-28 16:25 | tlscertmanage | sudo 가 비밀번호를 물으면 입력한 CM 비밀번호를 한 번 보냄(틀리면 중단) | 별도 PR |
| 2026-12-28 16:20 | 실장비 결과 | 0.1.156: CM Standby 수집·판정 확인. 자동 수집 화면에만 있는 제목·ALARMS 줄을 못 읽어 생긴 확인필요 3건 수정, CM server·statapp·almdisplay 판정 추가, 미등록 IP 단말 수 표시, tlscertmanage 는 CM 별칭이라 실제 경로로 실행(확인 필요) | 별도 PR |
| 2026-12-28 16:10 | 사용자 지적 | OK 기준을 '이상 조건에 안 걸림'에서 '정상 확인됨'으로 변경: 일부 미해석·명령 누락·일부 그룹만 확인은 확인필요, 기준 없는 명령은 판정 안 함으로 표에 표시. 점검 문서 칸도 같음 | #62 |
| 2026-12-28 15:45 | 실장비 결과 | 0.1.153: CM Standby 에서 server·statapp 이 command not found → 명령 경로를 더해 다시 실행. CM Active 셸 명령도 못 찾으면 실패로 표시(전에는 성공으로 저장) | 별도 PR |
| 2026-12-28 15:40 | 사용자 요청 | CM Standby 등록(`server`, `statapp` 만 실행), SAT 명령은 Active 에서만(절체 시 역할 자동 교체), 사이트 설정에 솔루션별 실행 명령 표시. 이중화 출력은 공개 문서 형식이라 실샘플 확인 필요 | 별도 PR |
| 2026-12-28 13:05 | 실장비 결과 | 0.1.150: CM·G450 자동 찾기·AES 수집됨. display alarms 만 마지막 쪽(프롬프트 없이 멈춤)에서 실패 → 저장 후 F1. G450 고장 건수에서 묶음 제목 제외, 자동 수집 탭을 맨 앞으로 | 별도 PR |
| 2026-12-28 11:45 | 실장비 결과 | 0.1.149 로 사내 CM·AES 2대 수집됨(display capacity 여러 쪽 포함). 남은 실패 수정: display alarms 결과의 'NEXT PAGE for next page' 안내, 오류 뒤 명령줄에 남은 글자가 다음 명령에 붙는 문제, long 을 받지 않는 CM. 실장비 재확인 필요 | 별도 PR |
| 2026-12-28 11:35 | 사용자 요청 | exe 버전 표시: 빌드마다 0.1.<빌드 번호>, 창 제목·파일 속성·--version·받는 파일 이름. 정기점검 탭에 수집 결과의 버전 표시(예전 버전 결과를 새 결과로 오해하는 문제). [비밀번호 보기] 버튼(10초 뒤 가림) | 별도 PR |
| 2026-12-28 11:20 | 실장비 결과 | 사내 CM 첫 자동 수집: SAT 접속·PIN 됨. display alarms 조건 입력 화면에서 멈춰 뒤 명령이 모두 실패 → 조건 화면은 F3 으로 제출, 멈춘 명령은 F1 로 취소 후 다음 명령 진행. 안내 없이 멈추는 'Page n of m' 화면도 끝까지 넘김(추정, 실장비 확인 필요). 제출 키 F3 은 사용자 확인. 고친 뒤 실장비 재확인 필요 | 별도 PR |
| 2026-12-28 11:30 | 사용자 요청 | 자동 수집 구조 변경: 솔루션마다 주소·계정·비밀번호 한 줄(gui/solutions.py), 비밀번호 물려쓰기 삭제, 솔루션 선택 수집과 상태 표시, 일부만 다시 수집하면 같은 날 앞 결과를 합침, 비밀번호·PIN 윈도우 암호화 저장(collect/vault.py). 가상 장비로만 시험 | 별도 PR |
| 2026-12-28 11:00 | 사용자 요청 | CM `list media-gateway` 로 G450·G430 주소를 찾아 show system·mgc·faults 자동 수집(collect/gateways.py), 정기점검 '게이트웨이 등록' 행. 실출력 형식 확인, 접속은 가상 장비로만 시험 | 별도 PR |
| 2026-12-28 10:30 | 사용자 요청 | 자동 수집을 G450·AES·SM·Astra CTI·녹취까지 확대(collect/devices.py·shell.py), [중지] 버튼, 접속 실패는 포트마다 한 번만 시도, 정기점검 탭이 최근 수집 결과를 불러옴(collect/runs.py). CM 셸 df 가 CTI 시트 디스크로 들어갈 수 있던 문제 수정. 가상 장비로만 시험 | 별도 PR |
| 2026-12-28 10:00 | 사용자 요청 | SAT(5022) PIN 입력: 자동 수집 탭 'SAT PIN' 칸, CLI 질문·`--pin-env`. 저장 안 함, 한 번만 보냄. 실장비 로그의 "Pin: " 순서로 구현 | 별도 PR |
| 2026-12-28 09:20 | 사용자 답 | SM·AES·CTI 등은 test 를 하지 않고 `status aes link/cti/interface` 로 연결만 확인 → #51 의 "test 모두 PASS 면 OK 제안"을 빼고, AES·CTI 행에 status 출력 원본을 근거로 표시. 판정은 실샘플 대기. #50 머지 확인 | #51 |
| 2026-12-25 04:27 | 확인만 | #50·#51 머지 대기, 새 실샘플 없음. 남은 할 일은 모두 실샘플·사용자 확인 대기라 새 코드 없음. 실제 양식에 보유 샘플 21개를 한꺼번에 넣어 승인 계획·저장 확인: 자동 24칸·확인필요 12칸, 자동 24칸 저장 정상 | #51 |
| 2026-12-24 23:27 | 승인 입력 | #50 머지 대기, 새 실샘플 없음. `test …` 행(SM·AES·CTI·CDR Link) 승인 제안: test license 와 같은 TEST RESULTS 화면으로 보고 읽음, 일괄 승인 제외. 양식 오타(singnaling)도 실제 명령 파일과 맞춤. test license 줄 없는 test 결과는 License 행에 영향 없음 | #51 |
| 2026-12-24 18:27 | 승인 입력 | #48·#49 머지 확인. 새 실샘플 없음 → 6개 중 형식이 공개된 `chronyc sources -v` 만 구현(linux/chrony.py). 동기화 중(*) 서버가 있으면 OK, 없으면 비움·확인필요. CM 행과 파일 서버 행은 파일 이름으로 구분. 정기점검 탭·승인 화면·자동 수집 기본 명령에 연결 | #50 |
| 2026-12-28 09:40 | 사용자 요청 | 트렁크 그룹 전체 자동 조회(`status trunk all`/`sip`), 그룹별 상태 표시, SM Link 행 = SIP 트렁크 모두 in-service 면 OK (사용자 12-28). 가상 화면으로만 시험, 실장비 확인 필요 | 별도 PR |
| 2026-12-23 18:27 | 승인 입력 | #47 머지 확인. 실제 양식 기준 남은 수동 칸 정리 → 명령으로 판정 가능한 6개를 '지금 필요한 것' 에 올림(샘플 없이 추측 안 함, 코드 변경 없음) | #48 |
| 2026-12-23 13:30 | 사용자 답 | test license 실샘플 → test 결과 화면 파서(parsers/testresults.py, TEST RESULTS·열 머리글로 찾음), PASS 아니면 확인필요. 보고서 #test license 행 OK. #display errors·#list history 행은 알람에 미해결 MAJOR 없으면 OK(사용자 기준), 있으면 비움·확인필요 | #47 |
| 2026-12-22 23:27 | 방향 전환 4단계 1차 | 승인 화면 수동 칸에 원본 근거: Commend 의 명령(#display errors 등)을 파일 이름 규칙(display_errors.txt, shell_ 접두어)으로 찾아 앞부분 15줄 표시, 판정 없음. planner 에 원본 texts 보관. 실샘플 없이 해석기를 만들지 않음 | #46 |
| 2026-12-22 18:27 | 방향 전환 3단계 | 사이트 추가·수정 창에 '점검 문서 양식' 줄([양식 파일 선택…]/[등록 해제], 저장 때 반영). registry.rename/has, 사이트 이름 변경 시 양식 이동, 사이트 삭제 시 양식 삭제. #44 위에 쌓음 | #45 |
| 2026-12-22 13:10 | 사용자 지시 | 방향 전환 2단계: 승인 화면. planner.py(CLI·화면 공통 계획), review.py(칸별 제안: 자동/확인필요/수동, 근거, 정해진 값만), gui/review_dialog.py(표·근거·값 고르기·승인·일괄 승인·저장). 녹취 재기동은 항상 확인필요, DB·포트는 떠 있으면 OK 제안. 정기점검 탭 [보고서 입력 승인…], [사이트에 등록] | #44 |
| 2026-12-22 12:00 | 사용자 지시 | 방향 전환 1단계: 사이트별 양식 등록(registry.py, 읽기 전용 사본+SHA-256, 바뀐 양식 거부), 입력 가능한 칸 목록(fields.py: status/value/check/remark/date), 양식 보호(guard.py: 목록 밖 칸 버림 + 쓴 뒤 양식과 비교, 다르면 결과 삭제). report_fill `--site`, 등록 CLI(templates.py). #42 위에 쌓음 | #43 |
| 2026-12-21 18:27 | 백로그2 | 녹취(VTM) 시트: top/free/df 칸(CTI 와 공통 함수 resource_updates 로 뺌, / 는 맨 아래 줄), last -F reboot·ps -ef\|grep sql·ss -nlpt 파서(linux/checks.py) → 칸은 비우고 확인 사항·정기점검 탭 '서버 자원' 상세에 요약. 녹취 출력은 last/ss/ps…sql 로 구분해 CTI 시트와 섞이지 않게. 가상 샘플(samples/linux/virtual/vtm_check.txt)만 | #42 |
| 2026-12-21 10:30 | 사용자 답 | CTI 시트 채우기: astramprc.sh(server·vip/address·PID) + top/free/df 를 호스트로 짝지어 Master 열에 CPU·메모리·디스크 값·정상 체크·Active [IP], Slave 열은 정상·Standby 체크만. Wingdings 체크박스 서식 유지(rich text). 점유율 보고서 칸 채우기는 뺌(사용자 '패스') | #41 |
| 2026-12-19 04:27 | - | 새 작업 없음: #40 미머지, 사용자 답 대기 | - |
| 2026-12-18 23:27 | - | 새 작업 없음: #40 미머지, 사용자 답 대기 | - |
| 2026-12-18 18:27 | - | 새 작업 없음: #40 미머지(#39 내용 포함, base main). CTI 시트 칸 채우기·System Occupancy SM/IDLE 칸은 사용자 답 대기 | - |
| 2026-12-18 10:30 | 실샘플 | list measurements occupancy summary 파서·판정(80% 이상)·요약 '시스템 점유율', 보고서 System Occupancy 행 CP 에 피크 점유율(SM 은 화면에 없어 비움). Astra top/free/df 실샘플로 서버 자원 요약 확인. #39 위에 쌓음 | #40 |
| 2026-12-18 04:27 | - | 새 작업 없음: #38→#39 미머지(쌓임). 남은 항목(System Occupancy, CTI·녹취 시트 칸)은 실샘플 대기 | - |
| 2026-12-17 23:27 | 백로그2 | 리눅스 서버 자원 요약(linux/resources.py): top/free/df 를 정기점검 탭 '서버 자원 (호스트)' 한 줄로. CPU·메모리·디스크 90% 이상 확인필요(잠정). 가상 샘플만(procps 표준 형식) → CTI·녹취 서버 실샘플 요청 목록에 올림. #38 위에 쌓음 | #39 |
| 2026-12-17 18:27 | 백로그2 | 보고서 표지 '확인일자' 줄: 지난 날짜가 있는 칸만 --date 로 교체(엑셀 날짜 숫자, 칸 서식 유지), 빈 칸은 그대로 | #38 |
| 2026-12-17 15:00 | 실샘플 | display capacity·status health·list configuration software 파서·판정·요약 + 보고서 칸: License 3행(설명 칸으로 구분, U/A/Limited 채움, 양식 Limited 다르면 실제 값+화면 알림), Health·Software Version 행 OK. 용량 90%·OCC 80% 이상·번역 미저장은 확인필요. 수집기 기본 SAT 명령에 3개 추가 | #37 |
| 2026-12-17 04:27 | - | 새 작업 없음: #36 미머지, 새 샘플·답 없음 | - |
| 2026-12-16 23:27 | - | 새 작업 없음: #36 미머지. 남은 보고서 항목(display capacity·status health·software)·export data 다른 항목은 실샘플 대기, SSH 수집기는 사용자 실장비 1회 실행 대기. AES·SM 웹 점검 행은 웹 확인 항목이라 자동 채우기 여부 사용자 확인 전엔 손대지 않음 | - |
| 2026-12-16 18:27 | 백로그2 | 보고서 채우기에 G450 두 행 추가: '#list media-gateway' 행 ← status media-gateways(링크 down·MAJOR 면 비워 둠), '#show faults'(양식 오타 faluts 포함) 행 ← G450 show 출력(여러 대, 하나라도 확인필요면 비워 둠). G450 파일은 내용으로 자동 구분. 다음 보고서 항목(display capacity·status health·software)은 실샘플 요청 목록에 올림 | #36 |
| 2026-12-16 17:37 | - | 후보C(IVR ivr_conf.ini) 보류 처리, 필요 실샘플 목록에서 제외 → 샘플 리마인더 요청 중단 | - |
| 2026-12-16 17:30 | 백로그3 | AES·SM `swversion`·`statapp` 요약: 정기점검 탭에 'AES (호스트)'·'SM (호스트)' 한 줄(버전·서비스/프로세스 수). AES 서비스 active (running) 아님·WebLM unreachable, SM n/m 부족·UP 아님은 확인필요 | #34 |
| 2026-12-16 09:30 | 실샘플 | OOS 트렁크: 그룹 전 회선 비정상이면 그룹 1행(상태별 개수)으로 묶음. Astra `astramprc.sh` 요약: 사이트 설정 `[astra] zero_ok`(0이어도 되는 프로세스) 밖의 0 은 확인필요. 정기점검 탭에 '사이트 (선택)'(점검 주기·Astra 목록 불러옴) + Astra 칸. install_vm.py 원본으로 vmpatch 검증(147행 교체, os import 있음, 재적용 방지) | #33 |
| 2026-12-15 09:30 | G450 | 실샘플 반영: 한 파일 안 여러 show 명령을 프롬프트로 구분, show mgc(등록·H.248 링크·암호화·보조 MGC)·show faults(활성 고장·ALM LED)를 G450 장비 줄에 추가. 미등록·링크 down·활성 고장·LED 켜짐은 확인필요, 보조 MGC 없음·PSU 1개는 참고. virt-install 생성기는 백로그에서 제외(사용자) | #32 |
| 2026-12-15 04:27 | - | 새 작업 없음: #29~#31 미머지, 새 샘플·답 없음 | - |
| 2026-12-14 23:27 | - | 새 작업 없음: #29→#30→#31 미머지. 남은 항목은 실샘플(G450 faults·mgc, ivr_conf.ini, astramprc.sh, install_vm.py 원본) 대기. 5번 virt-install 생성기는 install_vm.py 가 배포를 맡는 현재 방식에서 필요한지 사용자 확인 후 진행 | - |
| 2026-12-14 18:27 | G450 | G450 `show system` 화면 텍스트를 정기점검 탭에 넣으면 'G450 장비 (이름)' 한 줄: FW·가동일·PSU·모듈. FAN 없음·PSU 고장은 확인필요, 가동 1일 미만은 참고. 별도 탭 대신 정기점검 탭에 합침 | #31 |
| 2026-12-14 18:27 | 실샘플 | `list trunk-group`·`status media-gateways` 파서·판정·항목 요약(정기점검 탭 자동 반영). 멤버 0 그룹·busy-out 은 참고, 링크 down·게이트웨이 MAJOR 는 확인필요. 보고서 trunk 행은 status trunk 없으면 list trunk-group 으로. 자동 수집 기본 명령에 추가. 마스킹본 samples/cm_sat/real 커밋 | #30 |
| 2026-12-14 18:27 | GUI 1-1 | 백업 확인필요 기준을 점검 주기별로: 매월 3개월·분기 6개월 초과 시 확인필요(말일 보정). 사이트 설정 `cycle`, 정기점검 탭·사이트 창에 '점검 주기' 선택 | #29 |
| 2026-12-14 04:27 | - | 새 작업 없음: PR 미머지, 새 실샘플·답 없음 | - |
| 2026-12-13 23:27 | - | 새 작업 없음: PR 미머지, 새 실샘플·답 없음 | - |
| 2026-12-13 18:27 | - | 새 작업 없음: PR 미머지, 새 실샘플·답 없음 | - |
| 2026-12-13 13:27 | - | 새 작업 없음: PR 미머지, 새 실샘플·답 없음 | - |
| 2026-12-13 08:27 | - | 새 작업 없음: PR 미머지, 새 실샘플·답 없음 | - |
| 2026-12-13 04:27 | - | 새 작업 없음: PR #22~#28 미머지, 새 실샘플·답 없음 | - |
| 2026-12-12 23:27 | - | 새 작업 없음: PR #22~#28 여전히 미머지, 새 실샘플·답 없음. 18:27 판단 유지 | - |
| 2026-12-12 18:27 | - | 새 작업 없음: 남은 항목(G450·trunk-group·IVR·Astra·보고서 추가 항목)은 실샘플 대기, 백업 경과일 기준은 사용자 답 대기. 미머지 PR 7개(#22~#28, #24→#28 은 차례로 쌓임)라 더 쌓지 않고 머지 후 진행 | - |
| 2026-12-12 13:27 | GUI·후보D | VM 배포 전 검사: 디스크(+10%)·SMGR DNS 0.0.0.0·이중화 상대 IP=호스트 IP·브리지 대역 불일치 규칙, 호스트 df/ip 출력 붙여 넣기. VM 배포 탭 = 배포 전 검사 + install_vm.py 수정 | #28 |
| 2026-12-12 08:27 | GUI | holiday 탭: 공휴일 연도 선택(내장 목록, 파일 없이) + 추가 휴일 칸, 파일 선택은 유지. 내장 2027 = 샘플 파일과 결과 동일 확인 | #27 |
| 2026-12-12 04:27 | GUI | 자동 수집 탭: 사이트 목록(콤보) + 추가/수정/삭제 창, 기본 점검 명령 채움, 설정 파일 직접 선택도 유지. collect/sites.py | #26 |
| 2026-12-11 23:27 | GUI | 최근 CM 백업 날짜 한 줄: collect/backup.py(ls -l /var/home/ftp/pub/ → 파일명 날짜), collect --analyze 와 화면 정기점검 표에 '백업' 행. 며칠 지나면 확인필요로 볼지는 사용자 기준 필요(지금은 파일 없을 때만) | #25 |
| 2026-12-11 18:27 | GUI | 정기점검 탭: 항목별 결과 표(OK 초록/확인필요 빨강), 첫 확인필요 항목 자동 선택 + 상세 칸, [결과 전체 복사]. 화면 시험은 python3.12+python3-tk+xvfb | #24 |
| 2026-12-11 15:10 | - | 방향 기록: 모든 작업은 윈도우 프로그램(GUI)으로, 분석+보고서 한 화면, 점검+holiday 같은 프로그램. 백업 파일 형식 확정 | #22 |
| 2026-12-11 15:00 | 1 | 실출력 반영: registered-ip-stations(TCP Skt 열 없음, 2줄째 Socket)·status trunk(멤버 4자리, 2페이지 제목) 파서 수정. 해석 0건이면 OK 대신 확인필요 | #19 |
| 2026-12-11 04:27 | G | `collect --analyze`: analysis.json 추가 저장, 인증서 만료를 항목별 요약에 한 줄(가장 빠른 만료·90일 이내·읽기 실패 → 확인필요). SAT 없이 인증서만 수집해도 분석 파일 생성 | #17 |
| 2026-12-10 23:27 | 1→2 | 점검 항목별 요약(정상 항목도 한 줄, 상태 OK/확인필요, 알람은 MAJOR 만 확인필요)을 md·text 맨 위에, `--format json` 추가. 보고서 Remark 문구와 공통화. [G]③ 다음 단계는 양식 인증서 행 확인 대기, [F] 는 실샘플 대기라 다음 항목 진행 | #16 |
| 2026-12-10 18:27 | G | 수집 → 분석 → 보고서 한 번에: `collect --analyze`(analysis.md) `--template`(점검보고서_날짜.xlsx, 점검 일자=수집 날짜) `--report-out` `--mark`. 양식 경로 오류는 접속 전에 중단 | #15 |
| 2026-12-10 11:20 | G | 셸 허용 목록: 웹 점검 항목 대응 server·statapp·almdisplay(·almsummary)·tlscertmanage -l, 인증서별 openssl 만료일 자동 조회(cert_dates.txt), 예시 설정 갱신 | #14 |
| 2026-12-10 11:30 | G | 수집기 v0.2: sunt 화면 방식(화면 해석기·페이지 넘김·프롬프트로 끝 판단·logoff 확인), 기본 터미널 sunt, 키 설정. 사내 CM 로그 재생 결과 = ASA 화면 캡처 분석과 동일 | #12 |
| 2026-12-10 10:55 | - | 필요한 실샘플 목록 정리: 받은 것/필요한 것 분리 (리마인더가 받은 샘플을 다시 요청한 문제) | #11 |
| 2026-12-10 10:50 | B | vmpatch v0.2: get_network_ifaces 교체 코드를 사내 CM deploy 매뉴얼 코드로, 조건 없이 기본 적용(id network-ifaces), import os 없으면 추가 | #9 |
| 2026-12-10 04:27 | B | install_vm.py 자동 수정 v0.1: 규칙 엔진(함수 교체·호출 주석), 내장 규칙 2종(Rocky get_network_ifaces, SMGR 10.3 setSessionsTimeout), 백업·diff·멱등성·CRLF 유지·문법 검사, JSON 규칙 파일, 가상 install_vm.py, pytest 12건. #6·#7 머지 대기라 [G] 연결 단계 대신 진행 | #8 |
| 2026-12-09 23:27 | G | SSH 수집기 v0.1: 설정(ini, 비밀번호 금지)·조회 명령 제한(SAT list/display/status, 셸 허용 목록)·SAT OSSI 세션(추정)·셸 실행·사이트/날짜 폴더 저장·manifest. exe 에 collect 추가(paramiko 포함). 모의 채널 + 로컬 가짜 SSH 서버 테스트 49건 | #7 |
| 2026-12-09 18:40 | F | 다중 형식: screen/fields/export data 자동 판별, fields(station·alarms·holiday)·export data(station) 파서, 파일별 판별 후 합쳐서 판정, CP949 읽기, 세 형식 결과 동일 확인. pytest 90건 | #6 |
| 2026-12-09 11:35 | G | 통합 명령 pbx-ops(sat/holiday/report) + PyInstaller 윈도우 exe + GitHub Actions 빌드·해시 | #5 |
| 2026-12-09 11:20 | F·G | 입력 형식 다중화·자동 수집 백로그 추가 | #4 |
| 2026-12-09 11:10 | 2 | 보고서 기준 반영: Status 는 OK/✓ 만, 알람 칸 항상 OK(MAJOR 는 화면 경고), 이상 항목은 칸 비우고 화면에 사유, Remark 는 --remark 일 때만 | #3 |
| 2026-12-09 11:00 | 1 | 사용자 기준 반영: 알람은 MAJOR 만 표에 표시(--all-alarms 로 전체) | #1 |
| 2026-12-09 10:10 | 2 | 점검 보고서 채우기 v0.1: Commend 열로 행 찾기, Status/Remark, 점검 일자, XML 직접 수정(로고 보존), pytest 8건 | #3 |
| 2026-12-09 09:40 | 1 | 실샘플 반영: 제목 없는 첫 페이지 판별, list station 토큰 파싱(빈 포트·Hunt-to), 알람 조회옵션 화면 skip·Svc FEB·중복 합치기·MO별 집계·내선 이름 붙이기. PR 분리 | #1 |
| 2026-12-09 04:30 | 후보A | holiday-table 생성기 v0.1: 주말 브리지 묶음, 연말 분리, 영문 설명 변환, text/csv/md, 2027 공휴일 샘플(13줄), pytest 16건 추가 | #2 (분리) |
| 2026-12-09 00:45 | - | 실무 자동화 후보 A~E 추가, 다음 할 일 재정렬(holiday-table·install_vm.py 우선) | #1 |
| 2026-12-09 00:40 | 1 | 사용자 피드백 반영: 포트 X → 정보, 다음 할 일 재정렬(정상 요약·G450 우선) | #1 |
| 2026-12-09 00:30 | 1 | CM SAT 분석기 v0.1: 4개 명령 파서, 판정 규칙, 교차 점검, md/csv/text 출력, CLI, pytest 30건 | #7 |
