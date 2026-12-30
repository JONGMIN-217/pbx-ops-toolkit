# CM SAT 실샘플 (마스킹본)

사내 테스트 CM에서 뽑은 출력(2026-12). 원본은 레포에 넣지 않는다.

마스킹 규칙
- 내선: 5001~ 가상 번호로 일괄 치환 (알람 Alt Name 의 내선도 같은 값)
- 사람 이름: User NN. 용도 이름(test, SE team, Helpdesk-ALL, Conference RM 등)은 유지
- 전화번호: 0X-XXXX-XXXX
- 이름 오른쪽 4자리 값: 9001~ 로 치환
- 포트, 알람 날짜는 유지

| 파일 | 명령 | 특징 |
|---|---|---|
| list_station.txt | `list station` | 첫 페이지 제목 없음, 머리글과 값 위치 어긋남, 빈 포트(virtual/XMOBILE), 2줄째 Hunt-to |
| display_alarms.txt | `display alarms` | 조회 옵션 화면 포함, Svc State 에 FEB, 포트 없는 알람, 중복 알람 |
| list_registered_ip_stations.txt | `list registered-ip-stations` (2026-12-11) | TCP Skt 열 없음, 2줄째 앞에 Socket(tcp). IP 는 192.0.2.x 로 치환 |
| status_trunk_80.txt | `status trunk 80` (2026-12-11) | 멤버 4자리(0080/0001), 2페이지 제목 반복, 전부 in-service |
| status_trunk_96.txt | `status trunk 96` (2026-12-16) | 멤버 255개 전부 OOS/FE-idle (15페이지, 페이지마다 제목 반복). 마스킹 없음 |
| list_trunk_group.txt | `list trunk-group` (2026-12-14) | 화면 제목 없음(머리글 2줄), 그룹 이름에 공백·괄호, 멤버 0 그룹(테스트용). 그룹 이름의 전화번호는 0, IP 는 문서용 대역으로 치환 |
| status_media_gateways.txt | `status media-gateways` (2026-12-14) | 위쪽 합계(알람·busy-out·H.248 링크), 게이트웨이 표 `1  0| 0| 4|up` (한 줄 5대). 마스킹 없음 |
| status_media_gateways_warning100.txt | `status media-gateways` (2026-12-30) | 경고가 100건을 넘은 화면. CM 이 게이트웨이 줄을 `**tup\|` 와 다음 줄 `up` 으로 깨뜨려 보냄. 마스킹할 곳 없음 |
| display_capacity.txt | `display capacity` (2026-12-17) | 14페이지. 첫 페이지 제목 없음(`AAR/ARS -----`), 이후 `SYSTEM CAPACITY` 반복, 제목 줄 뒤에 `License`/`Used Available Limit` 붙음, 한도 뒤 `+`·`*`, 제품 ID 표. 마스킹 없음(시스템 이름 칸 비어 있음) |
| status_health.txt | `status health` (2026-12-17) | 1페이지. 첫 줄 `OCC: 0%`, 둘째 줄 Voice System name 오른쪽에 Logins·BUSYOUT, 캐비닛 줄 없음(가상 서버+G450). 마스킹 없음 |
| list_measurements_occupancy_summary.txt | `list measurements occupancy summary` (2026-12-18) | 3페이지, 24시간대. 점유율 한 칸(합계, Static/CallP/SM 구분 없음), `Peak Hour For Occupancy`. 첫 줄 `Date:`, 이후 페이지 `Switch Name:` 머리(비어 있음). 마스킹 없음 |
| test_license.txt | `test license` (2026-12-23) | TEST RESULTS 화면, 명령 줄·제목 없이 열 머리글부터, Port 칸 빈 `LIC-ERR 1484 PASS`. 정상 화면(사용자 확인). 마스킹 없음 |
| list_configuration_software.txt | `list configuration software long` (2026-12-17) | SOFTWARE VERSION / TRANSLATION DATE 블록, Disk Second Copy. 마스킹 없음 |
| status_aes_link.txt, status_aes_cti.txt, status_aes_interface.txt | `status aes link` · `cti` · `interface` (2026-12-28) | AES 2대 정상 화면, 제목 없음, link 의 IP 는 다음 줄. AES 이름 → aes-01, IP → 192.0.2.x |
| display_time.txt | `display time` (2026-12-28) | 1페이지, 제목 없음. 마스킹 없음 |
| save_translation_all.txt | `save translation all` (2026-12-28) | 성공 화면. 마스킹 없음 |
| list_media_gateway.txt | `list media-gateway` (2026-12-28) | 장비마다 3줄(번호·이름·시리얼·IPv4 / FW / 제어 IP), Reg 칸 y. 장비 이름 → GW-001, 시리얼 → 0, IP → 192.0.2.x. FW 버전 유지 |

## 형식별 폴더 (같은 사내 테스트 CM, 2026-12-09)
| 폴더 | ASA 내보내기 형식 | 특징 |
|---|---|---|
| (이 폴더) | Report → export screen capture to file | 화면 배치 그대로, 80열 |
| fields/ | Report → export fields to file | 첫 줄 "날짜 - Report for Voice System name:", 이후 "값","값",... (열 이름 없음) |
| export_data/ | Export data (station) | 첫 줄 열 이름(184개) CSV, UTF-8 BOM |

- fields/display_holiday_table_1.txt 는 테이블 1개가 한 줄 (번호, 이름, 항목×9칸 반복)
- export data 마스킹 추가: 한글 실명 → 사용자NN(영문 User NN 과 같은 번호), 휴대폰·외부 착신번호 → 숫자 0, 처음 나온 내선 6252 → 5026
- list station 의 4자리 값은 Coverage Path 1 (export data 열 이름으로 확인)
