// 体調管理アプリ フロントエンド
const METRICS = {
  temperature: { label: "体温", unit: "℃", digits: 2 },
  weight:      { label: "体重", unit: "kg", digits: 2 },
  height:      { label: "身長", unit: "cm", digits: 2 },
  bmi:         { label: "BMI",  unit: "",   digits: 2 },
  mood:        { label: "気分", unit: "",   digits: 2 },
};
const CHART_METRICS = ["temperature", "weight", "mood", "height"];

let rangeDays = 30;
const charts = {};

// ---------- utils ----------
const $ = (sel) => document.querySelector(sel);
const localISO = (d) => d.toLocaleDateString("sv-SE"); // YYYY-MM-DD (ローカル時刻)
const today = () => localISO(new Date());
const fmt = (v, digits = 1) => (v === null || v === undefined ? "—" : Number(v).toFixed(digits));
const css = (name) => getComputedStyle($(".viz-root")).getPropertyValue(name).trim();

function rangeParams() {
  if (!rangeDays) return { start: null, end: null };
  const s = new Date();
  s.setDate(s.getDate() - (rangeDays - 1));
  return { start: localISO(s), end: today() };
}
function qs(params) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v) p.set(k, v);
  const s = p.toString();
  return s ? "?" + s : "";
}
async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  if (res.status === 401) {
    // ログインが切れていたらログイン画面へ
    location.href = "/login";
    throw new Error("ログインしてください");
  }
  if (!res.ok) {
    let msg = `エラー (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") msg = body.detail;
      else if (Array.isArray(body.detail)) msg = body.detail.map((d) => d.msg.replace(/^Value error, /, "")).join(" / ");
    } catch (_) {}
    throw new Error(msg);
  }
  return res.status === 204 ? null : res.json();
}

// ---------- form ----------
const form = $("#record-form");
const statusEl = $("#form-status");

function setStatus(msg, isError = false) {
  statusEl.textContent = msg;
  statusEl.classList.toggle("error", isError);
}

function fillForm(rec) {
  for (const k of ["temperature", "weight", "height"]) form[k].value = rec?.[k] ?? "";
  form.note.value = rec?.note ?? "";
  form.querySelectorAll('input[name="mood"]').forEach((r) => (r.checked = rec?.mood != null && Number(r.value) === rec.mood));
}

async function loadDate(date) {
  try {
    const rec = await api(`/api/records/${date}`);
    fillForm(rec);
    setStatus("この日の記録を編集中");
  } catch (_) {
    // 記録がない日: 身長だけ直近の値を引き継ぐ
    const prevHeight = form.height.value;
    fillForm(null);
    form.height.value = prevHeight || lastHeight || "";
    setStatus("");
  }
}

let lastHeight = null;

form.date.addEventListener("change", () => loadDate(form.date.value));

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const num = (v) => (v === "" ? null : Number(v));
  const mood = form.querySelector('input[name="mood"]:checked');
  const body = {
    temperature: num(form.temperature.value),
    weight: num(form.weight.value),
    height: num(form.height.value),
    mood: mood ? Number(mood.value) : null,
    note: form.note.value.trim() || null,
  };
  try {
    await api(`/api/records/${form.date.value}`, { method: "PUT", body: JSON.stringify(body) });
    setStatus(`${form.date.value} の記録を保存しました`);
    await refresh();
  } catch (err) {
    setStatus(err.message, true);
  }
});

// ---------- range ----------
$("#range-buttons").addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-days]");
  if (!btn) return;
  rangeDays = Number(btn.dataset.days);
  document.querySelectorAll("#range-buttons button").forEach((b) => b.classList.toggle("active", b === btn));
  refresh();
});

// ---------- stats ----------
function renderStats(stats) {
  const tbody = $("#stats-table tbody");
  tbody.innerHTML = "";
  for (const [key, meta] of Object.entries(METRICS)) {
    const s = stats.metrics[key];
    const tr = document.createElement("tr");
    const cells = [
      meta.label + (meta.unit ? ` (${meta.unit})` : ""),
      s.n,
      fmt(s.mean, meta.digits),
      fmt(s.variance, 4),
      fmt(s.stdev, 3),
      fmt(s.min, 1),
      fmt(s.max, 1),
    ];
    cells.forEach((c, i) => {
      const td = document.createElement("td");
      td.textContent = c;
      if (c === "—") td.className = "na";
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  }
}

// ---------- records table ----------
function renderRecords(records) {
  const tbody = $("#records-table tbody");
  tbody.innerHTML = "";
  $("#records-empty").hidden = records.length > 0;
  for (const r of [...records].reverse()) {
    const tr = document.createElement("tr");
    const vals = [r.date, fmt(r.temperature), fmt(r.weight), fmt(r.height), fmt(r.bmi), r.mood ?? "—"];
    vals.forEach((v) => {
      const td = document.createElement("td");
      td.textContent = v;
      if (v === "—") td.className = "na";
      tr.appendChild(td);
    });
    const note = document.createElement("td");
    note.className = "note-cell";
    note.textContent = r.note ?? "";
    tr.appendChild(note);

    const act = document.createElement("td");
    act.innerHTML = `<div class="row-actions"><button class="edit">編集</button><button class="del">削除</button></div>`;
    act.querySelector(".edit").onclick = () => {
      form.date.value = r.date;
      fillForm(r);
      setStatus("この日の記録を編集中");
      form.scrollIntoView({ behavior: "smooth" });
    };
    act.querySelector(".del").onclick = async () => {
      if (!confirm(`${r.date} の記録を削除しますか？`)) return;
      try {
        await api(`/api/records/${r.date}`, { method: "DELETE" });
      } catch (err) {
        setStatus(err.message, true);
        return;
      }
      if (form.date.value === r.date) fillForm(null);
      refresh();
    };
    tr.appendChild(act);
    tbody.appendChild(tr);
  }
}

// ---------- charts ----------
function renderCharts(records) {
  const labels = records.map((r) => r.date.slice(5).replace("-", "/"));
  const series = css("--series-1");
  const grid = css("--grid");
  const textSec = css("--text-secondary");
  const surface = css("--surface-1");

  for (const key of CHART_METRICS) {
    const meta = METRICS[key];
    const data = records.map((r) => r[key]);
    const cfg = {
      type: "line",
      data: {
        labels,
        datasets: [{
          label: meta.label,
          data,
          borderColor: series,
          backgroundColor: series,
          borderWidth: 2,
          pointRadius: records.length > 60 ? 0 : 3,
          pointHoverRadius: 5,
          pointBorderColor: surface,
          pointBorderWidth: 2,
          cubicInterpolationMode: "monotone",
          clip: false,
          spanGaps: true,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: {
            displayColors: false,
            callbacks: {
              title: (items) => records[items[0].dataIndex].date,
              label: (item) => `${meta.label}: ${item.parsed.y}${meta.unit ? " " + meta.unit : ""}`,
            },
          },
        },
        scales: {
          x: { grid: { display: false }, ticks: { color: textSec, maxRotation: 0, autoSkip: true, maxTicksLimit: 8 }, border: { color: grid } },
          y: {
            grid: { color: grid },
            border: { display: false },
            ticks: { color: textSec, maxTicksLimit: 5 },
            ...(key === "mood" ? { min: 1, max: 5, ticks: { color: textSec, stepSize: 1 } } : {}),
          },
        },
      },
    };
    if (charts[key]) charts[key].destroy();
    charts[key] = new Chart(document.getElementById(`c-${key}`), cfg);
  }
}

// ---------- main ----------
async function refresh() {
  const range = rangeParams();
  $("#range-text").textContent = range.start ? `${range.start} 〜 ${range.end}` : "すべての記録";
  const [records, stats] = await Promise.all([
    api("/api/records" + qs(range)),
    api("/api/stats" + qs(range)),
  ]);
  const withHeight = records.filter((r) => r.height != null);
  if (withHeight.length) lastHeight = withHeight[withHeight.length - 1].height;
  renderStats(stats);
  renderRecords(records);
  renderCharts(records);
}

window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", refresh);

// ---------- ログイン ----------
$("#logout-btn").addEventListener("click", async () => {
  await fetch("/api/auth/logout", { method: "POST" });
  location.href = "/login";
});

(async function init() {
  const me = await api("/api/auth/me");
  $("#user-name").textContent = `${me.username} さん`;
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  form.date.value = today();
  await refresh();
  await loadDate(today());
})();
