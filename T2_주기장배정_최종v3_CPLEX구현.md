# T2 주기장 배정 통합 모형 (최종 v3) — CPLEX 구현 가이드

이 문서는 최종 v3 기획서의 모형을 **CPLEX Optimization Studio(OPL)** 로 그대로 옮길 수 있게 정리한 것입니다.

- 3장의 `model.mod`와 4장의 `.dat` 하나를 프로젝트에 넣고 실행하면 바로 풀립니다.
- 4장의 시험 데이터 3개는 같은 모형을 Python(docplex) + CPLEX 22.2로 실제로 풀어 결과를 확인했습니다(6장).
- Python 코드는 부록에 있습니다.

---

## 1. 모형 요약

### 1.1 인덱스·집합

| 기호 | 뜻 |
|---|---|
| $i = 1,\dots,n$ | 항공편 (한 기체가 도착해서 출발할 때까지 한 번 머무는 것) |
| $j = 1,\dots,m$ | 주기장. $j = 1,\dots,m_G$ 근접, $j = m_G+1,\dots,m$ 원격 (T2: $m_G = 93$, $m = 127$) |
| $t = 1,\dots,k$ | 5분 time slot ($k = 288$). slot $t$ = 분석 시작 $L$부터 $[5(t-1),\ 5t)$분 |
| $A$ | 날개 간섭 인접 주기장 쌍 $(j, l)$ |
| $M$ | 동시에 못 쓰는 MARS 쌍 $(j, l)$ |

### 1.2 의사결정변수 (모두 0/1)

| 변수 | 뜻 |
|---|---|
| $x_{ijt}$ | 항공편 $i$가 slot $t$에 주기장 $j$에 서 있으면 1 |
| $h_i$ | 항공편 $i$ 배정 실패면 1 |
| $b_i$ | 항공편 $i$가 원격주기장에 배정되어 버스를 타면 1 |

### 1.3 파라미터

| 기호 | 뜻 | OPL 이름 |
|---|---|---|
| $a_i$ | 크기 등급 (A=1 … F=6) | `grade[f]` |
| $c_{bus}$ | 원격 배정 1건당 버스비 (편당 1회) | `cBus` |
| $c_{ij}$ | 1 slot 운영비 (이 문서에서는 주기장별 값 $c_j$로 단순화) | `cost[j]` |
| $g$ | 안전간격 10분 | `g` |
| $K_{ij}$ | 호환이면 1 (등급 + A380 금지) | `K[f][j]` (자동 계산) |
| $q_i$ | 인접 간섭 점수 (A~C 0, D 1, E~F 2) | `q[f]` (자동 계산) |
| $s_{it}$ | 점유 여부 | `s[f][t]` (자동 계산) |
| $STA_i,\ STD_i$ | 계획 도착·출발시각 ($L$부터 잰 분) | `arr[f]`, `dep[f]` |
| $w_i$ | 승객 수 | `pax[f]` |
| $\delta_i$ | 기준 slot = 머무는 첫 slot | `delta[f]` (자동 계산) |
| $\lambda_1,\lambda_2,\lambda_3$ | 가중치 | `lambda1..3` |
| $\mu_{hold}$ | 배정 실패 1건 페널티 | `muHold` |
| $\tau_j$ | 승객 이동시간 (원격은 버스게이트 보행 + 버스) | `tau[j]` |

### 1.4 식

$$
s_{it} =
\begin{cases}
1, & STA_i < 5t \ \text{ and } \ 5(t-1) < STD_i + g\\
0, & \text{otherwise}
\end{cases}
\qquad
\delta_i = \min\{\, t : s_{it} = 1 \,\}
$$

$$
\begin{aligned}
\text{Minimize}\quad & Z = \lambda_1 Z_1 + \lambda_2 Z_2 + \lambda_3 Z_3\\
& Z_1 = \sum_{i} w_i \sum_{j} \tau_j\, x_{ij\delta_i}, \qquad
Z_2 = \sum_{i}\sum_{j}\sum_{t} c_{ij}\, x_{ijt} + c_{bus}\sum_{i} b_i, \qquad
Z_3 = \mu_{hold}\sum_{i} h_i\\[4pt]
\text{subject to}\quad
& \sum_{j} x_{ijt} + s_{it}\, h_i = s_{it} && \forall i, t && \text{(C1)}\\
& x_{ijt} \le K_{ij} && \forall i, j, t && \text{(C2)}\\
& \sum_{i} x_{ijt} \le 1 && \forall j, t && \text{(C3-1)}\\
& \sum_{i} (x_{ijt} + x_{ilt}) \le 1 && \forall (j,l) \in M,\ t && \text{(C3-2)}\\
& \sum_{i} q_i (x_{ijt} + x_{ilt}) \le 2 && \forall (j,l) \in A,\ t && \text{(C4)}\\
& s_{it}\, x_{ij,t+1} - s_{i,t+1}\, x_{ijt} = 0 && \forall i, j,\ t = 1,\dots,k-1 && \text{(L1)}\\
& b_i = \sum_{j = m_G+1}^{m} x_{ij\delta_i} && \forall i && \text{(L2)}\\
& x_{ijt},\ h_i,\ b_i \in \{0, 1\}
\end{aligned}
$$

---

## 2. 구현할 때 바꿔 쓰는 부분 (식은 같고 쓰는 방법만 다름)

| 기획서 식 | OPL 구현 | 이유 |
|---|---|---|
| C2 $x_{ijt} \le K_{ij}$ | $s_{it} = 1$이고 $K_{ij} = 1$인 $(i,j,t)$만 변수로 만듦 (`XS` 튜플 집합) | 변수와 식 수가 크게 줄고 C2는 자동으로 성립 |
| C1의 $s_{it} = 0$ 경우 | 해당 변수가 없으므로 식을 만들 필요 없음 | 머무는 slot에만 `sum + h == 1` |
| L1 (식 15) | 머무는 연속 두 slot에서 `x[t+1] == x[t]` | 도착·출발 순간과 부재 중에는 식 (15)가 저절로 성립 |
| 안전간격 | $s_{it}$ 계산에서 `dep + g`로 처리 | 별도 쌍 제약 없음 |
| 501·511 | 데이터에서 501, 501L, 501R처럼 위치를 나누고 $M$에 쌍을 넣음 | 모든 위치가 "한 자리 한 대" |

---

## 3. OPL 모델 파일 (`model.mod`)

```opl
/*********************************************
 * T2 주기장 배정 통합 모형 (최종 v3)
 * Zoutendijk & Mitici (2021) 결정론적 FGAP 기반 시간색인 모형
 *********************************************/

// ================= 입력 데이터 =================
{string} F = ...;              // 항공편 ID
int   grade[F]  = ...;         // a_i : A=1 ... F=6
int   arr[F]    = ...;         // STA_i : 분석 시작 L부터 잰 분
int   dep[F]    = ...;         // STD_i : 분석 시작 L부터 잰 분
int   pax[F]    = ...;         // w_i : 승객 수
int   isA380[F] = ...;         // A380이면 1

{string} J = ...;              // 주기장 ID (근접 + 원격, MARS 분할 위치 포함)
int   maxGrade[J] = ...;       // 받을 수 있는 최대 등급
int   remote[J]   = ...;       // 원격주기장이면 1
int   noA380[J]   = ...;       // A380 금지 주기장이면 1
float tau[J]      = ...;       // tau_j : 승객 이동시간 (분)
float cost[J]     = ...;       // c_j : 1 slot 운영비

tuple Pair { string j; string l; }
{Pair} Adj  = ...;             // A : 인접 쌍
{Pair} Mars = ...;             // M : MARS 쌍

int   k       = ...;           // slot 수 (하루 288)
int   g       = ...;           // 안전간격 (10분)
float cBus    = ...;           // 버스비 (편당 1회)
float muHold  = ...;           // 배정 실패 페널티
float lambda1 = ...;
float lambda2 = ...;
float lambda3 = ...;
int   maxFail = ...;           // 2단계 풀이용 (평소에는 항공편 수 이상으로 둠)

range T = 1..k;

// ================= 전처리 (파라미터 자동 계산) =================
// s_it : slot과 점유 구간 [STA, STD + g)가 1분이라도 겹치면 1
int s[f in F][t in T] = (arr[f] < 5*t && 5*(t-1) < dep[f] + g) ? 1 : 0;

// delta_i : 머무는 첫 slot
int delta[f in F] = min(t in T : s[f][t] == 1) t;

// K_ij : 호환표 (등급 + A380 금지 주기장)
int K[f in F][j in J] = (grade[f] <= maxGrade[j] && !(isA380[f] == 1 && noA380[j] == 1)) ? 1 : 0;

// q_i : 인접 간섭 점수 (A~C 0, D 1, E~F 2)
int q[f in F] = (grade[f] <= 3) ? 0 : ((grade[f] == 4) ? 1 : 2);

// 변수를 만들 (i, j, t) 조합 : 머무는 slot이고 호환되는 주기장만 (C2를 여기서 처리)
tuple XIdx { string f; string j; int t; }
{XIdx} XS = { <f, j, t> | f in F, j in J, t in T : s[f][t] == 1 && K[f][j] == 1 };

// ================= 의사결정변수 =================
dvar boolean x[XS];
dvar boolean h[F];
dvar boolean b[F];

// ================= 목적함수 =================
dexpr float Z1 = sum(f in F, j in J : K[f][j] == 1) pax[f] * tau[j] * x[<f, j, delta[f]>];
dexpr float Z2 = sum(e in XS) cost[e.j] * x[e] + cBus * sum(f in F) b[f];
dexpr float Z3 = muHold * sum(f in F) h[f];

execute SETTINGS {
  cplex.tilim = 600;      // 최대 계산 시간 (초)
  cplex.epgap = 0.0;      // 최적해까지 (큰 데이터는 0.01 정도로)
}

minimize lambda1 * Z1 + lambda2 * Z2 + lambda3 * Z3;

// ================= 제약식 =================
subject to {

  // (C1) 머무는 slot마다 주기장 1곳 또는 배정 실패
  forall(f in F, t in T : s[f][t] == 1)
    sum(j in J : K[f][j] == 1) x[<f, j, t>] + h[f] == 1;

  // (C2) x_ijt <= K_ij : XS에서 K_ij = 0 조합을 뺐으므로 자동으로 성립

  // (C3-1) 한 자리에 한 대 (안전간격은 s_it에 포함)
  forall(j in J, t in T)
    sum(f in F : s[f][t] == 1 && K[f][j] == 1) x[<f, j, t>] <= 1;

  // (C3-2) MARS 쌍 동시 사용 금지
  forall(p in Mars, t in T)
    sum(f in F : s[f][t] == 1 && K[f][p.j] == 1) x[<f, p.j, t>]
  + sum(f in F : s[f][t] == 1 && K[f][p.l] == 1) x[<f, p.l, t>] <= 1;

  // (C4) 인접 주기장 크기 점수 합 <= 2
  forall(p in Adj, t in T)
    sum(f in F : s[f][t] == 1 && K[f][p.j] == 1) q[f] * x[<f, p.j, t>]
  + sum(f in F : s[f][t] == 1 && K[f][p.l] == 1) q[f] * x[<f, p.l, t>] <= 2;

  // (L1) 머무는 동안 자리 유지 (FGAP 식 15) : 머무는 연속 두 slot만 쓰면 충분
  forall(f in F, j in J, t in 1..k-1 : s[f][t] == 1 && s[f][t+1] == 1 && K[f][j] == 1)
    x[<f, j, t+1>] == x[<f, j, t>];

  // (L2) 기준 slot에 원격이면 버스 표시
  forall(f in F)
    b[f] == sum(j in J : remote[j] == 1 && K[f][j] == 1) x[<f, j, delta[f]>];

  // (선택) 2단계 풀이용 : 실패 수 상한
  sum(f in F) h[f] <= maxFail;
}

// ================= 결과 출력 =================
execute PRINT {
  writeln("Objective = ", cplex.getObjValue());
  writeln("Z1 = ", Z1, "   Z2 = ", Z2, "   Z3 = ", Z3);   // IDE의 Problem Browser에서도 확인 가능
  for (var f in F) {
    if (h[f] > 0.5) {
      writeln(f, " : FAIL");
    } else {
      for (var e in XS) {
        if (e.f == f && e.t == delta[f] && x[e] > 0.5) {
          writeln(f, " -> stand ", e.j, (b[f] > 0.5) ? "   (bus)" : "");
        }
      }
    }
  }
}
```

---

## 4. 시험 데이터 (`.dat`)

시각은 모두 분석 시작 $L$부터 잰 분입니다. 배열 값은 위에서 선언한 집합의 순서를 따릅니다.

### 4.1 `test1.dat` — 실패가 생기는 경우 (기호·식 설명서의 A/B/C 예시)

E급 두 대(A, B)가 겹치는데 E급을 받는 자리는 서로 이웃한 1·2번뿐이라, 한 편은 반드시 실패합니다. $L$ = 8:00입니다.

```opl
F        = {"A", "B", "C"};
grade    = [5, 5, 3];          // A: E급, B: E급, C: C급
arr      = [0, 10, 5];         // 8:00, 8:10, 8:05
dep      = [20, 25, 20];       // 8:20, 8:25, 8:20
pax      = [300, 280, 150];
isA380   = [0, 0, 0];

J        = {"1", "2", "3"};
maxGrade = [6, 6, 3];          // 3번 원격은 C급까지
remote   = [0, 0, 1];
noA380   = [0, 0, 0];
tau      = [5, 8, 20];
cost     = [10, 10, 5];

Adj      = { <"1", "2"> };
Mars     = { };

k = 12;  g = 10;  cBus = 100;  muHold = 20000;
lambda1 = 1;  lambda2 = 1;  lambda3 = 1;
maxFail = 3;
```

### 4.2 `test2.dat` — MARS (236R vs 236·237)

A380(X)이 236R에 서는 동안 236·237은 쓸 수 없습니다. $L$ = 9:00입니다.

```opl
F        = {"X", "Y", "Z"};
grade    = [6, 3, 3];          // X: A380(F급), Y·Z: C급
arr      = [0, 10, 20];        // 9:00, 9:10, 9:20
dep      = [60, 50, 40];       // 10:00, 9:50, 9:40
pax      = [500, 180, 180];
isA380   = [1, 0, 0];

J        = {"236R", "236", "237", "R1", "R2"};
maxGrade = [6, 3, 3, 4, 4];
remote   = [0, 0, 0, 1, 1];
noA380   = [0, 0, 0, 0, 0];
tau      = [6, 6, 7, 18, 20];
cost     = [10, 10, 10, 5, 5];

Adj      = { };
Mars     = { <"236R", "236">, <"236R", "237"> };

k = 16;  g = 10;  cBus = 100;  muHold = 60000;
lambda1 = 1;  lambda2 = 1;  lambda3 = 1;
maxFail = 3;
```

### 4.3 `test3.dat` — 안전간격 10분

P가 8:30에 떠납니다. Q는 5분 뒤(8:35), R은 정확히 10분 뒤(8:40)에 도착합니다.

```opl
F        = {"P", "Q", "R"};
grade    = [4, 4, 4];
arr      = [0, 35, 40];        // 8:00, 8:35, 8:40
dep      = [30, 60, 65];       // 8:30, 9:00, 9:05
pax      = [200, 200, 150];
isA380   = [0, 0, 0];

J        = {"S1", "S2"};
maxGrade = [6, 6];
remote   = [0, 1];
noA380   = [0, 0];
tau      = [5, 20];
cost     = [10, 5];

Adj      = { };
Mars     = { };

k = 14;  g = 10;  cBus = 100;  muHold = 20000;
lambda1 = 1;  lambda2 = 1;  lambda3 = 1;
maxFail = 3;
```

---

## 5. 실행 방법

**CPLEX Optimization Studio IDE**
1. File → New → OPL Project를 만듭니다.
2. `model.mod`와 `test1.dat`를 프로젝트에 추가합니다.
3. Run Configuration에 두 파일을 넣고 실행합니다.
4. Scripting log에 배정 결과가 출력됩니다.

**명령줄**

```bash
oplrun model.mod test1.dat
```

**실제 데이터 넣기**
- 항공편·주기장 표를 엑셀로 관리하면 `.dat`에서 `SheetConnection` / `SheetRead`로 배열을 바로 읽을 수 있습니다(Windows IDE).
- 집합 순서와 배열 순서가 같아야 합니다.

---

## 6. 기대 결과 (Python docplex + CPLEX 22.2로 확인)

| 시험 | 배정 결과 | $Z$ | $Z_1$ | $Z_2$ | $Z_3$ | 변수 / 제약 수* |
|---|---|---|---|---|---|---|
| test1 | A 실패, B → 1, C → 2 | 22,700 | 2,600 | 100 | 20,000 | 43 / 66 |
| test2 | X → 236R, Y → R1 (버스), Z → R2 (버스) | 10,260 | 9,840 | 420 | 0 | 100 / 170 |
| test3 | P → S1, Q → S2 (버스), R → S1 | 6,025 | 5,750 | 275 | 0 | 48 / 74 |

\* Python 구현에서 센 숫자입니다. OPL은 빈 식을 만드는 방식이 조금 달라 제약 수가 다를 수 있지만 해는 같습니다.

**결과 읽기**

- **test1:**
  - A와 B 중 한 편은 꼭 실패해야 해요. 1·2번은 이웃이라 E급 두 대가 동시에 설 수 없고(C4), 3번은 E급을 받지 못해요(C2).
  - C(C급)는 A 옆 2번에 설 수 있어요. 크기 점수가 2 + 0 = 2라서요.
  - 모형이 A를 실패시킨 이유는 7.1절을 보세요.
- **test2:** X가 236R에 서는 동안 Y와 Z는 236·237에 설 수 없어서(C3-2) 원격으로 갔고, 버스비가 편당 한 번씩 붙었어요($Z_2$에 200 포함).
- **test3:**
  - Q는 P가 떠난 지 5분 만에 와서 S1을 쓸 수 없어요(안전간격). 그래서 원격 S2로 갔어요.
  - R은 정확히 10분 뒤라 S1을 쓸 수 있어요.
  - 세 시험 모두 각 항공편은 머무는 동안 한 자리에만 있었어요(L1).

---

## 7. 선택 옵션

### 7.1 같은 수의 실패 중 어느 편을 실패시킬지

**현재 식의 동작**
- $Z_3 = \mu_{hold}\sum_i h_i$는 실패 **편수**를 먼저 줄입니다(Ding et al. 2005 방식).
- 그런데 실패한 편은 $Z_1$이 0으로 계산되므로, 실패 수가 같으면 승객이 **많은** 편을 실패시키는 쪽이 목적값이 작아집니다. test1에서 A(300명)가 실패한 이유예요.

| 옵션 | 바꾸는 식 | test1 결과 | MARS 시험, 원격 없음** | 특징 |
|---|---|---|---|---|
| 기본 | $Z_3 = \mu_{hold}\sum_i h_i$ | A 실패 | X 실패 | 실패 편수 최소. 동점이면 큰 편 실패 |
| A. 실패 승객을 가장 불편한 자리로 계산 | $Z_1$에 $+\sum_i w_i\, \tau_{max}\, h_i$ ($\tau_{max} = \max_j \tau_j$) | B 실패 | X 실패 | 실패 편수 최소. 동점이면 작은 편 실패. 새 파라미터 없음 |
| B. 승객 수 비례 페널티 | $Z_3 = \mu_{hold}\sum_i w_i h_i$ | B 실패 | Y, Z 실패 | 실패 **승객 수** 최소. 편수는 늘 수 있음 |

\*\* test2에서 원격 R1·R2를 뺀 경우: 기본·옵션 A는 X(500명) 1편 실패, 옵션 B는 Y·Z(360명) 2편 실패.

옵션 A를 쓰려면 OPL에서 이렇게 바꾸면 됩니다.

```opl
float tauMax = max(j in J) tau[j];
dexpr float Z1 = sum(f in F, j in J : K[f][j] == 1) pax[f] * tau[j] * x[<f, j, delta[f]>]
               + sum(f in F) pax[f] * tauMax * h[f];
```

### 7.2 μ_hold 크기 정하기와 2단계 풀이

**가중합으로 풀 때**

다음 조건을 만족하면 실패 수가 항상 먼저 줄어듭니다($L_i$ = 머무는 slot 수).

$$
\lambda_3\,\mu_{hold} > \sum_i \max_j \big[\lambda_1 w_i \tau_j + \lambda_2 (L_i c_{ij} + c_{bus})\big]
$$

**$\mu_{hold}$를 정하기 어려우면 2단계 풀이** (Karsu et al. 2021 방식)
1. **1단계:** `lambda1 = 0; lambda2 = 0; lambda3 = 1; muHold = 1; maxFail = (항공편 수);`로 풉니다. 목적값이 최소 실패 수 $F^*$예요.
2. **2단계:** `lambda1 = 1; lambda2 = 1; lambda3 = 0; maxFail = F*;`로 다시 풉니다. 실패 수를 $F^*$로 묶은 채 승객 시간과 비용을 최소화해요.

### 7.3 도착–출발 짝 데이터가 없을 때

`arr[f] = dep[f] - 60`으로 넣으면 기획서 3차의 출발 기준 점유와 같아집니다. 식은 바꿀 필요가 없습니다.

---

## 8. 규모와 실행 팁

- **변수 수:** 대략 $\sum_i (\text{머무는 slot 수} \times \text{호환 주기장 수})$입니다.
  - 예를 들어 하루 300편, 평균 24 slot, 평균 60개 호환 주기장이라고 가정하면 약 43만 개예요.
  - 처음에는 피크 2~3시간이나 근접주기장 일부로 시험한 뒤 넓히세요.
- **라이선스:** 무료 Community Edition은 변수·제약이 각각 1,000개로 제한돼요. 시험 데이터 3개는 풀리지만, 실제 T2 데이터는 학교용 무료 라이선스(IBM Academic Initiative)가 필요해요.
- **오래 걸리면:** `cplex.epgap = 0.01`(1% 이내 해 허용)과 `cplex.tilim`을 설정하세요.
- **동치 축약:** L1 때문에 한 항공편의 $x_{ijt}$는 머무는 동안 값이 모두 같아요.
  - 그래서 $x_{ijt}$ 대신 시간 없는 $y_{ij}$ 하나로 바꾸고, C3-1·C3-2·C4를 slot마다 $\sum_{i: s_{it}=1} y_{ij}$로 쓰면 같은 해를 훨씬 작은 모형으로 얻어요.
  - 시간색인 구조는 나중의 확장(지연, 게이트 변경)을 위해 기획서에 그대로 두었으니, 축약은 계산이 정말 무거울 때만 쓰세요.

---

## 9. 결과 검증 체크리스트

해가 나오면 아래를 코드나 엑셀로 확인하세요(팀원안의 시험 방식).

1. 실패하지 않은 항공편은 머무는 모든 slot에서 정확히 한 주기장에 있다.
2. 각 항공편의 주기장은 머무는 동안 바뀌지 않는다.
3. 같은 주기장의 연속 두 항공편 사이에는 10분 이상 간격이 있다.
4. MARS 쌍 $(j, l) \in M$은 같은 slot에 동시에 쓰이지 않는다.
5. 인접 쌍 $(j, l) \in A$에 D+E, E+E 같은 금지 조합이 없다.
6. 모든 항공편이 호환 주기장($K_{ij} = 1$)에만 배정되었다.
7. $b_i = 1$인 항공편은 원격주기장에, $b_i = 0$인 항공편은 근접주기장에 있다.
8. 목적값 $Z_1, Z_2, Z_3$를 손으로 다시 계산해 출력과 맞춰 본다.

---

## 부록. Python(docplex) 구현 — 6장의 결과를 낸 코드

설치는 `pip install cplex docplex`입니다. 무료 버전이라 작은 시험 데이터만 풀 수 있어요.

```python
from docplex.mp.model import Model

Q_SCORE = {1: 0, 2: 0, 3: 0, 4: 1, 5: 2, 6: 2}   # A-C 0, D 1, E-F 2

def solve(flights, stands, k, g, A, M, c_bus, mu_hold, lam=(1, 1, 1)):
    # 전처리: s_it, delta_i, K_ij
    s = {(i, t): int(f["sta"] < 5 * t and 5 * (t - 1) < f["std"] + g)
         for i, f in flights.items() for t in range(1, k + 1)}
    delta = {i: min(t for t in range(1, k + 1) if s[i, t]) for i in flights}
    K = {(i, j): int(flights[i]["grade"] <= stands[j]["max_grade"]
                     and not (flights[i].get("a380") and stands[j].get("no_a380")))
         for i in flights for j in stands}

    mdl = Model("t2_stand_v3")
    keys = [(i, j, t) for i in flights for j in stands for t in range(1, k + 1)
            if s[i, t] and K[i, j]]                       # C2: 호환 조합만 변수 생성
    x = mdl.binary_var_dict(keys, name="x")
    h = mdl.binary_var_dict(list(flights), name="h")
    b = mdl.binary_var_dict(list(flights), name="b")
    X = lambda i, j, t: x.get((i, j, t), 0)

    for i in flights:                                     # C1
        for t in range(1, k + 1):
            if s[i, t]:
                mdl.add_constraint(mdl.sum(X(i, j, t) for j in stands) + h[i] == 1)
    for j in stands:                                      # C3-1
        for t in range(1, k + 1):
            mdl.add_constraint(mdl.sum(X(i, j, t) for i in flights) <= 1)
    for (j, l) in M:                                      # C3-2
        for t in range(1, k + 1):
            mdl.add_constraint(mdl.sum(X(i, j, t) + X(i, l, t) for i in flights) <= 1)
    for (j, l) in A:                                      # C4
        for t in range(1, k + 1):
            mdl.add_constraint(mdl.sum(Q_SCORE[flights[i]["grade"]] * (X(i, j, t) + X(i, l, t))
                                       for i in flights) <= 2)
    for (i, j, t) in keys:                                # L1
        if t < k and s[i, t + 1]:
            mdl.add_constraint(x[i, j, t + 1] == x[i, j, t])
    remote = [j for j in stands if stands[j]["remote"]]
    for i in flights:                                     # L2
        mdl.add_constraint(b[i] == mdl.sum(X(i, j, delta[i]) for j in remote))

    Z1 = mdl.sum(flights[i]["w"] * stands[j]["tau"] * X(i, j, delta[i]) for i in flights for j in stands)
    Z2 = mdl.sum(stands[j]["c"] * x[i, j, t] for (i, j, t) in keys) + c_bus * mdl.sum(b.values())
    Z3 = mu_hold * mdl.sum(h.values())
    mdl.minimize(lam[0] * Z1 + lam[1] * Z2 + lam[2] * Z3)

    sol = mdl.solve()
    assign = {i: ("FAIL" if h[i].solution_value > 0.5 else
                  next(j for (ii, j, t) in keys if ii == i and t == delta[i] and x[ii, j, t].solution_value > 0.5))
              for i in flights}
    return sol.objective_value, assign

# test1 (8:00 기준 분)
flights = {"A": {"grade": 5, "sta": 0,  "std": 20, "w": 300},
           "B": {"grade": 5, "sta": 10, "std": 25, "w": 280},
           "C": {"grade": 3, "sta": 5,  "std": 20, "w": 150}}
stands  = {"1": {"max_grade": 6, "remote": False, "tau": 5,  "c": 10},
           "2": {"max_grade": 6, "remote": False, "tau": 8,  "c": 10},
           "3": {"max_grade": 3, "remote": True,  "tau": 20, "c": 5}}
print(solve(flights, stands, k=12, g=10, A=[("1", "2")], M=[], c_bus=100, mu_hold=20000))
# -> (22700.0, {'A': 'FAIL', 'B': '1', 'C': '2'})
```

---

**근거:**
- Zoutendijk & Mitici (2021): 시간색인 구조, 식 (12)–(15)
- Ding et al. (2005): 배정 실패 최소화
- Diepen et al. (2012), Guépet et al. (2015): MARS·인접 제약
- Dijk et al. (2019): 주기장 배정
- Karsu et al. (2021): 단계별 목적
