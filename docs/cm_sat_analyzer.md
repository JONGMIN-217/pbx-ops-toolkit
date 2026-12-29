# CM SAT 출력 분석기 설계

## 목적
정기점검·장애 대응 때 SAT 명령 출력을 눈으로 훑어 이상 항목을 찾는 작업을 줄인다.
출력을 그대로 붙여 넣으면 이상 항목만 표(마크다운/CSV/텍스트)로 뽑는다.

## 사용 범위 (v0.1)
| 명령 | 판정 내용 |
|---|---|
| `list station` | 포트 미할당(X) 내선 (정보 등급, 참고용) |
| `status trunk <그룹>` | in-service 가 아닌 멤버(NE/FE 구분), Mtce Busy, 그룹 전 회선 비정상 |
| `display alarms` | 미해결(Date Resolved = 00/00/00:00) 알람. 기본은 MAJOR(심각)만 표에 표시, `--all-alarms` 로 MINOR=경고·WARNING=주의 포함. MO별 집계는 항상 참고에 표시 |
| `list registered-ip-stations` | TCP 소켓 n, 기준 미만 펌웨어(`--min-release`) |
| `list trunk-group` | 멤버 0개 그룹 (정보 등급, 참고용: 시험·예비 그룹이 흔함). 요약에 그룹 종류별 개수 |
| `status media-gateways` | H.248 링크 down, 게이트웨이 MAJOR 알람 → 확인필요. MINOR/WARNING 은 요약에만(보고 대상 아님), busy-out 트렁크·내선 수는 참고 |
| `status aes link` · `cti` · `interface` | established 가 아닌 CTI 링크, listening 이 아닌 인터페이스, 연결 수·AES 이름이 서로 다른 경우 → 확인필요 |
| `display time` | 자동 수집 PC 시각과 60초 넘게 차이, 비교할 시각 없음 → 확인필요 |
| `save translation all` | Success·Error Code 0 이 아니면 확인필요 |
| 교차 점검 | `list station` 의 IP 단말(포트 S#####) 중 등록 목록에 없는 내선. SIP 단말은 SM 등록이라 제외 |

## 입력 형식 (자동 판별)
| 형식 | ASA 메뉴 | 판별 기준 |
|---|---|---|
| screen | Report → export screen capture to file | 그 외 (화면 배치) |
| fields | Report → export fields to file | 첫 줄 `날짜 시각 - Report for Voice System name:` + `"값","값"` 줄 |
| export data | Export data (station) | 첫 줄이 `"Extension","Type","Port",...` 열 이름 |

- fields 는 열 이름이 없어서 **파일 이름**(report_list_station, report_display_alarm 등) → **열 수·값**(알람 등급, 날짜 칸) 순으로 명령을 판별한다.
- 여러 파일을 넣으면 파일마다 형식을 따로 판별하고, 형식이 섞여도 교차 점검(알람에 내선 이름 붙이기 등)이 된다.
- 세 형식 모두 같은 레코드로 바뀌므로 판정 결과가 같다 (실샘플로 확인: tests/test_formats.py).
- export data 의 나머지 열(Native Name, Coverage Path 등)은 레코드의 `extra` 에 보관 → 이후 점검 항목 확장에 사용.
- 파일 인코딩: UTF-8(BOM 포함) 우선, 안 되면 CP949.

## 처리 흐름
```
붙여 넣은 텍스트
  → preprocess: 잡음 제거(페이지 안내, Command successfully completed, # 주석)
                명령 에코 줄/화면 제목으로 구간 분리, 페이지 합치기
  → parsers/<명령>.py: 레코드(dict) 목록 + 해석 못 한 줄
  → rules.py: 레코드 → Finding(심각도, 대상, 항목, 값, 사유)
  → report.py: md / csv(UTF-8 BOM, 엑셀용) / text
```

## 설계 원칙
- **표준 라이브러리만** 사용: 고객사·사내 점검 PC 에 추가 설치 없이 돌도록.
- **판정 기준은 rules.py 한 곳**: 실샘플로 기준이 바뀌면 여기만 수정.
- **해석 못 한 줄은 버리지 않고 알린다**: 형식 차이를 바로 발견하기 위함.
- **민감정보 비저장**: 분석 결과는 화면/지정 파일로만 출력. 레포에는 가상·마스킹 샘플만.

## 심각도
| 표기 | 의미 |
|---|---|
| 심각 | 서비스 영향 가능성 높음. 즉시 확인 |
| 경고 | 일부 기능/단말 영향. 당일 확인 |
| 주의 | 정리·개선 대상 또는 상태 관찰 |

## 실샘플 반영 내용 (2026-12, 사내 CM)
- 리포트 내보내기는 첫 페이지에 명령 줄·제목이 없음 → 열 머리글(`Ext/ Port/ Name/`, `Port Mtce On`)로 명령 판별
- `list station`: 머리글과 값 위치가 어긋남 → 토큰 기준 파싱. 빈 포트(virtual, XMOBILE), 2줄째 Hunt-to 처리
- `display alarms`: 앞쪽 조회 옵션 화면 건너뜀, Svc State 에 FEB 등 다른 값, 포트 없는 알람, 같은 알람 여러 줄 → 1행으로 합치고 건수 표시
- `list station` 과 함께 넣으면 DIG-IP-S 알람에 내선 이름을 붙이고, MO별 미해결 알람 집계를 참고에 표시

## 알려진 한계
- `status trunk`(전부 in-service 인 출력만), `list registered-ip-stations`, `list trunk-group`, `status media-gateways` 는 사내 CM 실출력으로 확인. 비정상 상태 글자(OOS 등)·게이트웨이 여러 대·링크 down 화면은 아직 실출력 없음.
- MO별 확인 안내(rules.py `MO_HINTS`)는 일반 안내. 현장 기준으로 보정 필요.
- 펌웨어 버전은 `6.8502` 처럼 점 1개 표기는 소수로, `4.0.12.0` 처럼 점 여러 개는 자리별로 비교한다.
- `status trunk` 는 그룹 1개씩. 여러 그룹을 이어 붙이면 그룹별로 판정한다.
