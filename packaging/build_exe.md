# 윈도우 단일 실행 파일 (pbx-ops.exe)

폐쇄망 점검 PC(Python 미설치)에서 USB 로 반입해 쓰기 위한 실행 파일.

## 받는 법
GitHub 레포 → Actions → "build-windows-exe" → 최근 성공한 실행 → Artifacts 의 `pbx-ops-windows` 다운로드 (zip 안에 `pbx-ops.exe`).

## 쓰는 법 (점검 PC)
exe 가 있는 폴더에서 탐색기 주소창에 `cmd` 입력 → 명령 프롬프트에서:
```
pbx-ops.exe sat list_station.txt display_alarms.txt
pbx-ops.exe holiday kr_2027.txt --current 현재테이블.txt
pbx-ops.exe report --template 양식.xlsx -o 점검결과.xlsx --date 2026-12-09 list_station.txt display_alarms.txt
pbx-ops.exe collect --config site.ini --dry-run
pbx-ops.exe collect --config site.ini
pbx-ops.exe vmpatch install_vm.py --os rocky --product smgr --version 10.3 --dry-run
```
- 결과는 점검 PC 안에서 끝남(보고서 xlsx 생성). 반출 불필요.
- 네트워크 접속은 `collect` 명령을 실행할 때만, 설정 파일에 적은 장비로만 (SSH, 조회 명령만). 자세한 내용: [docs/collector.md](../docs/collector.md)

## 직접 빌드 (Python 있는 윈도우 PC)
```
pip install pyinstaller paramiko
pyinstaller --onefile --name pbx-ops --paths src --hidden-import paramiko packaging/pbx_ops_entry.py
```
결과: `dist/pbx-ops.exe`

## 반입 승인용 정보
- 외부 패키지: paramiko(SSH 접속, 오픈소스 LGPL)와 그 의존성(cryptography, bcrypt, pynacl)만. 나머지는 Python 표준 라이브러리. 소스는 이 레포에 전부 공개
- 장비 변경 명령(change/add/remove/busyout 등)은 코드에서 차단
- 빌드마다 SHA-256 해시를 `pbx-ops.exe.sha256` 로 함께 올림 → 승인받은 파일과 같은지 확인용
