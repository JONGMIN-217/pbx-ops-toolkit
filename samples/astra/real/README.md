# Astra CTI 실샘플 (마스킹본)

| 파일 | 명령 | 특징·마스킹 |
|---|---|---|
| astramprc.txt | `astramprc.sh` (2026-12-16, 사내 테스트 서버) | 값 = PID(0 은 미기동) + 시작 시각. 테스트 서버라 0 인 프로세스가 많음(ham, dbproxy, alink, stats, qator). 서버 IP → 192.0.2.138 |

어떤 프로세스가 떠야 하는지는 사이트가 CTI 로 쓰는 기능마다 다르다 → 사이트 설정 `[astra] zero_ok` 에 0 이어도 되는 프로세스를 적는다.
