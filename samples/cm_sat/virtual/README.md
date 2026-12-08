# CM SAT 가상 샘플

> **이 폴더의 파일은 모두 가상(virtual) 샘플입니다.** 실제 장비에서 뽑은 출력이 아닙니다.

- 공개된 Communication Manager SAT 화면 형식을 참고해 손으로 만든 예시입니다.
- 내선번호·이름·IP는 모두 지어낸 값입니다. IP는 문서용 예약 대역(RFC 5737: 192.0.2.0/24, 198.51.100.0/24)만 씁니다.
- 실제 출력과 열 위치·표기가 다를 수 있습니다. 실샘플(마스킹 후)이 들어오면 `samples/cm_sat/real/`에 추가하고 파서를 보정합니다.

| 파일 | 명령 | 일부러 넣은 이상 항목 |
|---|---|---|
| list_station.txt | `list station` | 포트 미할당(X) 1건 |
| status_trunk.txt | `status trunk 1` | out-of-service 2건, 유지보수 busy 1건 |
| display_alarms.txt | `display alarms` | 미해결 MAJOR/MINOR/WARNING 각 1건, 해결된 알람 1건 |
| list_registered_ip_stations.txt | `list registered-ip-stations` | TCP 소켓 n 1건, 구버전 펌웨어 1건 |
| combined_daily_check.txt | 위 4개를 한 번에 붙여 넣은 형태 (페이지 넘김 포함) | 교차 점검: 미등록 IP 단말 |
