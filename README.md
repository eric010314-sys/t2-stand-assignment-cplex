# T2 주기장 배정 통합 모형 (최종 v3) — CPLEX 구현

인천공항 T2 주기장 배정 문제를 시간색인 0/1 정수계획(Zoutendijk & Mitici 2021 기반)으로 풀고, 결과를 검증·시각화하는 코드입니다.
모형 설명과 수식은 [T2_주기장배정_최종v3_CPLEX구현.md](T2_주기장배정_최종v3_CPLEX구현.md)에 있습니다.

## 폴더 구성

| 경로 | 내용 |
|---|---|
| `opl/model.mod` | OPL 모델 (CPLEX Optimization Studio 용, 문서 3장) |
| `python/t2_stand.py` | 같은 모형의 Python(docplex) 구현. `.dat` 읽기, 풀이, 9장 검증, 결과 저장 |
| `python/report.py` | 결과 HTML 리포트(주기장 간트 차트), CSV, JSON 생성 |
| `python/gen_t2_data.py` | 가상 데이터 생성기 (근접·원격 주기장 수, 항공편 수, 원격 등급 구성, seed 지정) |
| `python/sensitivity.py` | λ1, λ2, λ3 민감도 분석 |
| `data/` | OPL `.dat` 형식 데이터 (`test1~3.dat`: 문서 4장 시험 데이터, `data_v1`: **최종 시나리오**) |
| `results/` | 실행 결과 (HTML 리포트, 배정 CSV, JSON, CPLEX 로그) |

## 환경

- Python 3.10 + `cplex`, `docplex`
- 무료 Community Edition(`pip install cplex docplex`)은 변수·제약 각 1,000개 제한이 있어 시험 데이터(test1~3)만 풀립니다. 최종 시나리오는 학교용 정식 라이선스(IBM Academic Initiative)의 CPLEX가 필요합니다.

## 실행

```bash
# 문서 4장 시험 데이터 3개를 풀고 6장 기대값과 비교 → results/report.html
python python/t2_stand.py --all

# 최종 시나리오 풀기 → results/data_v1.html, data_v1_assignment.csv, data_v1_result.json
python python/t2_stand.py data/data_v1

# 옵션: 7.1절 실패 처리 옵션 A/B, 7.2절 2단계 풀이, 허용 gap
python python/t2_stand.py data/data_v1 --fail-option A
python python/t2_stand.py data/data_v1 --two-stage
python python/t2_stand.py data/data_v1 --gap 0.0001

# λ 민감도 분석 → results/sensitivity.html, sensitivity.csv
python python/sensitivity.py data/data_v1

# OPL (CPLEX Studio 설치 시)
oplrun opl/model.mod data/test1.dat
```

`.dat`의 λ, μ_hold 값을 바꾸면 결과가 달라집니다. 리포트 HTML은 브라우저로 열면 됩니다.

## 최종 시나리오 (`data/data_v1`)

가상 데이터입니다 (실제 항공편 아님). 다시 만들려면:

```bash
python python/gen_t2_data.py --contact 22 --remote 8 --remote-mix 2,4,2 --n 140 --seed 2026 --out data/data_v1
```

| 항목 | 값 |
|---|---|
| 주기장 | 근접 22, 원격 8 (원격 등급 F 2 / E 4 / C 2) + MARS 분할 위치 2 |
| 항공편 | 140편 (L = 00:00 기준 하루, 5분 slot 288개, 안전간격 10분) |
| μ_hold | 797,000 (문서 7.2절 조건으로 자동 계산) |

| 가중치 | 근접 : 원격 : 실패 | Z1 | Z2 |
|---|---|---|---|
| λ = (1, 1, 1) — `.dat` 기본값 | 105 : 22 : 13 | 308,129 | 32,875 |
| λ = (0.025, 1, 0.03) — 민감도 분석 추천 | 101 : 26 : 13 | 323,204 | 31,695 |

- 실패 13편은 이 데이터에서 피할 수 없는 최솟값입니다 (실패 수만 최소화해도 13편).
- 민감도 분석: λ1은 Z1·Z2를 변동 범위로 정규화한 Pareto 절충점(절충 구간 0.015~0.04), λ3은 실패 수가 최소로 고정되는 문턱(0.0015)의 10배 이상 여유를 둔 값입니다.
