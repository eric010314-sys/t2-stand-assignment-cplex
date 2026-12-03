"""
T2 실제 규모 가상 데이터 생성기 → OPL .dat (opl/model.mod 와 python/t2_stand.py 공용)

구성 (기획서 기준):
  - 주기장 127개 = 근접 93 + 원격 34, 여기에 MARS 주기장 일부를 L/R 위치로 나눠 J 에 추가
  - 하루 288 slot (L = 00:00, 5분 단위), 안전간격 10분
  - 항공편: 오전·저녁 도착 피크, 기종 등급 분포는 T2(대형기 비중 높음) 가정

사용 예:
    python python/gen_t2_data.py                     # data/t2_full.dat (300편, seed 2026)
    python python/gen_t2_data.py --n 400 --seed 7 --out data/t2_400.dat
"""
import argparse
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GRADE = {"A": 1, "B": 2, "C": 3, "D": 4, "E": 5, "F": 6}


# ------------------------------------------------------------
# 주기장
# ------------------------------------------------------------
def make_stands(rng, n_contact=93, n_remote=34, remote_mix=None):
    """근접 93 (탑승교, 콘코스 4개 구역) + 원격 34. MARS 6곳은 L/R 위치 추가."""
    stands = []          # dict(id, maxGrade, remote, noA380, tau, cost, zone)
    # 근접 주기장: 구역별 개수와 등급 구성 (본관 동/서, 탑승동 동/서 가정)
    if n_contact == 93:
        zones = [("E", 24), ("W", 24), ("CE", 23), ("CW", 22)]      # 합 93 (T2)
    else:                                                          # 4개 구역에 고르게 나눔
        base, rem = divmod(n_contact, 4)
        zones = [(z, base + (1 if n < rem else 0)) for n, z in enumerate(["E", "W", "CE", "CW"])]
        zones = [z for z in zones if z[1] > 0]
    num = 230
    for z, cnt in zones:
        for n in range(cnt):
            # 구역 중앙일수록 대형기 주기장, 끝단은 C급 위주
            pos = abs(n - (cnt - 1) / 2) / ((cnt - 1) / 2) if cnt > 1 else 0.0   # 0(중앙) ~ 1(끝)
            r = rng.random()
            if pos < 0.25 and r < 0.45:
                g = "F"
            elif pos < 0.75 and r < 0.80:
                g = "E"
            elif r < 0.12:
                g = "D"
            else:
                g = "E" if r < 0.45 else "C"
            base_tau = {"E": 4, "W": 4, "CE": 9, "CW": 9}[z]           # 탑승동은 셔틀트레인 포함
            tau = base_tau + round(6 * pos) + rng.choice([0, 1])
            stands.append(dict(id=str(num), maxGrade=g, remote=0, noA380=0, tau=tau, cost=10, zone=z))
            num += 1
    # F급 근접 중 A380 가능은 일부만 (나머지 747-8 전용)
    fstands = [s for s in stands if s["maxGrade"] == "F"]
    for s in fstands[max(1, len(fstands) // 2):]:            # A380 가능 자리는 최소 1곳
        s["noA380"] = 1
    # 원격 주기장 34개: F급 4 (747-8 가능, A380 불가) + E급 8 + C급 22
    if remote_mix:                                                 # 직접 지정 (F, E, C 개수)
        n_rf, n_re, n_rc = remote_mix
        assert n_rf + n_re + n_rc == n_remote, "--remote-mix 합이 --remote 와 달라요"
    else:
        n_rf = max(1, round(n_remote * 4 / 34)) if n_remote else 0  # T2 비율: F 4 / E 8 / C 22
        n_re = round(n_remote * 8 / 34)
    for n in range(n_remote):
        g = "F" if n < n_rf else ("E" if n < n_rf + n_re else "C")
        stands.append(dict(id=f"R{n + 1:02d}", maxGrade=g, remote=1, noA380=1,
                           tau=18 + (n // 6) * 2 + rng.choice([0, 1, 2]), cost=5, zone="R"))
    assert sum(1 - s["remote"] for s in stands) == n_contact and len(stands) == n_contact + n_remote

    # MARS: E·F급 근접 주기장 6곳을 C급 L/R 두 위치로 나눠 쓸 수 있게 함
    mars_bases = [s for s in stands if not s["remote"] and s["maxGrade"] in "EF"][::8][:max(1, round(6 * n_contact / 93))]
    mars, extra = [], []
    for s in mars_bases:
        for side in "LR":
            sub = dict(s, id=s["id"] + side, maxGrade="C", noA380=0, tau=s["tau"] + 1)
            extra.append(sub)
            mars.append((s["id"], sub["id"]))        # 큰 위치 ↔ L, 큰 위치 ↔ R 동시 사용 금지
    # 원래 위치 바로 뒤에 배치 (출력 가독성)
    out = []
    for s in stands:
        out.append(s)
        out.extend(e for e in extra if e["id"][:-1] == s["id"])

    # 인접 간섭 쌍: 같은 구역에서 이웃한 대형기(E·F) 주기장 중 날개 끝 간격이 좁은 곳
    adj = []
    contact = [s for s in stands if not s["remote"]]
    for a, b in zip(contact, contact[1:]):
        if a["zone"] == b["zone"] and a["maxGrade"] in "EF" and b["maxGrade"] in "EF" and rng.random() < 0.35:
            adj.append((a["id"], b["id"]))
    remote = [s for s in stands if s["remote"] and s["maxGrade"] in "EF"]
    for a, b in zip(remote, remote[1:]):
        if rng.random() < 0.5:
            adj.append((a["id"], b["id"]))
    return out, adj, mars


# ------------------------------------------------------------
# 항공편
# ------------------------------------------------------------
def make_flights(rng, n, g=10, day=1440):
    """도착 시각: 새벽(미주발)·오전·저녁 피크 혼합. 체류시간은 등급별."""
    waves = [(330, 60, 0.30), (600, 90, 0.25), (1050, 90, 0.30), (780, 200, 0.15)]  # (평균분, 표준편차, 비중)
    grades = [("C", 0.38), ("D", 0.04), ("E", 0.52), ("F", 0.06)]
    stay = {"C": (50, 100), "D": (70, 130), "E": (90, 180), "F": (120, 210)}
    paxr = {"C": (130, 190), "D": (180, 240), "E": (220, 340), "F": (330, 480)}
    flights = []
    a380_left = 4
    for i in range(n):
        mu, sd, _ = rng.choices(waves, weights=[w[2] for w in waves])[0]
        gr = rng.choices([x[0] for x in grades], weights=[x[1] for x in grades])[0]
        lo, hi = stay[gr]
        dur = rng.randint(lo, hi)
        if rng.random() < 0.08:                                   # 장시간 체류(정비·야간 대기)
            dur = rng.randint(240, 480)
        arr = int(rng.gauss(mu, sd))
        arr = max(0, min(arr, day - g - lo - 5))
        dep = min(arr + dur, day - g - 5)                          # 분석 창 안에서 출발
        a380 = 1 if gr == "F" and a380_left > 0 and rng.random() < 0.6 else 0
        a380_left -= a380
        flights.append(dict(id=f"F{i + 1:03d}",
                            grade=gr, arr=arr, dep=dep,
                            pax=rng.randint(*paxr[gr]), a380=a380))
    flights.sort(key=lambda f: f["arr"])
    for n, f in enumerate(flights):                               # 도착 순서대로 번호
        f["id"] = f"F{n + 1:03d}"
    return flights


def mu_hold_bound(flights, stands, cbus, g, lam=(1, 1, 1)):
    """7.2절 조건: λ3·μ > Σ_i max_j [λ1 w τ_j + λ2 (L_i c_j + c_bus)]"""
    tmax = max(s["tau"] for s in stands)
    cmax = max(s["cost"] for s in stands)
    tot = 0
    for f in flights:
        L = len([t for t in range(1, 289) if f["arr"] < 5 * t and 5 * (t - 1) < f["dep"] + g])
        tot += lam[0] * f["pax"] * tmax + lam[1] * (L * cmax + cbus)
    return tot / lam[2]


# ------------------------------------------------------------
# .dat 출력
# ------------------------------------------------------------
def write_dat(path, flights, stands, adj, mars, g=10, k=288, cbus=100, seed=None):
    q = lambda s: f'"{s}"'
    lines = lambda xs, per=12: ",\n            ".join(", ".join(xs[i:i + per]) for i in range(0, len(xs), per))
    mu = mu_hold_bound(flights, stands, cbus, g)
    mu = float(int(mu // 1000 + 1) * 1000)
    nc = sum(1 for s in stands if not s["remote"] and s["id"][-1] not in "LR")
    nr = sum(1 for s in stands if s["remote"])
    txt = f"""// T2 실제 규모 가상 데이터 (gen_t2_data.py, seed={seed})
// L = 00:00, 시각은 L 부터 잰 분. 항공편 {len(flights)}편, 주기장 {nc + nr}개(근접 {nc}, 원격 {nr}) + MARS 분할 위치 {len(stands) - nc - nr}개
// muHold 는 7.2절 조건(Σ_i max_j[...])을 만족하도록 자동 계산

F        = {{{lines([q(f["id"]) for f in flights], 10)}}};
grade    = [{lines([str(GRADE[f["grade"]]) for f in flights], 30)}];
arr      = [{lines([str(f["arr"]) for f in flights], 20)}];
dep      = [{lines([str(f["dep"]) for f in flights], 20)}];
pax      = [{lines([str(f["pax"]) for f in flights], 20)}];
isA380   = [{lines([str(f["a380"]) for f in flights], 30)}];

J        = {{{lines([q(s["id"]) for s in stands], 12)}}};
maxGrade = [{lines([str(GRADE[s["maxGrade"]]) for s in stands], 30)}];
remote   = [{lines([str(s["remote"]) for s in stands], 30)}];
noA380   = [{lines([str(s["noA380"]) for s in stands], 30)}];
tau      = [{lines([str(s["tau"]) for s in stands], 30)}];
cost     = [{lines([str(s["cost"]) for s in stands], 30)}];

Adj      = {{{lines([f'<{q(a)}, {q(b)}>' for a, b in adj], 6)}}};
Mars     = {{{lines([f'<{q(a)}, {q(b)}>' for a, b in mars], 6)}}};

k = {k};  g = {g};  cBus = {cbus};  muHold = {mu:.0f};
lambda1 = 1;  lambda2 = 1;  lambda3 = 1;
maxFail = {len(flights)};
"""
    Path(path).write_text(txt, encoding="utf-8")
    return mu


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=300, help="항공편 수")
    ap.add_argument("--contact", type=int, default=93, help="근접 주기장 수")
    ap.add_argument("--remote", type=int, default=34, help="원격 주기장 수")
    ap.add_argument("--remote-mix", default=None,
                    help="원격 주기장 등급 구성 F,E,C 개수 (예: 2,4,2). 생략하면 T2 비율(4:8:22)")
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--out", default=str(ROOT / "data" / "t2_full.dat"))
    a = ap.parse_args()
    rng = random.Random(a.seed)
    mix = tuple(int(v) for v in a.remote_mix.split(",")) if a.remote_mix else None
    stands, adj, mars = make_stands(rng, a.contact, a.remote, mix)
    flights = make_flights(rng, a.n)
    mu = write_dat(a.out, flights, stands, adj, mars, seed=a.seed)

    # 요약
    from collections import Counter
    conc = [sum(1 for f in flights if f["arr"] < 5 * t and 5 * (t - 1) < f["dep"] + 10) for t in range(1, 289)]
    peak = max(conc)
    print(f"저장: {a.out}")
    print(f"항공편 {len(flights)}편  등급 {dict(sorted(Counter(f['grade'] for f in flights).items()))}  "
          f"A380 {sum(f['a380'] for f in flights)}편")
    print(f"주기장 위치 {len(stands)}개  등급 {dict(sorted(Counter(s['maxGrade'] for s in stands).items()))}  "
          f"인접쌍 {len(adj)}  MARS쌍 {len(mars)}")
    print(f"동시 체류 최대 {peak}대 (slot {conc.index(peak) + 1}, {(conc.index(peak)) * 5 // 60:02d}:{(conc.index(peak)) * 5 % 60:02d})"
          f"  E·F급 동시 최대 {max(sum(1 for f in flights if f['grade'] in 'EF' and f['arr'] < 5*t and 5*(t-1) < f['dep'] + 10) for t in range(1, 289))}대")
    print(f"muHold = {mu:,.0f}")


if __name__ == "__main__":
    main()
