# CM holiday-table 입력값 생성기

공휴일 목록을 넣으면 `change holiday-table N` 화면에 입력할 기간 목록을 만든다.

## 묶는 규칙
| 규칙 | 예 (2027) |
|---|---|
| 연속 공휴일은 1줄 | 추석 09/14~09/16 → 1줄 |
| 공휴일 사이에 주말만 있으면 주말 포함 1줄 | 노동절(토) + 대체(월) → 05/01~05/03 1줄 |
| 사이에 평일이 있으면 따로 | 개천절 대체(월) / 한글날(토) → 2줄 |
| 12/31 ~ 1/1 은 나눔 | holiday-table 에 연도 칸이 없음 |
| 시간 | 시작 00:00, 종료 23:59 |

2027년 공휴일(24일)은 13줄로 묶인다. `--drop-weekend-only`를 주면 일요일 현충일처럼 주말에만 걸친 줄을 빼서 12줄이 된다.

## 설치 (처음 한 번)
- 맥: 터미널에서 `git clone https://github.com/JONGMIN-217/pbx-ops-toolkit.git` → `cd pbx-ops-toolkit` → `pip3 install -e .`
- 윈도우: python.org 에서 Python 설치("Add python.exe to PATH" 체크) → GitHub 에서 Code → Download ZIP, 압축 해제
  → 그 폴더 탐색기 주소창에 `powershell` 입력 → `pip install -e .`
- 이후 맥·윈도우 모두 `cm-holiday-table` 명령으로 실행 (윈도우 경로는 `samples\holiday\kr_2027.txt` 처럼 역슬래시)
- 윈도우에서 `'cm-holiday-table' 용어가 ... 인식되지 않습니다` 가 나오면 (Python Scripts 폴더가 PATH 에 없음) 같은 폴더에서
  `python -m pbx_ops.holiday samples\holiday\kr_2027.txt --current 현재테이블.txt` 처럼 실행 (`python` 도 안 되면 `py`)
- 업데이트: GitHub Desktop 으로 클론했다면 Fetch origin → Pull origin (재설치 불필요)
- 공휴일 목록은 메모장(UTF-8) 또는 엑셀 CSV(CP949) 모두 읽음

## 사용
```bash
cm-holiday-table samples/holiday/kr_2027.txt                 # 화면 입력용 표
cm-holiday-table holidays.txt --format csv -o table.csv      # 엑셀용
cm-holiday-table --year 2027 --extra "2027-06-03 임시공휴일"  # 프로그램 내장 목록 + 추가 휴일
cm-holiday-table holidays.txt --drop-weekend-only            # 주말 라우팅이 따로 있을 때
cm-holiday-table holidays.txt --max-entries 15               # 넘으면 종료코드 2
cm-holiday-table kr_2027.txt --current 현재테이블.txt          # 현재 display holiday-table 출력과 비교
cm-holiday-table kr_2027.txt --desc                           # 설명 칸에 영문 이름 넣기
```

출력은 `display holiday-table` 화면과 같은 배치(Number/Name, START/END 열)로 나온다.

## 현재 테이블 비교 (`--current`)
`display holiday-table N` 출력을 그대로 저장해 넘기면, 새 공휴일 목록과 비교해
- **빠짐**: 공휴일인데 테이블에 없는 날
- **공휴일 아닌 평일 포함**: 테이블에 있는데 공휴일도 주말도 아닌 날
을 보여준다. 연도 칸이 없으므로 새 목록의 연도로 맞춰 비교한다.

실샘플(사내 테스트 CM, Name 2024)을 2024 공휴일과 비교하면 설 연휴(02/09~02/12), 어린이날 대체(05/06),
부처님오신날(05/15), 임시공휴일(10/01)이 빠져 있다. (테스트 장비라 갱신이 안 된 것으로 추정)

### 줄별 작업 (화면 줄 번호 기준)
`change holiday-table` 화면은 줄 위치로 입력하므로, 비교 뒤에 줄 1~15 마다 현재 값·작업(그대로/변경/추가/지우기)·입력값을 나란히 보여 준다.
- 빈 줄도 줄 번호를 센다 (화면 캡처·export fields 둘 다 위치 유지).
- 같은 기간은 원래 줄에 그대로 둬서 입력할 줄을 줄인다.
- 같은 공휴일 기간이 바뀐 것(예: 08/15 → 08/15~08/16)은 그 줄에서 고친다.
- 나머지 새 기간은 공휴일이 아닌 옛 항목 줄 → 빈 줄 순서로 날짜 순 배치. 남는 옛 항목은 지우기.

입력 형식: 한 줄에 `날짜 [~ 끝날짜] 이름`. 날짜는 `2027-02-06`, `2027.02.06`, `20270206` 모두 가능. `#`는 주석.

## 확인된 것 / 추정
- 확인: 2027 공휴일 목록은 「2027년 월력요항」(우주항공청, 2026-06-29 발표)과 대조함. 노동절·제헌절 공휴일 및 대체공휴일 포함.
- 확인(사용자): 테이블 한도 15줄로 작업해 왔음.
- 확인(실샘플): 현장 테이블은 설명 칸을 비워 둠 → 기본은 비움. `--desc` 로 영문 약칭을 넣을 수 있음.
- 확인(실샘플): 항목 사이 빈 줄이 있어도 되고, 날짜 순 정렬이 아니어도 됨.
- 추정: 설명 칸 글자 수 제한 → `--desc` 사용 시 기본 15자로 자름(`--desc-max`). 한글 입력 가능 여부 미확인이라 영문 사용.
- 추정: 연말~연초를 1줄(12/31~01/01)로 넣을 수 있는지 미확인 → 안전하게 나눔.
- 전제: 주말은 원래 휴무 라우팅이라 기간에 포함해도 결과가 같음. 주말 근무 사이트는 `--no-bridge` 사용.
