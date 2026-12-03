"""결과 저장: CSV / JSON / 시각화 HTML 리포트 (주기장 간트 차트)."""
import csv
import json
from pathlib import Path

GRADE = {1: "A", 2: "B", 3: "C", 4: "D", 5: "E", 6: "F"}


def run_record(name, flights, stands, adj, mars, p, r, errs, recomputed, label=None):
    """한 번의 풀이 결과를 JSON 직렬화 가능한 dict 로 정리."""
    fl = []
    for i, f in flights.items():
        j = r["assign"][i]
        fl.append({
            "id": i, "grade": GRADE[f["grade"]], "a380": f["a380"],
            "sta": f["sta"], "std": f["std"], "pax": f["w"],
            "stand": None if j == "FAIL" else j,
            "remote": None if j == "FAIL" else stands[j]["remote"],
            "bus": r["bus"][i],
            "tau": None if j == "FAIL" else stands[j]["tau"],
            "delta": r["delta"][i],
        })
    return {
        "name": name, "label": label or name,
        "status": r["status"], "obj": r["obj"], "Z1": r["Z1"], "Z2": r["Z2"], "Z3": r["Z3"],
        "F_star": r.get("F_star"),
        "n_vars": r["n_vars"], "n_cons": r["n_cons"],
        "build_sec": r.get("build_sec"), "solve_sec": r.get("solve_sec"), "gap": r.get("gap"),
        "params": {k: p[k] for k in ("k", "g", "cBus", "muHold", "lambda1", "lambda2", "lambda3", "maxFail")},
        "flights": fl,
        "stands": [{"id": j, "remote": s["remote"], "maxGrade": GRADE[s["max_grade"]],
                    "noA380": s["no_a380"], "tau": s["tau"], "cost": s["c"]} for j, s in stands.items()],
        "adj": [list(x) for x in adj], "mars": [list(x) for x in mars],
        "verify_errors": errs, "recomputed": dict(zip(("Z1", "Z2", "Z3"), recomputed)),
    }


def save_csv_json(rec, outdir):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    with open(outdir / f"{rec['name']}_assignment.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["flight", "grade", "STA(min)", "STD(min)", "pax", "stand", "type", "bus", "tau", "pax*tau"])
        for f in rec["flights"]:
            typ = "FAIL" if f["stand"] is None else ("remote" if f["remote"] else "contact")
            w.writerow([f["id"], f["grade"], f["sta"], f["std"], f["pax"], f["stand"] or "FAIL", typ,
                        int(f["bus"]), f["tau"] if f["tau"] is not None else "",
                        f["pax"] * f["tau"] if f["tau"] is not None else ""])
    (outdir / f"{rec['name']}_result.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")


def save_summary_csv(recs, path):
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["run", "status", "Z", "Z1", "Z2", "Z3", "flights", "assigned", "failed", "bus",
                    "vars", "cons", "verify"])
        for r in recs:
            fail = sum(f["stand"] is None for f in r["flights"])
            w.writerow([r["label"], r["status"], r["obj"], r["Z1"], r["Z2"], r["Z3"], len(r["flights"]),
                        len(r["flights"]) - fail, fail, sum(f["bus"] for f in r["flights"]),
                        r["n_vars"], r["n_cons"], "PASS" if not r["verify_errors"] else "FAIL"])


def save_html(recs, path, title="T2 주기장 배정 결과"):
    html = TEMPLATE.replace("__TITLE__", title).replace(
        "__DATA__", json.dumps(recs, ensure_ascii=False).replace("</", "<\\/"))
    Path(path).write_text(html, encoding="utf-8")


TEMPLATE = r"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
.viz-root {
  color-scheme: light;
  --page: #f9f9f9; --surface-1: #ffffff;
  --text-primary: #191919; --text-secondary: #666666;
  --grid: #e7e7e7; --axis: #c2c2c2; --border: rgba(11,11,11,0.10);
  --contact: #257de0; --remote: #f47230; --on-remote: #ffffff;
  --gap-fill: rgba(102,102,102,0.10); --gap-line: #9c9c9c;
  --critical: #dc3c3d; --good: #006c10; --pair-adj: #6a4ce2; --pair-mars: #ec4647;
}
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) .viz-root {
    color-scheme: dark;
    --page: #0b0b0b; --surface-1: #191919;
    --text-primary: #efefef; --text-secondary: #9c9c9c;
    --grid: #303030; --axis: #474747; --border: rgba(255,255,255,0.10);
    --contact: #338ced; --remote: #e76624;
    --gap-fill: rgba(156,156,156,0.14); --gap-line: #6b6b6b;
    --critical: #dc3c3d; --good: #53c556; --pair-adj: #9887ef; --pair-mars: #eb6263;
  }
}
* { box-sizing: border-box; }
body { margin: 0; }
.viz-root { background: var(--page); color: var(--text-primary); min-height: 100vh;
  font: 14px/1.5 system-ui, -apple-system, "Segoe UI", "Apple SD Gothic Neo", sans-serif; padding: 32px 24px 64px; }
.wrap { max-width: 1080px; margin: 0 auto; }
h1 { font-size: 22px; margin: 0 0 4px; font-weight: 650; }
.sub { color: var(--text-secondary); margin: 0 0 20px; }
.tabs { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 16px; }
.tab { border: 1px solid var(--border); background: var(--surface-1); color: var(--text-primary);
  padding: 6px 14px; border-radius: 999px; cursor: pointer; font: inherit; }
.tab[aria-selected="true"] { background: var(--text-primary); color: var(--surface-1); border-color: transparent; }
.card { background: var(--surface-1); border: 1px solid var(--border); border-radius: 12px; padding: 20px; margin-bottom: 16px; }
.card h2 { font-size: 15px; margin: 0 0 12px; font-weight: 600; }
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 12px; margin-bottom: 16px; }
.tile { background: var(--surface-1); border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; }
.tile .k { color: var(--text-secondary); font-size: 12px; }
.tile .v { font-size: 22px; font-weight: 650; margin-top: 2px; }
.tile .d { color: var(--text-secondary); font-size: 12px; }
.badge { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; font-weight: 600; }
.ok { color: var(--good); } .bad { color: var(--critical); }
.legend { display: flex; gap: 18px; flex-wrap: wrap; color: var(--text-secondary); font-size: 12px; margin-bottom: 8px; }
.legend span { display: inline-flex; align-items: center; gap: 6px; }
.sw { width: 14px; height: 10px; border-radius: 3px; display: inline-block; }
.chart { position: relative; overflow-x: auto; }
svg text { font-family: inherit; }
.tick { fill: var(--text-secondary); font-size: 11px; font-variant-numeric: tabular-nums; }
.rowlab { fill: var(--text-primary); font-size: 12px; font-weight: 600; }
.rowsub { fill: var(--text-secondary); font-size: 10px; }
.barlab { font-size: 11px; font-weight: 600; pointer-events: none; }
.tip { position: absolute; pointer-events: none; background: var(--surface-1); color: var(--text-primary);
  border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; font-size: 12px; line-height: 1.5;
  box-shadow: 0 4px 16px rgba(0,0,0,0.12); opacity: 0; transition: opacity .08s; white-space: nowrap; z-index: 2; }
.tip b { font-size: 13px; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { text-align: left; padding: 7px 10px; border-bottom: 1px solid var(--grid); }
th { color: var(--text-secondary); font-weight: 500; font-size: 12px; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
.pill { display: inline-flex; align-items: center; gap: 6px; }
.notes { color: var(--text-secondary); font-size: 13px; margin: 8px 0 0; padding-left: 18px; }
.err { color: var(--critical); font-size: 13px; }
</style>
</head>
<body>
<div class="viz-root">
<div class="wrap">
  <h1>__TITLE__</h1>
  <p class="sub">CPLEX(docplex) 풀이 결과. 시각은 분석 시작 L부터 잰 분, 눈금은 5분 slot입니다.</p>
  <div class="tabs" role="tablist" id="tabs"></div>
  <div id="view"></div>
</div>
</div>
<script>
const RUNS = __DATA__;
const fmt = v => Number(v).toLocaleString("ko-KR", { maximumFractionDigits: 2 });
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const SVGNS = "http://www.w3.org/2000/svg";
function el(tag, attrs = {}, parent) {
  const e = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (parent) parent.appendChild(e);
  return e;
}

function tiles(r) {
  const fails = r.flights.filter(f => !f.stand).length;
  const bus = r.flights.filter(f => f.bus).length;
  const ok = r.verify_errors.length === 0;
  const p = r.params;
  return `<div class="tiles">
    <div class="tile"><div class="k">목적값 Z</div><div class="v">${fmt(r.obj)}</div>
      <div class="d">λ = ${p.lambda1} / ${p.lambda2} / ${p.lambda3}</div></div>
    <div class="tile"><div class="k">Z1 승객 이동시간</div><div class="v">${fmt(r.Z1)}</div><div class="d">Σ w·τ (인·분)</div></div>
    <div class="tile"><div class="k">Z2 운영비 + 버스비</div><div class="v">${fmt(r.Z2)}</div><div class="d">버스 ${bus}편 × ${fmt(p.cBus)}</div></div>
    <div class="tile"><div class="k">Z3 배정 실패</div><div class="v">${fmt(r.Z3)}</div><div class="d">μ_hold = ${fmt(p.muHold)}</div></div>
    <div class="tile"><div class="k">배정 / 실패</div><div class="v">${r.flights.length - fails} / ${fails}</div>
      <div class="d">전체 ${r.flights.length}편${r.F_star != null ? ` · F* = ${r.F_star}` : ""}</div></div>
    <div class="tile"><div class="k">풀이 상태</div>
      <div class="v" style="font-size:15px;margin-top:6px"><span class="badge ${ok ? "ok" : "bad"}">${ok ? "✓ 검증 통과" : "✕ 검증 실패"}</span></div>
      <div class="d">${esc(r.status)}<br>변수 ${fmt(r.n_vars)} / 제약 ${fmt(r.n_cons)}<br>
      생성 ${fmt(r.build_sec)}초 · 풀이 ${fmt(r.solve_sec)}초 · gap ${fmt((r.gap || 0) * 100)}%</div></div>
  </div>`;
}

function gantt(r, host) {
  const p = r.params, g = p.g, T = p.k * 5;
  const rows = r.stands.map(s => ({ key: s.id, label: s.id,
    sub: `${s.remote ? "원격" : "근접"} · ≤${s.maxGrade}${s.noA380 ? " · A380✕" : ""} · τ ${s.tau}` }));
  const failed = r.flights.filter(f => !f.stand);
  if (failed.length) rows.push({ key: "__FAIL__", label: "배정 실패", sub: "주기장 없음", fail: true });

  const big = rows.length > 30;
  const left = 150, right = 20, top = 28, rowH = big ? 30 : 40, barH = big ? 20 : 24;
  const width = Math.max(720, host.clientWidth || 1000);
  const plotW = width - left - right;
  const H = top + rows.length * rowH + 24;
  const x = m => left + (m / T) * plotW;
  const svg = el("svg", { width, height: H, viewBox: `0 0 ${width} ${H}`, role: "img",
    "aria-label": `${r.label} 주기장 배정 간트 차트` });

  // 눈금: 5분 slot 세로선, 라벨은 간격을 두고
  const labelEvery = T <= 90 ? 10 : T <= 360 ? 30 : 60;
  const minorStep = T <= 360 ? 5 : 30;
  for (let m = 0; m <= T; m += minorStep) {
    const major = m % labelEvery === 0;
    el("line", { x1: x(m), x2: x(m), y1: top - 4, y2: H - 22, stroke: "var(--grid)",
      "stroke-width": major ? 1 : 0.5, "stroke-dasharray": major ? "" : "2 3" }, svg);
    if (major) el("text", { x: x(m), y: top - 10, "text-anchor": "middle", class: "tick" }, svg)
      .textContent = T >= 360 ? `L+${m / 60}h` : `${m}분`;
  }
  el("text", { x: left + plotW, y: H - 6, "text-anchor": "end", class: "tick" }, svg)
    .textContent = `slot 1 … ${p.k} (5분 단위)`;

  rows.forEach((row, n) => {
    const y = top + n * rowH;
    el("line", { x1: left, x2: left + plotW, y1: y + rowH, y2: y + rowH, stroke: "var(--axis)", "stroke-width": 0.5 }, svg);
    const t1 = el("text", { x: 12, y: y + rowH / 2 - 2, class: "rowlab" }, svg);
    t1.textContent = row.label;
    if (row.fail) t1.setAttribute("fill", "var(--critical)");
    if (!big) el("text", { x: 12, y: y + rowH / 2 + 12, class: "rowsub" }, svg).textContent = row.sub;
    else { t1.setAttribute("y", y + rowH / 2 + 4); el("text", { x: 60, y: y + rowH / 2 + 4, class: "rowsub" }, svg).textContent = row.sub; }
  });

  const tip = host.querySelector(".tip");
  const rowIndex = Object.fromEntries(rows.map((r_, n) => [r_.key, n]));
  r.flights.forEach(f => {
    const n = rowIndex[f.stand || "__FAIL__"];
    const y = top + n * rowH + (rowH - barH) / 2;
    const gGrp = el("g", { tabindex: 0 }, svg);
    // 안전간격 [STD, STD+g)
    if (f.stand) el("rect", { x: x(f.std), y: y + 3, width: Math.max(0, x(Math.min(f.std + g, T)) - x(Math.min(f.std, T))), height: barH - 6,
      rx: 3, fill: "var(--gap-fill)", stroke: "var(--gap-line)", "stroke-dasharray": "3 2", "stroke-width": 1 }, gGrp);
    const fill = !f.stand ? "none" : f.remote ? "var(--remote)" : "var(--contact)";
    el("rect", { x: x(f.sta) + 1, y, width: Math.max(2, x(f.std) - x(f.sta) - 2), height: barH, rx: 4,
      fill, stroke: f.stand ? "var(--surface-1)" : "var(--critical)", "stroke-width": f.stand ? 2 : 1.5,
      "stroke-dasharray": f.stand ? "" : "4 3" }, gGrp);
    const lab = el("text", { x: x(f.sta) + 8, y: y + barH / 2 + 4, class: "barlab",
      fill: f.stand ? "#ffffff" : "var(--critical)" }, gGrp);
    lab.textContent = `${f.id} · ${f.grade}${f.bus ? " 🚌" : ""}`;
    if (x(f.std) - x(f.sta) < lab.textContent.length * 6.5 + 12) lab.textContent = x(f.std) - x(f.sta) > 30 ? f.grade : "";
    // 히트 영역 (막대보다 크게)
    const hit = el("rect", { x: x(f.sta), y: y - 6, width: Math.max(12, x(f.std + (f.stand ? g : 0)) - x(f.sta)),
      height: barH + 12, fill: "transparent" }, gGrp);
    const show = ev => {
      tip.innerHTML = `<b>${esc(f.id)}</b> · ${f.grade}급${f.a380 ? " (A380)" : ""}<br>
        ${f.stand ? `주기장 <b>${esc(f.stand)}</b> (${f.remote ? "원격 · 버스" : "근접"})` : '<span class="bad">✕ 배정 실패</span>'}<br>
        STA ${f.sta}분 → STD ${f.std}분 · 안전간격 ~${f.std + g}분<br>
        승객 ${fmt(f.pax)}명${f.stand ? ` · τ ${f.tau}분 · w·τ ${fmt(f.pax * f.tau)}` : ""}<br>
        기준 slot δ = ${f.delta}`;
      const box = host.getBoundingClientRect();
      const cx = (ev.clientX ?? box.left + x(f.sta)) - box.left + host.scrollLeft;
      const cy = (ev.clientY ?? box.top + y) - box.top;
      tip.style.left = Math.min(cx + 14, host.scrollWidth - 260) + "px";
      tip.style.top = (cy + 14) + "px";
      tip.style.opacity = 1;
    };
    const hide = () => { tip.style.opacity = 0; };
    hit.addEventListener("mousemove", show); hit.addEventListener("mouseleave", hide);
    gGrp.addEventListener("focus", show); gGrp.addEventListener("blur", hide);
  });
  host.appendChild(svg);
}

function table(r) {
  const rows = r.flights.map(f => `<tr>
    <td><b>${esc(f.id)}</b></td><td>${f.grade}${f.a380 ? " (A380)" : ""}</td>
    <td class="num">${f.sta}</td><td class="num">${f.std}</td><td class="num">${fmt(f.pax)}</td>
    <td>${f.stand ? `<span class="pill"><span class="sw" style="background:var(--${f.remote ? "remote" : "contact"})"></span>${esc(f.stand)}</span>`
                  : '<span class="bad">✕ 배정 실패</span>'}</td>
    <td>${f.stand ? (f.remote ? "원격" : "근접") : "–"}</td><td>${f.bus ? "🚌 예" : "–"}</td>
    <td class="num">${f.tau ?? "–"}</td><td class="num">${f.tau != null ? fmt(f.pax * f.tau) : "–"}</td></tr>`).join("");
  return `<table><thead><tr><th>항공편</th><th>등급</th><th class="num">STA(분)</th><th class="num">STD(분)</th>
    <th class="num">승객</th><th>주기장</th><th>구분</th><th>버스</th><th class="num">τ</th><th class="num">w·τ</th></tr></thead>
    <tbody>${rows}</tbody></table>`;
}

function constraints(r) {
  const pairs = [];
  if (r.adj.length) pairs.push(`인접 쌍 (C4, 크기 점수 합 ≤ 2): ${r.adj.map(p => p.join("–")).join(", ")}`);
  if (r.mars.length) pairs.push(`MARS 쌍 (C3-2, 동시 사용 금지): ${r.mars.map(p => p.join("–")).join(", ")}`);
  pairs.push(`안전간격 g = ${r.params.g}분 (점선 상자) · maxFail = ${r.params.maxFail}`);
  const rc = r.recomputed;
  pairs.push(`목적값 재계산(기본식): Z1 ${fmt(rc.Z1)} · Z2 ${fmt(rc.Z2)} · Z3 ${fmt(rc.Z3)}`);
  const errs = r.verify_errors.length
    ? `<ul class="notes">${r.verify_errors.map(e => `<li class="err">${esc(e)}</li>`).join("")}</ul>`
    : `<p class="notes ok" style="padding:0">✓ 9장 체크리스트 1~8 모두 통과</p>`;
  return `<ul class="notes">${pairs.map(s => `<li>${esc(s)}</li>`).join("")}</ul>${errs}`;
}

function render(idx) {
  const r = RUNS[idx];
  document.querySelectorAll(".tab").forEach((t, n) => t.setAttribute("aria-selected", n === idx));
  const v = document.getElementById("view");
  v.innerHTML = `${tiles(r)}
    <div class="card"><h2>주기장별 배정 (간트 차트)</h2>
      <div class="legend">
        <span><i class="sw" style="background:var(--contact)"></i>근접 주기장</span>
        <span><i class="sw" style="background:var(--remote)"></i>원격 주기장 (🚌 버스)</span>
        <span><i class="sw" style="background:var(--gap-fill);outline:1px dashed var(--gap-line)"></i>안전간격 ${r.params.g}분</span>
        ${r.flights.some(f => !f.stand) ? '<span><i class="sw" style="outline:1.5px dashed var(--critical)"></i>✕ 배정 실패</span>' : ""}
      </div>
      <div class="chart" id="chart"><div class="tip"></div></div>
    </div>
    <div class="card"><h2>배정 표</h2>${table(r)}</div>
    <div class="card"><h2>제약·검증</h2>${constraints(r)}</div>`;
  gantt(r, document.getElementById("chart"));
}

const tabs = document.getElementById("tabs");
RUNS.forEach((r, n) => {
  const b = document.createElement("button");
  b.className = "tab"; b.role = "tab"; b.textContent = r.label;
  b.onclick = () => render(n);
  tabs.appendChild(b);
});
if (RUNS.length < 2) tabs.style.display = "none";
render(0);
let rt; addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(() => {
  const i = [...document.querySelectorAll(".tab")].findIndex(t => t.getAttribute("aria-selected") === "true");
  render(Math.max(0, i)); }, 150); });
</script>
</body>
</html>
"""
