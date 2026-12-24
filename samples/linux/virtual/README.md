# 리눅스 서버 자원 가상 샘플

procps-ng / coreutils 표준 출력 형식으로 만든 **가상** 출력이다 (실장비 출력 아님).
CTI(Astra)·녹취(VTM) 점검서의 CPU·메모리·디스크 행용. 실샘플을 받으면 `samples/linux/real/` 에 두고 형식을 맞춘다.

| 파일 | 명령 |
|---|---|
| cti_resources.txt | `top -n 1 -b`, `free -h`, `df -h` (프롬프트로 이어 붙임) |
| chronyc_sources_v.txt | `chronyc sources -v` (chrony 공식 문서 형식, 동기화 1·함께 사용 1·응답 없음 1) |
| vtm_check.txt | 녹취(VTM) 점검서 명령 전부: `top`, `free -h`, `df -h`, `last -F reboot \| head -5`, `ps -ef \| grep -i sql`, `ss -nlpt` |
