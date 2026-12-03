"""
T2 주기장 배정 통합 모형 (최종 v3) — Python(docplex) 구현

opl/model.mod 와 같은 모형을 docplex 로 구현한 것. data/*.dat (OPL 데이터 파일)을 그대로 읽는다.

사용 예:
    python python/t2_stand.py data/test1.dat
    python python/t2_stand.py data/test1.dat --fail-option A      # 7.1 옵션 A
    python python/t2_stand.py data/test1.dat --fail-option B      # 7.1 옵션 B
    python python/t2_stand.py data/test1.dat --two-stage          # 7.2 2단계 풀이
    python python/t2_stand.py --all                               # 시험 데이터 3개 + 기대값 비교
"""
import argparse
import ast
import re
import sys
import time
from pathlib import Path

from docplex.mp.model import Model

import report as rpt

ROOT = Path(__file__).resolve().parent.parent


# ============================================================
# .dat 파서 (이 프로젝트의 단순한 OPL 데이터 형식용)
# ============================================================
def read_dat(path):
    text = Path(path).read_text(encoding="utf-8")
    text = re.sub(r"//[^\n]*", "", text)                 # 주석 제거
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    data = {}
    for stmt in text.split(";"):
        stmt = stmt.strip()
        if not stmt:
            continue
        name, value = (s.strip() for s in stmt.split("=", 1))
        py = value.replace("<", "(").replace(">", ")").replace("{", "[").replace("}", "]")
        py = re.sub(r"\(([^()]*)\)", lambda m: "(" + m.group(1) + ",)", py)  # 튜플 표기 통일
        data[name] = ast.literal_eval(py)
    return data


def build_instance(d):
    """OPL 배열(집합 순서)을 항공편/주기장 dict 로 변환."""
    flights = {f: {"grade": d["grade"][n], "sta": d["arr"][n], "std": d["dep"][n],
                   "w": d["pax"][n], "a380": d["isA380"][n] == 1}
               for n, f in enumerate(d["F"])}
    stands = {j: {"max_grade": d["maxGrade"][n], "remote": d["remote"][n] == 1,
                  "no_a380": d["noA380"][n] == 1, "tau": d["tau"][n], "c": d["cost"][n]}
              for n, j in enumerate(d["J"])}
    params = {k: d[k] for k in ("k", "g", "cBus", "muHold", "lambda1", "lambda2", "lambda3", "maxFail")}
    adj = [tuple(p) for p in d["Adj"]]
    mars = [tuple(p) for p in d["Mars"]]
    for (j, l) in adj + mars:
        assert j in stands and l in stands, f"쌍 ({j}, {l}) 의 주기장이 J 에 없음"
    return flights, stands, adj, mars, params


# ============================================================
# 모형
# ============================================================
def q_score(grade):                       # A~C 0, D 1, E~F 2
    return 0 if grade <= 3 else (1 if grade == 4 else 2)


def preprocess(flights, stands, k, g):
    T = range(1, k + 1)
    s = {(i, t): int(f["sta"] < 5 * t and 5 * (t - 1) < f["std"] + g) for i, f in flights.items() for t in T}
    for i in flights:
        if not any(s[i, t] for t in T):
            raise ValueError(f"항공편 {i} 가 분석 구간(1..{k} slot) 안에 머무르지 않음")
    delta = {i: min(t for t in T if s[i, t]) for i in flights}
    K = {(i, j): int(flights[i]["grade"] <= stands[j]["max_grade"]
                     and not (flights[i]["a380"] and stands[j]["no_a380"]))
         for i in flights for j in stands}
    return s, delta, K


def solve(flights, stands, adj, mars, p, fail_option="base", time_limit=600, mip_gap=0.0, log=False, sweep=None):
    k, g = p["k"], p["g"]
    T = range(1, k + 1)
    s, delta, K = preprocess(flights, stands, k, g)

    t0 = time.perf_counter()
    mdl = Model("t2_stand_v3")
    keys = [(i, j, t) for i in flights for j in stands for t in T if s[i, t] and K[i, j]]   # C2
    x = mdl.binary_var_dict(keys, name="x")
    h = mdl.binary_var_dict(list(flights), name="h")
    b = mdl.binary_var_dict(list(flights), name="b")
    X = lambda i, j, t: x.get((i, j, t), 0)

    # (C1) 머무는 slot 마다 주기장 1곳 또는 배정 실패
    by_it = {}
    for (i, j, t) in keys:
        by_it.setdefault((i, t), []).append(x[i, j, t])
    mdl.add_constraints(
        (mdl.sum(by_it.get((i, t), [])) + h[i] == 1, f"C1_{i}_{t}")
        for i in flights for t in T if s[i, t])
    by_jt = {}                                            # (j, t) -> [(i, x)]  빠른 조회용 색인
    for (i, j, t) in keys:
        by_jt.setdefault((j, t), []).append((i, x[i, j, t]))
    q = {i: q_score(f["grade"]) for i, f in flights.items()}

    # (C3-1) 한 자리에 한 대 (안전간격은 s 에 포함)
    mdl.add_constraints(
        (mdl.sum(v for _, v in lst) <= 1, f"C31_{j}_{t}")
        for (j, t), lst in by_jt.items() if len(lst) > 1)
    # (C3-2) MARS 쌍 동시 사용 금지
    mdl.add_constraints(
        (mdl.sum(v for _, v in by_jt.get((j, t), []) + by_jt.get((l, t), [])) <= 1, f"C32_{j}_{l}_{t}")
        for (j, l) in mars for t in T
        if len(by_jt.get((j, t), [])) + len(by_jt.get((l, t), [])) > 1)
    # (C4) 인접 주기장 크기 점수 합 <= 2
    def c4_terms(j, l, t):
        return [(q[i], v) for i, v in by_jt.get((j, t), []) + by_jt.get((l, t), []) if q[i] > 0]
    mdl.add_constraints(
        (mdl.scal_prod([v for _, v in tm], [c for c, _ in tm]) <= 2, f"C4_{j}_{l}_{t}")
        for (j, l) in adj for t in T for tm in [c4_terms(j, l, t)] if tm)
    # (L1) 머무는 동안 자리 유지
    mdl.add_constraints(
        (x[i, j, t + 1] == x[i, j, t], f"L1_{i}_{j}_{t}")
        for (i, j, t) in keys if t < k and s[i, t + 1])
    # (L2) 기준 slot 에 원격이면 버스
    for i in flights:
        mdl.add_constraint(b[i] == mdl.sum(X(i, j, delta[i]) for j in stands if stands[j]["remote"]), f"L2_{i}")
    # (선택) 실패 수 상한 (2단계 풀이용)
    mdl.add_constraint(mdl.sum(h.values()) <= p["maxFail"], "maxFail")

    # 목적함수
    Z1 = mdl.sum(flights[i]["w"] * stands[j]["tau"] * X(i, j, delta[i]) for i in flights for j in stands)
    if fail_option == "A":                   # 7.1 옵션 A : 실패 승객을 가장 먼 자리로 계산
        tau_max = max(st["tau"] for st in stands.values())
        Z1 = Z1 + mdl.sum(flights[i]["w"] * tau_max * h[i] for i in flights)
    Z2 = mdl.scal_prod([x[e] for e in keys], [stands[e[1]]["c"] for e in keys]) + p["cBus"] * mdl.sum(b.values())
    if fail_option == "B":                   # 7.1 옵션 B : 승객 수 비례 페널티
        Z3 = p["muHold"] * mdl.sum(flights[i]["w"] * h[i] for i in flights)
    else:
        Z3 = p["muHold"] * mdl.sum(h.values())
    mdl.parameters.timelimit = time_limit
    mdl.parameters.mip.tolerances.mipgap = mip_gap

    if sweep is not None:                    # 민감도 분석: 모델은 한 번만 만들고 가중치만 바꿔 다시 풂
        out = []
        for (l1, l2, l3) in sweep:
            mdl.minimize(l1 * Z1 + l2 * Z2 + l3 * Z3)
            ts = time.perf_counter()
            sol = mdl.solve()
            if sol is None:
                raise RuntimeError(f"해를 찾지 못함 (λ={l1},{l2},{l3}): {mdl.solve_details.status}")
            fail = sum(h[i].solution_value > 0.5 for i in flights)
            bus = sum(b[i].solution_value > 0.5 for i in flights)
            out.append(dict(lambda1=l1, lambda2=l2, lambda3=l3, obj=sol.objective_value,
                            Z1=Z1.solution_value, Z2=Z2.solution_value, Z3=Z3.solution_value,
                            fail=fail, bus=bus, contact=len(flights) - fail - bus,
                            gap=mdl.solve_details.mip_relative_gap, sec=time.perf_counter() - ts))
        return out

    mdl.minimize(p["lambda1"] * Z1 + p["lambda2"] * Z2 + p["lambda3"] * Z3)
    t1 = time.perf_counter()
    sol = mdl.solve(log_output=log)
    t2 = time.perf_counter()
    if sol is None:
        raise RuntimeError(f"해를 찾지 못함: {mdl.solve_details.status}")

    assign = {}
    for i in flights:
        if h[i].solution_value > 0.5:
            assign[i] = "FAIL"
        else:
            assign[i] = next(j for j in stands if (i, j, delta[i]) in x and x[i, j, delta[i]].solution_value > 0.5)
    occ = {e: 1 for e in keys if x[e].solution_value > 0.5}
    return {
        "obj": sol.objective_value,
        "Z1": Z1.solution_value, "Z2": Z2.solution_value, "Z3": Z3.solution_value,
        "assign": assign,
        "bus": {i: b[i].solution_value > 0.5 for i in flights},
        "occ": occ, "s": s, "delta": delta, "K": K,
        "n_vars": mdl.number_of_variables, "n_cons": mdl.number_of_constraints,
        "status": str(mdl.solve_details.status),
        "build_sec": t1 - t0, "solve_sec": t2 - t1,
        "gap": mdl.solve_details.mip_relative_gap,
        "best_bound": mdl.solve_details.best_bound,
    }


def solve_two_stage(flights, stands, adj, mars, p, **kw):
    """7.2 : 1단계 최소 실패 수 F*, 2단계 실패 수 <= F* 로 묶고 Z1 + Z2 최소화."""
    p1 = dict(p, lambda1=0, lambda2=0, lambda3=1, muHold=1, maxFail=len(flights))
    r1 = solve(flights, stands, adj, mars, p1, **kw)
    f_star = int(round(r1["obj"]))
    p2 = dict(p, lambda1=1, lambda2=1, lambda3=0, maxFail=f_star)
    r2 = solve(flights, stands, adj, mars, p2, **kw)
    r2["F_star"] = f_star
    return r2


# ============================================================
# 9장 결과 검증 체크리스트
# ============================================================
def verify(flights, stands, adj, mars, p, r):
    k, g = p["k"], p["g"]
    s, delta, K, occ, assign = r["s"], r["delta"], r["K"], r["occ"], r["assign"]
    T = range(1, k + 1)
    errs = []
    at = {}                                           # (j, t) -> [i]
    for (i, j, t) in occ:
        at.setdefault((j, t), []).append(i)

    for i in flights:
        stay = [t for t in T if s[i, t]]
        if assign[i] == "FAIL":
            if any(ii == i for (ii, _, _) in occ):
                errs.append(f"[1] 실패 편 {i} 가 주기장을 점유")
            continue
        for t in stay:                                # 1, 2
            js = [j for j in stands if (i, j, t) in occ]
            if len(js) != 1:
                errs.append(f"[1] {i} slot {t} 주기장 수 {len(js)}")
            elif js[0] != assign[i]:
                errs.append(f"[2] {i} slot {t} 에 주기장 변경 ({assign[i]} -> {js[0]})")
        if not K[i, assign[i]]:                       # 6
            errs.append(f"[6] {i} 비호환 주기장 {assign[i]}")
        if r["bus"][i] != stands[assign[i]]["remote"]:  # 7
            errs.append(f"[7] {i} 버스 표시 불일치")

    for (j, t), lst in at.items():                    # 3 (한 자리 한 대)
        if len(lst) > 1:
            errs.append(f"[3] 주기장 {j} slot {t} 에 {lst}")
    by_stand = {}                                     # 3 (분 단위 간격 확인)
    for i, j in assign.items():
        if j != "FAIL":
            by_stand.setdefault(j, []).append(i)
    for j, lst in by_stand.items():
        lst.sort(key=lambda i: flights[i]["sta"])
        for a, c in zip(lst, lst[1:]):
            if flights[c]["sta"] - flights[a]["std"] < g:
                errs.append(f"[3] 주기장 {j}: {a} 출발 후 {c} 도착 간격 < {g}분")
    for (j, l) in mars:                               # 4
        for t in T:
            if at.get((j, t)) and at.get((l, t)):
                errs.append(f"[4] MARS ({j},{l}) slot {t} 동시 사용")
    for (j, l) in adj:                                # 5
        for t in T:
            sc = sum(q_score(flights[i]["grade"]) for i in at.get((j, t), []) + at.get((l, t), []))
            if sc > 2:
                errs.append(f"[5] 인접 ({j},{l}) slot {t} 점수 {sc}")

    # 8 : 목적값 재계산 (기본 식 기준)
    Z1 = sum(flights[i]["w"] * stands[j]["tau"] for i, j in assign.items() if j != "FAIL")
    Z2 = sum(stands[j]["c"] for (_, j, _) in occ) + p["cBus"] * sum(r["bus"].values())
    Z3 = p["muHold"] * sum(1 for j in assign.values() if j == "FAIL")
    return errs, (Z1, Z2, Z3)


# ============================================================
# 실행
# ============================================================
def report(name, flights, stands, adj, mars, p, r):
    print(f"=== {name} ===")
    if "F_star" in r:
        print(f"1단계 최소 실패 수 F* = {r['F_star']}")
    print(f"status = {r['status']}   vars / cons = {r['n_vars']:,} / {r['n_cons']:,}   "
          f"build {r['build_sec']:.1f}s  solve {r['solve_sec']:.1f}s  gap {r['gap']:.4%}")
    print(f"Objective = {r['obj']:,.2f}   Z1 = {r['Z1']:,.2f}   Z2 = {r['Z2']:,.2f}   Z3 = {r['Z3']:,.2f}")
    for i, j in r["assign"].items():
        print(f"  {i} : FAIL" if j == "FAIL" else f"  {i} -> stand {j}{'   (bus)' if r['bus'][i] else ''}")
    errs, (z1, z2, z3) = verify(flights, stands, adj, mars, p, r)
    print(f"검증: {'통과' if not errs else '실패'}   (재계산 Z1={z1:,.0f}, Z2={z2:,.0f}, Z3={z3:,.0f}, 기본식 기준)")
    for e in errs:
        print("   ", e)
    return errs, (z1, z2, z3)


EXPECTED = {   # 문서 6장
    "test1": ({"A": "FAIL", "B": "1", "C": "2"}, 22700),
    "test2": ({"X": "236R", "Y": "R1", "Z": "R2"}, 10260),
    "test3": ({"P": "S1", "Q": "S2", "R": "S1"}, 6025),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dat", nargs="?")
    ap.add_argument("--all", action="store_true", help="data/test1~3.dat 를 풀고 6장 기대값과 비교")
    ap.add_argument("--fail-option", choices=["base", "A", "B"], default="base")
    ap.add_argument("--two-stage", action="store_true")
    ap.add_argument("--tilim", type=float, default=600)
    ap.add_argument("--gap", type=float, default=0.0)
    ap.add_argument("--log", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "results"), help="결과 저장 폴더")
    a = ap.parse_args()
    kw = dict(fail_option=a.fail_option, time_limit=a.tilim, mip_gap=a.gap, log=a.log)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    suffix = ("_opt" + a.fail_option if a.fail_option != "base" else "") + ("_2stage" if a.two_stage else "")

    def run(dat_path, name):
        inst = build_instance(read_dat(dat_path))
        r = solve_two_stage(*inst, **kw) if a.two_stage else solve(*inst, **kw)
        errs, rec = report(name, *inst, r)
        label = name + (f" (옵션 {a.fail_option})" if a.fail_option != "base" else "") + (" (2단계)" if a.two_stage else "")
        record = rpt.run_record(name + suffix, *inst, r, errs, rec, label=label)
        rpt.save_csv_json(record, out)
        return r, errs, record

    if a.all:
        ok, records = True, []
        for name, (exp_assign, exp_obj) in EXPECTED.items():
            r, errs, record = run(ROOT / "data" / f"{name}.dat", name)
            records.append(record)
            if a.fail_option == "base" and not a.two_stage:
                match = r["assign"] == exp_assign and abs(r["obj"] - exp_obj) < 1e-6
                print(f"기대값(6장) 일치: {'예' if match else '아니오'}")
                ok &= match
            ok &= not errs
            print()
        rpt.save_summary_csv(records, out / f"summary{suffix}.csv")
        rpt.save_html(records, out / f"report{suffix}.html")
        print(f"결과 저장: {out}/report{suffix}.html, summary{suffix}.csv, test*_assignment.csv, test*_result.json")
        sys.exit(0 if ok else 1)

    if not a.dat:
        ap.error("dat 파일 또는 --all 을 지정하세요")
    name = Path(a.dat).stem
    r, errs, record = run(a.dat, name)
    rpt.save_html([record], out / f"{name}{suffix}.html", title=f"T2 주기장 배정 결과 — {record['label']}")
    print(f"결과 저장: {out}/{name}{suffix}.html, {name}{suffix}_assignment.csv, {name}{suffix}_result.json")
    sys.exit(1 if errs else 0)


if __name__ == "__main__":
    main()
