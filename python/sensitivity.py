"""
λ1, λ2, λ3 민감도 분석 (최종 시나리오: 근접 22 / 원격 8 / 140편, seed 2026)

방법
  1단계  λ1:λ2 비율 탐색 (λ2 = 1, λ3 = 1 고정 → 실패 수는 최소로 고정된 상태)
         · Z1(승객 이동시간)과 Z2(운영비+버스비)의 맞교환(Pareto) 곡선을 구함
         · 각 목적을 변동 범위로 정규화해, 이상점(Z1 최소, Z2 최소)에 가장 가까운 절충해(knee)를 고름
  2단계  λ3 탐색 (1단계에서 고른 λ1, λ2 고정)
         · 실패 수가 최소값에 고정되기 시작하는 문턱값을 찾고, 그 위의 안정 구간에서 λ3 를 고름

모델은 한 번만 만들고 목적함수 가중치만 바꿔 다시 풂 (t2_stand.solve(sweep=...)).

사용:  python python/sensitivity.py [data/data_v1]
출력:  results/sensitivity.csv, results/sensitivity.html
"""
import csv
import json
import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import t2_stand as M

ROOT = M.ROOT
DAT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "data_v1"

L1_GRID = [0, 0.001, 0.003, 0.005, 0.01, 0.015, 0.02, 0.025, 0.03, 0.04, 0.05, 0.07, 0.1, 0.2, 0.3, 0.5, 1, 3, 10]
L3_GRID = [0, 1e-5, 3e-5, 1e-4, 2e-4, 3e-4, 5e-4, 7e-4, 1e-3, 1.5e-3, 2e-3, 3e-3, 5e-3, 0.01, 0.03, 0.1, 0.3, 1]


def main():
    t0 = time.time()
    inst = M.build_instance(M.read_dat(DAT))
    flights, stands, adj, mars, p = inst
    mu = p["muHold"]
    n = len(flights)

    # ---------- 1단계: λ1 탐색 (λ2 = 1, λ3 = 1) + 양 끝점 (λ2 = 0) ----------
    s1 = M.solve(*inst, time_limit=120, sweep=[(l1, 1, 1) for l1 in L1_GRID] + [(1, 0, 1)])
    stage1, z2_only_end = s1[:-1], s1[-1]
    # 정규화 범위: Z1 은 λ2=0 (Z1 만 최소) ~ λ1=0 (Z2 만 최소), Z2 는 그 반대
    z1_min, z1_max = z2_only_end["Z1"], stage1[0]["Z1"]
    z2_min, z2_max = stage1[0]["Z2"], z2_only_end["Z2"]
    r1, r2 = z1_max - z1_min, z2_max - z2_min
    for r in stage1:
        r["Z1n"] = (r["Z1"] - z1_min) / r1
        r["Z2n"] = (r["Z2"] - z2_min) / r2
        r["dist"] = math.hypot(r["Z1n"], r["Z2n"])
    knee = min(stage1, key=lambda r: r["dist"])
    lam1 = knee["lambda1"]
    lam1_norm = r2 / r1            # 범위 정규화 가중치 비 (1/R1 : 1/R2) 참고값

    # λ1 절충 구간: 이상점까지 거리가 knee 의 115% 이내인 λ1 범위
    same = [r["lambda1"] for r in stage1 if r["dist"] <= knee["dist"] * 1.15]

    # ---------- 2단계: λ3 탐색 (λ1 = knee, λ2 = 1) ----------
    stage2 = M.solve(*inst, time_limit=120, sweep=[(lam1, 1, l3) for l3 in L3_GRID])
    f_min = min(r["fail"] for r in stage2)
    ref = stage2[-1]
    stable = [r for r in stage2 if r["fail"] == f_min and abs(r["Z1"] - ref["Z1"]) < 1e-6 and abs(r["Z2"] - ref["Z2"]) < 1e-6]
    l3_threshold = min(r["lambda3"] for r in stable)
    # 안정 구간 안에서 문턱값의 10배 이상 여유를 둔 값 (격자에서 선택)
    l3_pick = min((r["lambda3"] for r in stable if r["lambda3"] >= 10 * l3_threshold), default=1)
    final = next(r for r in stage2 if r["lambda3"] == l3_pick)

    # 기존 기본값 (λ=1,1,1) 결과
    base = next(r for r in stage1 if r["lambda1"] == 1)

    summary = dict(
        data=DAT.name, flights=n, muHold=mu,
        z1_range=[z1_min, z1_max], z2_range=[z2_min, z2_max], lam1_norm=lam1_norm,
        knee=knee, lam1_stable=[min(same), max(same)],
        f_min=f_min, l3_threshold=l3_threshold, l3_pick=l3_pick,
        penalty_threshold=l3_threshold * mu, penalty_pick=l3_pick * mu,
        final=final, base=base, sec=time.time() - t0,
    )

    out = ROOT / "results"
    with open(out / "sensitivity.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["stage", "lambda1", "lambda2", "lambda3", "Z1", "Z2", "Z3", "objective",
                    "contact", "bus", "fail", "Z1_norm", "Z2_norm", "dist_to_ideal"])
        for r in stage1:
            w.writerow(["1:lambda1", r["lambda1"], r["lambda2"], r["lambda3"], r["Z1"], r["Z2"], r["Z3"], r["obj"],
                        r["contact"], r["bus"], r["fail"], round(r["Z1n"], 4), round(r["Z2n"], 4), round(r["dist"], 4)])
        r = z2_only_end
        w.writerow(["1:end(l2=0)", r["lambda1"], r["lambda2"], r["lambda3"], r["Z1"], r["Z2"], r["Z3"], r["obj"],
                    r["contact"], r["bus"], r["fail"], "", "", ""])
        for r in stage2:
            w.writerow(["2:lambda3", r["lambda1"], r["lambda2"], r["lambda3"], r["Z1"], r["Z2"], r["Z3"], r["obj"],
                        r["contact"], r["bus"], r["fail"], "", "", ""])

    html = TEMPLATE.replace("__DATA__", json.dumps(
        dict(summary=summary, stage1=stage1, stage2=stage2, end=z2_only_end), ensure_ascii=False))
    (out / "sensitivity.html").write_text(html, encoding="utf-8")

    print(f"데이터 {DAT.name}: {n}편, muHold {mu:,.0f}   (총 {summary['sec']:.1f}초, 풀이 {len(stage1) + 1 + len(stage2)}회)")
    print(f"[1단계] Z1 범위 {z1_min:,.0f}~{z1_max:,.0f}, Z2 범위 {z2_min:,.0f}~{z2_max:,.0f}  → 범위 정규화 λ1/λ2 = {lam1_norm:.4f}")
    print(f"        knee: λ1 = {lam1} (λ2 = 1)  근접 {knee['contact']} / 버스 {knee['bus']} / 실패 {knee['fail']}"
          f"   절충 구간(거리 ≤ knee×1.15) λ1 ∈ [{min(same)}, {max(same)}]")
    print(f"[2단계] 실패 최소 {f_min}편, 해가 고정되는 λ3 문턱 {l3_threshold} (실패 1편당 {l3_threshold * mu:,.0f})"
          f"  → 선택 λ3 = {l3_pick} (1편당 {l3_pick * mu:,.0f})")
    print(f"[최종] λ1 = {lam1}, λ2 = 1, λ3 = {l3_pick}   Z1 {final['Z1']:,.0f}  Z2 {final['Z2']:,.0f}  "
          f"근접 {final['contact']} / 버스 {final['bus']} / 실패 {final['fail']}")
    print(f"[비교] 기본 λ=(1,1,1)    Z1 {base['Z1']:,.0f}  Z2 {base['Z2']:,.0f}  "
          f"근접 {base['contact']} / 버스 {base['bus']} / 실패 {base['fail']}")
    print(f"저장: {out / 'sensitivity.html'}, {out / 'sensitivity.csv'}")


TEMPLATE = r"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>λ 민감도 분석 — T2 주기장 배정</title>
<style>
.viz-root {
  color-scheme: light;
  --page: #f9f9f9; --surface-1: #ffffff; --text-primary: #191919; --text-secondary: #666666;
  --grid: #e7e7e7; --axis: #c2c2c2; --border: rgba(11,11,11,0.10);
  --contact: #257de0; --remote: #f47230; --fail: #dc3c3d; --line: #257de0; --pick: #191919; --band: rgba(37,125,224,0.08);
}
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) .viz-root {
    color-scheme: dark;
    --page: #0b0b0b; --surface-1: #191919; --text-primary: #efefef; --text-secondary: #9c9c9c;
    --grid: #303030; --axis: #474747; --border: rgba(255,255,255,0.10);
    --contact: #338ced; --remote: #e76624; --fail: #dc3c3d; --line: #338ced; --pick: #efefef; --band: rgba(51,140,237,0.12);
  }
}
* { box-sizing: border-box; } body { margin: 0; }
.viz-root { background: var(--page); color: var(--text-primary); min-height: 100vh; padding: 32px 24px 64px;
  font: 14px/1.55 system-ui, -apple-system, "Segoe UI", "Apple SD Gothic Neo", sans-serif; }
.wrap { max-width: 1040px; margin: 0 auto; }
h1 { font-size: 22px; margin: 0 0 4px; font-weight: 650; }
.sub { color: var(--text-secondary); margin: 0 0 20px; }
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin-bottom: 16px; }
.tile { background: var(--surface-1); border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; }
.tile .k { color: var(--text-secondary); font-size: 12px; } .tile .v { font-size: 24px; font-weight: 650; margin-top: 2px; }
.tile .d { color: var(--text-secondary); font-size: 12px; }
.card { background: var(--surface-1); border: 1px solid var(--border); border-radius: 12px; padding: 20px; margin-bottom: 16px; }
.card h2 { font-size: 15px; margin: 0 0 4px; font-weight: 600; } .card p.cap { color: var(--text-secondary); margin: 0 0 12px; font-size: 13px; }
.legend { display: flex; gap: 18px; flex-wrap: wrap; color: var(--text-secondary); font-size: 12px; margin-bottom: 6px; }
.legend span { display: inline-flex; align-items: center; gap: 6px; } .sw { width: 12px; height: 12px; border-radius: 3px; display: inline-block; }
.chart { position: relative; } svg text { font-family: inherit; }
.tick { fill: var(--text-secondary); font-size: 11px; font-variant-numeric: tabular-nums; }
.lab { fill: var(--text-primary); font-size: 11px; font-weight: 600; }
.tip { position: absolute; pointer-events: none; background: var(--surface-1); color: var(--text-primary); border: 1px solid var(--border);
  border-radius: 8px; padding: 8px 10px; font-size: 12px; box-shadow: 0 4px 16px rgba(0,0,0,.12); opacity: 0; white-space: nowrap; z-index: 2; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { padding: 6px 10px; border-bottom: 1px solid var(--grid); text-align: right; font-variant-numeric: tabular-nums; }
th { color: var(--text-secondary); font-weight: 500; font-size: 12px; } th:first-child, td:first-child { text-align: left; }
tr.pick td { font-weight: 700; } ul.notes { margin: 6px 0 0; padding-left: 18px; } ul.notes li { margin: 3px 0; }
details summary { cursor: pointer; color: var(--text-secondary); font-size: 13px; margin-top: 8px; }
</style>
</head>
<body><div class="viz-root"><div class="wrap">
<h1>λ 민감도 분석</h1>
<p class="sub" id="sub"></p>
<div class="tiles" id="tiles"></div>

<div class="card"><h2>① λ1 (λ2 = 1)에 따른 배정 구성</h2>
  <p class="cap">λ1이 작을수록 비용(Z2)을 아끼려고 원격(버스)으로 보내고, 클수록 승객 시간(Z1)을 줄이려고 근접으로 보냅니다. 실패 수는 λ3 = 1로 최소에 고정돼 있습니다.</p>
  <div class="legend"><span><i class="sw" style="background:var(--contact)"></i>근접</span><span><i class="sw" style="background:var(--remote)"></i>원격 (버스)</span><span><i class="sw" style="background:var(--fail)"></i>배정 실패</span><span>▼ 선택한 λ1</span></div>
  <div class="chart" id="c1"><div class="tip"></div></div></div>

<div class="card"><h2>② Z1–Z2 맞교환 곡선 (Pareto)</h2>
  <p class="cap">각 점은 λ1 값 하나의 최적해입니다. 두 목적을 변동 범위로 정규화했을 때 이상점(왼쪽 아래)에 가장 가까운 점을 절충해로 골랐습니다.</p>
  <div class="chart" id="c2"><div class="tip"></div></div></div>

<div class="card"><h2>③ λ3에 따른 배정 실패 수 (λ1 = 선택값, λ2 = 1)</h2>
  <p class="cap">λ3가 문턱값보다 작으면 실패 페널티가 승객 시간·비용보다 싸서 실패를 늘리는 해가 나옵니다. 문턱 이상에서는 해가 완전히 같습니다.</p>
  <div class="legend"><span><i class="sw" style="background:var(--line)"></i>실패 편수</span><span><i class="sw" style="background:var(--band)"></i>해가 고정되는 안정 구간</span></div>
  <div class="chart" id="c3"><div class="tip"></div></div></div>

<div class="card"><h2>결론</h2><ul class="notes" id="concl"></ul>
  <details><summary>전체 결과 표</summary><div id="tbl"></div></details></div>
</div></div>
<script>
const D = __DATA__; const S = D.summary;
const fmt = (v, d = 0) => Number(v).toLocaleString("ko-KR", { maximumFractionDigits: d });
const NS = "http://www.w3.org/2000/svg";
const el = (t, a = {}, p) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); if (p) p.appendChild(e); return e; };
const lamTxt = v => v === 0 ? "0" : (v < 0.001 ? v.toExponential(0) : String(v));
function tipOn(host, html, ev) { const t = host.querySelector(".tip"); t.innerHTML = html; const b = host.getBoundingClientRect();
  t.style.left = Math.min(ev.clientX - b.left + 14, b.width - 220) + "px"; t.style.top = (ev.clientY - b.top + 14) + "px"; t.style.opacity = 1; }
function tipOff(host) { host.querySelector(".tip").style.opacity = 0; }
const F = S.final, B = S.base;

document.getElementById("sub").textContent =
  `데이터 ${S.data} · 항공편 ${S.flights}편 · μ_hold ${fmt(S.muHold)} · 풀이 ${D.stage1.length + 1 + D.stage2.length}회, ${fmt(S.sec, 1)}초`;
document.getElementById("tiles").innerHTML = `
  <div class="tile"><div class="k">λ1 (승객 이동시간)</div><div class="v">${S.knee.lambda1}</div><div class="d">절충 구간 ${S.lam1_stable[0]} ~ ${S.lam1_stable[1]} (λ2 대비)</div></div>
  <div class="tile"><div class="k">λ2 (운영비 + 버스비)</div><div class="v">1</div><div class="d">기준 (λ1은 λ2 대비 상대값)</div></div>
  <div class="tile"><div class="k">λ3 (배정 실패)</div><div class="v">${lamTxt(S.l3_pick)}</div><div class="d">문턱 ${lamTxt(S.l3_threshold)} · 실패 1편당 ${fmt(S.penalty_pick)}</div></div>
  <div class="tile"><div class="k">최종 배정 (근접 : 원격 : 실패)</div><div class="v">${F.contact} : ${F.bus} : ${F.fail}</div>
    <div class="d">기본 λ=(1,1,1)은 ${B.contact} : ${B.bus} : ${B.fail}</div></div>`;

// ① stacked bars by λ1
(function () {
  const host = document.getElementById("c1"), rows = D.stage1, W = Math.max(640, host.clientWidth), H = 300;
  const L = 44, R = 12, T = 22, Bm = 44, pw = W - L - R, ph = H - T - Bm, n = rows.length, bw = pw / n;
  const svg = el("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "λ1별 배정 구성" });
  const N = S.flights, y = v => T + ph - (v / N) * ph;
  for (let v = 0; v <= N; v += 20) { el("line", { x1: L, x2: L + pw, y1: y(v), y2: y(v), stroke: "var(--grid)" }, svg);
    el("text", { x: L - 6, y: y(v) + 4, "text-anchor": "end", class: "tick" }, svg).textContent = v; }
  rows.forEach((r, i) => {
    const x = L + i * bw + 3, w = bw - 6; let acc = 0; const g = el("g", {}, svg);
    [["contact", "var(--contact)"], ["bus", "var(--remote)"], ["fail", "var(--fail)"]].forEach(([k, c], si) => {
      const v = r[k]; if (!v) return;
      el("rect", { x, y: y(acc + v) + (si ? 1 : 0), width: w, height: Math.max(0, y(acc) - y(acc + v) - (si ? 1 : 0)), fill: c, rx: si === 2 ? 3 : 0 }, g);
      acc += v; });
    if (r.bus) el("text", { x: x + w / 2, y: y(r.contact + r.bus / 2) + 4, "text-anchor": "middle", class: "lab", fill: "#fff", style: "fill:#fff" }, g).textContent = r.bus;
    el("text", { x: x + w / 2, y: T + ph + 16, "text-anchor": "middle", class: "tick" }, svg).textContent = lamTxt(r.lambda1);
    if (r.lambda1 === S.knee.lambda1) el("text", { x: x + w / 2, y: y(N) - 6, "text-anchor": "middle", class: "lab" }, svg).textContent = "▼";
    const hit = el("rect", { x: x - 3, y: T, width: bw, height: ph, fill: "transparent" }, svg);
    hit.addEventListener("mousemove", ev => tipOn(host, `<b>λ1 = ${lamTxt(r.lambda1)}</b><br>근접 ${r.contact} · 원격 ${r.bus} · 실패 ${r.fail}<br>Z1 ${fmt(r.Z1)} · Z2 ${fmt(r.Z2)}`, ev));
    hit.addEventListener("mouseleave", () => tipOff(host));
  });
  el("text", { x: L + pw / 2, y: H - 6, "text-anchor": "middle", class: "tick" }, svg).textContent = "λ1 (λ2 = 1, λ3 = 1)";
  host.appendChild(svg);
})();

// ② Pareto scatter Z2 (x) vs Z1 (y)
(function () {
  const host = document.getElementById("c2"), pts = [...D.stage1, D.end], W = Math.max(640, host.clientWidth), H = 340;
  const L = 70, R = 24, T = 16, Bm = 40, pw = W - L - R, ph = H - T - Bm;
  const xs = pts.map(p => p.Z2), ys = pts.map(p => p.Z1);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const px = v => L + ((v - x0) / (x1 - x0 || 1)) * pw, py = v => T + ph - ((v - y0) / (y1 - y0 || 1)) * ph;
  const svg = el("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Z1-Z2 Pareto" });
  for (let i = 0; i <= 4; i++) { const yv = y0 + (y1 - y0) * i / 4, xv = x0 + (x1 - x0) * i / 4;
    el("line", { x1: L, x2: L + pw, y1: py(yv), y2: py(yv), stroke: "var(--grid)" }, svg);
    el("text", { x: L - 6, y: py(yv) + 4, "text-anchor": "end", class: "tick" }, svg).textContent = fmt(yv);
    el("text", { x: px(xv), y: T + ph + 16, "text-anchor": "middle", class: "tick" }, svg).textContent = fmt(xv); }
  const front = [...D.stage1].sort((a, b) => a.Z2 - b.Z2);
  el("path", { d: front.map((p, i) => `${i ? "L" : "M"}${px(p.Z2)},${py(p.Z1)}`).join(""), fill: "none", stroke: "var(--line)", "stroke-width": 2 }, svg);
  const seen = new Set();
  D.stage1.forEach(p => {
    const k = p.Z1 + "|" + p.Z2, pick = p.lambda1 === S.knee.lambda1;
    const c = el("circle", { cx: px(p.Z2), cy: py(p.Z1), r: pick ? 7 : 4.5, fill: pick ? "var(--pick)" : "var(--line)", stroke: "var(--surface-1)", "stroke-width": 2 }, svg);
    if (!seen.has(k) && (pick || [0, 0.01, 0.1, 1].includes(p.lambda1)))
      el("text", { x: px(p.Z2) + 9, y: py(p.Z1) - 7, class: "lab" }, svg).textContent = `λ1=${lamTxt(p.lambda1)}${pick ? " (선택)" : ""}`;
    seen.add(k);
    const hit = el("circle", { cx: px(p.Z2), cy: py(p.Z1), r: 12, fill: "transparent" }, svg);
    hit.addEventListener("mousemove", ev => tipOn(host, `<b>λ1 = ${lamTxt(p.lambda1)}</b><br>Z1 ${fmt(p.Z1)} · Z2 ${fmt(p.Z2)}<br>근접 ${p.contact} · 원격 ${p.bus} · 실패 ${p.fail}<br>정규화 거리 ${fmt(p.dist, 3)}`, ev));
    hit.addEventListener("mouseleave", () => tipOff(host));
  });
  el("text", { x: L + pw / 2, y: H - 4, "text-anchor": "middle", class: "tick" }, svg).textContent = "Z2 운영비 + 버스비 →";
  const yl = el("text", { x: 14, y: T + ph / 2, "text-anchor": "middle", class: "tick", transform: `rotate(-90 14 ${T + ph / 2})` }, svg); yl.textContent = "Z1 승객 이동시간 (인·분) →";
  host.appendChild(svg);
})();

// ③ fails vs λ3 (categorical x)
(function () {
  const host = document.getElementById("c3"), rows = D.stage2, W = Math.max(640, host.clientWidth), H = 280;
  const L = 44, R = 16, T = 16, Bm = 44, pw = W - L - R, ph = H - T - Bm, n = rows.length, step = pw / (n - 1);
  const N = Math.max(...rows.map(r => r.fail)), y = v => T + ph - (v / N) * ph, x = i => L + i * step;
  const svg = el("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "λ3별 실패 수" });
  const si = rows.findIndex(r => r.lambda3 === S.l3_threshold);
  el("rect", { x: x(si) - step / 2, y: T, width: x(n - 1) - x(si) + step / 2, height: ph, fill: "var(--band)" }, svg);
  for (let v = 0; v <= N; v += Math.ceil(N / 5 / 10) * 10) { el("line", { x1: L, x2: L + pw, y1: y(v), y2: y(v), stroke: "var(--grid)" }, svg);
    el("text", { x: L - 6, y: y(v) + 4, "text-anchor": "end", class: "tick" }, svg).textContent = v; }
  el("path", { d: rows.map((r, i) => `${i ? "L" : "M"}${x(i)},${y(r.fail)}`).join(""), fill: "none", stroke: "var(--line)", "stroke-width": 2 }, svg);
  rows.forEach((r, i) => {
    const pick = r.lambda3 === S.l3_pick;
    el("circle", { cx: x(i), cy: y(r.fail), r: pick ? 7 : 4, fill: pick ? "var(--pick)" : "var(--line)", stroke: "var(--surface-1)", "stroke-width": 2 }, svg);
    if (i % 2 === 0 || pick || r.lambda3 === S.l3_threshold) el("text", { x: x(i), y: T + ph + 16, "text-anchor": "middle", class: "tick" }, svg).textContent = lamTxt(r.lambda3);
    if (pick) el("text", { x: x(i), y: y(r.fail) - 12, "text-anchor": "middle", class: "lab" }, svg).textContent = `선택 λ3=${lamTxt(r.lambda3)} · 실패 ${r.fail}`;
    if (r.lambda3 === S.l3_threshold && !pick) el("text", { x: x(i) + 6, y: y(r.fail) - 12, class: "lab" }, svg).textContent = `문턱 ${lamTxt(r.lambda3)}`;
    const hit = el("rect", { x: x(i) - step / 2, y: T, width: step, height: ph, fill: "transparent" }, svg);
    hit.addEventListener("mousemove", ev => tipOn(host, `<b>λ3 = ${lamTxt(r.lambda3)}</b> (1편당 ${fmt(r.lambda3 * S.muHold)})<br>근접 ${r.contact} · 원격 ${r.bus} · 실패 ${r.fail}<br>Z1 ${fmt(r.Z1)} · Z2 ${fmt(r.Z2)}`, ev));
    hit.addEventListener("mouseleave", () => tipOff(host));
  });
  el("text", { x: L + pw / 2, y: H - 6, "text-anchor": "middle", class: "tick" }, svg).textContent = `λ3 (Z3 = μ_hold × 실패 수, μ_hold = ${fmt(S.muHold)})`;
  host.appendChild(svg);
})();

document.getElementById("concl").innerHTML = `
  <li><b>λ1 = ${S.knee.lambda1}, λ2 = 1:</b> Z1 범위 ${fmt(S.z1_range[0])}~${fmt(S.z1_range[1])}, Z2 범위 ${fmt(S.z2_range[0])}~${fmt(S.z2_range[1])}로 Z1 변동폭이 약 ${fmt((S.z1_range[1]-S.z1_range[0])/(S.z2_range[1]-S.z2_range[0]))}배 큽니다. 두 목적을 같은 비중으로 보는 범위 정규화 가중치 비(λ1/λ2 = ${fmt(S.lam1_norm, 4)})와 Pareto 절충점이 일치합니다.</li>
  <li><b>λ3 = ${lamTxt(S.l3_pick)}:</b> λ3 ≥ ${lamTxt(S.l3_threshold)}(실패 1편당 ${fmt(S.penalty_threshold)})부터 실패가 최소 ${S.f_min}편으로 고정되고 해도 변하지 않습니다. 문턱의 10배 이상 여유를 둔 값을 골랐습니다.</li>
  <li><b>최종 해:</b> 근접 ${F.contact} · 원격 ${F.bus} · 실패 ${F.fail} (Z1 ${fmt(F.Z1)}, Z2 ${fmt(F.Z2)}). 기본값 λ=(1,1,1)은 근접 ${B.contact} · 원격 ${B.bus} · 실패 ${B.fail} (Z1 ${fmt(B.Z1)}, Z2 ${fmt(B.Z2)}).</li>`;
const allRows = [...D.stage1.map(r => ["①", r]), ["①", D.end], ...D.stage2.map(r => ["③", r])];
document.getElementById("tbl").innerHTML = `<table><thead><tr><th>분석</th><th>λ1</th><th>λ2</th><th>λ3</th><th>Z1</th><th>Z2</th><th>근접</th><th>원격</th><th>실패</th></tr></thead><tbody>${
  allRows.map(([s, r]) => `<tr class="${r === F ? "pick" : ""}"><td>${s}</td><td>${lamTxt(r.lambda1)}</td><td>${r.lambda2}</td><td>${lamTxt(r.lambda3)}</td><td>${fmt(r.Z1)}</td><td>${fmt(r.Z2)}</td><td>${r.contact}</td><td>${r.bus}</td><td>${r.fail}</td></tr>`).join("")}</tbody></table>`;
</script>
</body></html>
"""

if __name__ == "__main__":
    main()
