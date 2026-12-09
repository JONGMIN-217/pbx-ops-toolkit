# 정기점검 보고서 채우기 (pbx-report-fill)

SAT 출력 파일을 분석해서 정기점검 보고서 양식(xlsx)의 해당 칸만 채운 사본을 만든다.

## 사용
```bash
pbx-report-fill --template 양식.xlsx -o 점검결과.xlsx --date 2026-12-09 \
    list_station.txt display_alarms.txt status_trunk.txt

pbx-report-fill --template 양식.xlsx --dry-run *.txt    # 바꿀 칸만 확인
```

## 채우는 칸 (v0.1)
`점검내역` 시트에서 **Commend(F) 열의 글자**로 행을 찾아 **Status(G)·Remark(H)** 를 채운다. 양식마다 행 번호가 달라도 된다.

| Commend 열에 있는 글자 | 넣는 출력 | Status | Remark 예 |
|---|---|---|---|
| `display alarms` | display alarms | 정상 / 확인 필요 (미해결 N건) | 미해결 23건: PLAT-ALM MAJOR 1건, DIG-IP-S WARNING 13건 … |
| `status station` | list station (+ list registered-ip-stations) | 정상 / 확인 필요 (N건) | 내선 25개 (IP 18, 포트 미할당 1) |
| `list trunk-group` | status trunk | 정상 / 확인 필요 (N건) | 멤버 6개 중 비정상 2 |

- `점검 일자` 머리글 아래 칸에 `--date` 값.
- **이미 값이 있는 칸은 건드리지 않는다.** 해당 출력이 없는 항목도 비워 둔다.
- 포트 미할당(정보 등급)은 '정상'으로 본다.

## 양식 보존
openpyxl 로 저장하면 양식의 그림(wmf 로고)이 빠지는 문제가 있어, xlsx 안의 해당 시트 XML 셀만 고치고
나머지 파일은 바이트 그대로 복사한다. 원본 양식은 수정하지 않는다(결과는 별도 파일).

## 데이터 원칙
양식에는 고객사명이 들어 있으므로 레포에 넣지 않는다. 테스트는 같은 열 배치의 일반 양식을 코드로 만들어 쓴다.

## 다음 단계
- `display capacity`(License), `list configuration software`, `status health` 등 항목 추가
- 표지 시트 날짜, CTI·녹취 시트
