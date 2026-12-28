# pbx-ops-toolkit
교환기 점검, 장애 대응 도구 모음

## 도구
| 도구 | 설명 | 상태 |
|---|---|---|
| [CM SAT 출력 분석기](docs/cm_sat_analyzer.md) | SAT 출력(list/status/display)을 붙여 넣으면 이상 항목을 표로 정리 | v0.1 (실샘플 보정) |
| [정기점검 보고서 채우기](docs/report_fill.md) | SAT 출력 분석 결과로 점검 보고서 양식(xlsx)의 Status 칸 채우기 | v0.1 |
| [CM holiday-table 생성기](docs/holiday_table.md) | 공휴일 목록 → 주말 낀 날을 묶어 holiday-table 입력값(15줄 이내) 생성, 현재 테이블과 비교 | v0.1 |
| [VM 배포 전 검사](docs/deploy_check.md) | install_vm.py 입력값(IP·DNS·이중화 상대 IP·브리지·디스크)을 배포 전에 검사. 현장 실패 사례 4가지 규칙 | v0.1 (화면 전용) |
| [SSH 자동 수집기](docs/collector.md) | 설정 파일의 조회 명령(list/display/status, 허용된 셸 명령)을 SSH 로 실행해 점검 PC 에 저장. CM 외에 G450·AES·SM·Astra CTI·녹취 서버도 수집하고, 정기점검 탭이 결과를 바로 불러옴. `--analyze --template` 이면 분석·보고서까지 한 번에 | v0.2 (SAT sunt 화면 방식, 사내 CM 로그로 화면 구조 확인. 실장비 자동 실행 전) |
| [install_vm.py 자동 수정](docs/vm_patch.md) | OVA 배포 스크립트를 OS/제품 버전별 규칙으로 수정 (백업·diff·중복 적용 방지) | v0.2 (교체 코드는 사내 매뉴얼 기준, CM OVA 실파일로 확인) |

## 윈도우 실행 파일 (Python 없는 점검 PC용)
**화면 버전 `pbx-ops-gui.exe`**: 더블클릭 실행, 파일을 끌어다 놓으면 분석·보고서 작성 (명령어 입력 없음). 정기점검 탭은 항목별 OK/확인필요 표로 보여 주고, 항목을 고르면 상세 내역이 나옵니다. ASA 출력 외에 백업 폴더 목록(`ls -l /var/home/ftp/pub/`)과 G450 `show system`·`show mgc`·`show faults` 화면 텍스트(한 파일에 이어 붙여도 됨), Astra CTI `astramprc.sh` 출력, AES·SM `swversion`·`statapp` 출력, NTP `chronyc sources -v` 출력도 같은 곳에 넣으면 한 줄씩 나옵니다.
명령 버전 `pbx-ops.exe` 하나로 모든 도구를 실행합니다 (`pbx-ops.exe sat|holiday|report|collect|vmpatch ...`).
받는 법·쓰는 법·반입 승인용 정보: [packaging/build_exe.md](packaging/build_exe.md)

## 설치 (Python 있는 PC)
Python 3.9 이상, 추가 패키지 없음 (자동 수집만 paramiko 필요).
```bash
pip install -e .          # cm-sat-analyze, cm-holiday-table, pbx-report-fill 명령 설치
pip install -e .[collect] # 자동 수집(pbx-collect)까지 쓸 때
pip install pytest        # 테스트할 때만
```

## CM SAT 출력 분석기 사용법
```bash
# 파일
cm-sat-analyze samples/cm_sat/virtual/combined_daily_check.txt

# 맥 클립보드에서 바로 (SAT 화면 복사 후)
pbpaste | cm-sat-analyze

# 여러 출력 합쳐서 교차 점검 + 엑셀용 CSV 저장
cm-sat-analyze station.txt regip.txt --format csv -o 점검결과.csv

# 표 부분만 복사했을 때 명령 지정, 펌웨어 기준 지정
cm-sat-analyze trunk.txt --type trunk
cm-sat-analyze regip.txt --min-release 6.8

# 정기점검 스크립트 연동: 심각 항목이 있으면 종료코드 2
cm-sat-analyze daily.txt --fail-on 심각

# 다른 도구 연동용 JSON (항목별 요약 + 이상 항목)
cm-sat-analyze station.txt alarms.txt --format json -o 결과.json
```

결과 맨 위에는 **항목별 요약**이 나옵니다. 이상이 없던 항목도 무엇을 봤는지 한 줄씩 남겨 보고서에 옮기기 쉽게 했습니다 (상태는 OK / 확인필요). 아래는 사내 테스트 CM 마스킹 샘플 결과입니다.

| 항목 | 명령 | 상태 | 확인 내용 |
|---|---|---|---|
| 내선 | list station | OK | 내선 25개 (IP 18, 포트 미할당 1) |
| 알람 | display alarms | 확인필요 | MAJOR 1건 (현장 조치: PLAT-ALM), MAJOR 외 22건 (보고 대상 아님) |

출력 예 (가상 샘플):

| 심각도 | 명령 | 대상 | 항목 | 값 | 판정 사유 |
|---|---|---|---|---|---|
| 심각 | status trunk | 트렁크 0001/004 (001V104) | 서비스 상태 | out-of-service-NE | 정상(in-service) 아님 (NE: 우리 쪽 장비 측 원인). 회선·보드 상태와 알람 확인 |
| 경고 | 교차 점검 | 내선 21002 (Sales Team A) | IP 등록 | 미등록 | list station 에는 IP 단말(9611)로 있으나 등록 목록에 없음. 단말 전원·네트워크·로그인 확인 |
| 정보 | list station | 내선 21006 | 포트 | X | 포트 미할당(하드웨어 없이 등록된 내선). 미사용이면 정리 대상, 사용 예정이면 포트 할당 필요 |

## 테스트
```bash
python -m pytest -q
```

## 데이터 원칙
- 분석·보고서 도구는 장비에 접속하지 않습니다. 입력은 사람이 붙여 넣은 출력 또는 수집기가 저장한 파일입니다.
- 수집기는 사용자가 점검 PC 에서 직접 실행할 때만 장비에 접속하며, 조회 명령만 보냅니다. 개발·테스트는 모의 장비로만 합니다.
- 접속 정보(IP·계정·비밀번호)는 레포·결과 파일에 남기지 않습니다.
- 레포에는 가상 샘플 또는 마스킹(IP·고객사명·번호·계정 제거)된 샘플만 둡니다.
