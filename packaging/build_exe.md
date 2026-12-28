# 윈도우 단일 실행 파일 (pbx-ops.exe)

폐쇄망 점검 PC(Python 미설치)에서 USB 로 반입해 쓰기 위한 실행 파일.

## 받는 법
GitHub 레포 → Actions → "build-windows-exe" → 최근 성공한 실행 → Artifacts 의 `pbx-ops-windows-<버전>` 다운로드 (zip 안에 `pbx-ops.exe`, `pbx-ops-gui.exe`).

## 버전 확인
빌드할 때마다 번호가 올라갑니다 (예: `0.1.147`).
- 화면 버전: 창 제목에 버전·빌드 시각·커밋. 명령 버전: `pbx-ops.exe --version`
- 실행하지 않고 보기: exe 우클릭 → 속성 → 자세히
- 정기점검 탭의 '자동 수집 결과 사용' 줄에 그 결과를 만든 버전이 나옵니다. 지금 프로그램과 다르면 다시 수집하라고 표시합니다

## 화면 버전 (pbx-ops-gui.exe) - 권장
같은 zip 안의 `pbx-ops-gui.exe` 를 더블클릭. 명령어 입력 없음.
- 정기점검 탭: ASA 저장 파일을 끌어다 놓으면 바로 분석 → 양식 고르고 [보고서 채워서 저장]
- holiday-table 탭: 공휴일 목록 + 현재 테이블 파일 → 입력값과 줄별 작업
- 자동 수집 탭: 사이트 설정(.ini) + 비밀번호 → [점검 시작] → 끝나면 정기점검 탭에 결과
- VM 배포 스크립트 탭: install_vm.py 놓기 → 미리보기 → 적용(원본 백업)

## 쓰는 법 - 명령 버전 (점검 PC)
exe 가 있는 폴더에서 탐색기 주소창에 `cmd` 입력 → 명령 프롬프트에서:
```
pbx-ops.exe sat list_station.txt display_alarms.txt
pbx-ops.exe holiday kr_2027.txt --current 현재테이블.txt
pbx-ops.exe report --template 양식.xlsx -o 점검결과.xlsx --date 2026-12-09 list_station.txt display_alarms.txt
pbx-ops.exe collect --config site.ini --dry-run
pbx-ops.exe collect --config site.ini
pbx-ops.exe vmpatch install_vm.py --dry-run
```
- 결과는 점검 PC 안에서 끝남(보고서 xlsx 생성). 반출 불필요.
- 네트워크 접속은 `collect` 명령을 실행할 때만, 설정 파일에 적은 장비로만 (SSH, 조회 명령만). 자세한 내용: [docs/collector.md](../docs/collector.md)

## 직접 빌드 (Python 있는 윈도우 PC)
```
pip install pyinstaller paramiko
pyinstaller --onefile --name pbx-ops --paths src --hidden-import paramiko packaging/pbx_ops_entry.py
```
결과: `dist/pbx-ops.exe`

화면 버전:
```
pip install pyinstaller paramiko tkinterdnd2
pyinstaller --onefile --windowed --name pbx-ops-gui --paths src --hidden-import paramiko --collect-all tkinterdnd2 packaging/pbx_ops_gui_entry.py
```

## 반입 승인용 정보
- 외부 패키지: paramiko(SSH 접속, 오픈소스 LGPL)와 그 의존성(cryptography, bcrypt, pynacl), 화면 버전은 tkinterdnd2(파일 끌어다 놓기, MIT)만. 나머지는 Python 표준 라이브러리. 소스는 이 레포에 전부 공개
- 장비 변경 명령(change/add/remove/busyout 등)은 코드에서 차단
- 빌드마다 SHA-256 해시를 `pbx-ops.exe.sha256` 로 함께 올림 → 승인받은 파일과 같은지 확인용
