# pbx-ops-toolkit
교환기 점검, 장애 대응 도구 모음

## 도구
| 도구 | 설명 | 상태 |
|---|---|---|
| [CM holiday-table 생성기](docs/holiday_table.md) | 공휴일 목록 → 주말 낀 날을 묶어 holiday-table 입력값(15줄 이내) 생성, 현재 테이블과 비교 | v0.1 |

## 설치
Python 3.9 이상, 추가 패키지 없음.
```bash
pip install -e .
pip install pytest        # 테스트할 때만
```

## 테스트
```bash
python -m pytest -q
```
