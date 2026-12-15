# G450 실샘플 (마스킹본)

사내 G450 에서 SSH 로 접속해 복사한 화면 텍스트 (2026-12-14). G450 CLI 는 ASA 로 뽑을 수 없다.

| 파일 | 명령 | 마스킹 |
|---|---|---|
| show_system.txt | `show system` | 시리얼 번호 → 0, MAC → 문서용 00:00:5e:00:53:xx. 장비 이름(G450-001)·버전은 유지 |
| show_system_mgc_faults.txt | `show system` → `show mgc` → `show faults` (2026-12-15, 다른 G450) | 장비 이름 → G450-002, 시리얼 → 0, MAC → 00:00:5e:00:53:1x, CM IP → 192.0.2.30. SW·FW 버전 유지 |
