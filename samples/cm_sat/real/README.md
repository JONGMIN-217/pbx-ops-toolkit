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
