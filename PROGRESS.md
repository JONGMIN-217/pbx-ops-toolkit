# PROGRESS

예약 실행이 이어받는 작업 기록. 실행마다 맨 위 "현재 상태"를 갱신하고 "실행 기록"에 한 줄 추가한다.

## 현재 상태
- 진행 중 백로그: **1. CM SAT 출력 분석기** — v0.1 완료(가상 샘플 기준), 리뷰 대기
- 다음 실행이 할 일: 아래 "다음 할 일" 맨 위부터 1건

## 백로그 (우선순위 순)
1. CM SAT 출력(list/status 명령) 분석기 — v0.1 완료, 실샘플 보정 대기
2. 정기점검 결과 → 점검 보고서 양식(엑셀) 채우기 도구 — 미착수 (양식 파일 필요)
3. G450·AES·SM 상태 출력 요약기 — 미착수
4. KVM VM 생성 명령(virt-install) 생성기 — 미착수

## 다음 할 일
1. [백로그1] 분석 명령 추가: `list trunk-group`, `status station <ext>`, `list ip-interface`/`status media-gateways` (가상 샘플로 먼저)
2. [백로그1] 분석 결과를 백로그2(엑셀 보고서)로 넘길 수 있게 JSON 출력(`--format json`) 추가
3. [백로그4] virt-install 생성기 착수 (샘플 불필요, 공개 문서 기준으로 바로 가능)
4. [백로그3] G450 `show system`/`show faults`, AES/SM 상태 출력 요약기 — 가상 샘플로 착수
5. 실샘플이 들어오면: `samples/cm_sat/real/`에 마스킹본 저장 → 파서 보정 → 테스트 추가 (최우선)

## 필요한 실샘플 (마스킹 후 붙여 넣기)
우선순위 순. 사내 테스트 환경 출력이면 충분.
1. `list station` (2페이지 이상, IP·SIP·아날로그 단말 섞인 것)
2. `list registered-ip-stations`
3. `display alarms` (알람이 몇 건 있는 상태)
4. `status trunk <그룹>` (가능하면 OOS 멤버 포함)
5. `list trunk-group`, `status media-gateways`
6. 점검 보고서 엑셀 양식 (빈 양식) — 백로그2용

## 결정 사항
- Python 3.9+, 표준 라이브러리만 (점검 PC 추가 설치 없이 실행)
- 판정 기준은 `src/pbx_ops/cm_sat/rules.py` 한 곳에서 관리
- 샘플 IP는 RFC 5737 문서용 대역만 사용, 고객사명·계정 금지
- 브랜치: `claude/project-thread-agphk7` 에서 작업, PR 만 생성(머지는 사용자)

## 실행 기록
| 일시 (KST) | 백로그 | 내용 | PR |
|---|---|---|---|
| 2026-12-09 00:30 | 1 | CM SAT 분석기 v0.1: 4개 명령 파서, 판정 규칙, 교차 점검, md/csv/text 출력, CLI, pytest 30건 | (이번 PR) |
