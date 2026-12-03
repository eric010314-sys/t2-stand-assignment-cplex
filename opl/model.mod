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
