// 毎日の更新の見張り（2026-12-08〜）
//
// Cloudflare から合図を出しても、GitHub 側で実行が「待ち」のまま止まり、ジョブが一度も作られないことがある
// （2026-12-08 朝 4:17。予備の 5:56 の回が動くまで1時間40分止まった）。
// 合図の少し後（5:02・17:02）に様子を見て、止まった実行があれば取り消し、動いている更新がなければ合図し直す。
// 出し直した回も「済んでいれば何もしない」判定（update.yml の check）を通るので、二重に更新されることはない。
// 取り消しは、合図が受け付けられても本当に消えたとは限らない（12/8 17:02、4:17 の実行が残った）ので、
// 少し待ってから確かめ、残っていれば強制の取り消しも試す。結果は D1 の watch_log に残し、/api/watch で見られる。

export const WATCH_CRONS = ["2 8,20 * * *"]; // 日本時間 5:02・17:02（4:17・16:32 の合図の45分後・30分後。wrangler.toml の crons と同じ文字列）
const STUCK_MIN = 20; // ジョブが作られないまま、これより長く待っている実行は止まったとみなす（分）
const WAIT_MS = 15000; // 取り消しの合図のあと、消えたかを確かめるまで待つ時間

// api(path, options) は GitHub API（repos/hako1ba-bit/hakodig 以下）を呼ぶ関数、sleep(ms) は待つ関数。テストでは差し替える
export async function watchdog(env, api, nowMs = Date.now(), sleep = ms => new Promise(r => setTimeout(r, ms))) {
  const r = await api("/actions/workflows/update.yml/runs?per_page=20");
  if (!r.ok) { console.log("watch: list failed", r.status); return { error: `list ${r.status}` }; }
  const runs = (await r.json()).workflow_runs || [];
  let alive = false;
  const stuck = [];
  for (const run of runs) {
    if (run.status === "completed") continue;
    if (run.status !== "queued") { alive = true; continue; } // in_progress・pending（前の更新の終わり待ち）など
    const age = (nowMs - Date.parse(run.created_at)) / 60000;
    const j = await api(`/actions/runs/${run.id}/jobs`);
    const jobs = j.ok ? (await j.json()).total_count : -1;
    if (jobs === 0 && age >= STUCK_MIN) stuck.push(run.id);
    else alive = true; // 動き出す直前の実行は待つ
  }
  const status = async id => { const s = await api(`/actions/runs/${id}`); return s.ok ? (await s.json()).status : `error ${s.status}`; };
  const cancelled = [];
  for (const id of stuck) {
    const step = { id, cancel: (await api(`/actions/runs/${id}/cancel`, { method: "POST" })).status };
    await sleep(WAIT_MS);
    step.after = await status(id);
    if (step.after !== "completed") {
      step.force = (await api(`/actions/runs/${id}/force-cancel`, { method: "POST" })).status;
      await sleep(WAIT_MS);
      step.after = await status(id);
    }
    console.log("watch: cancel stuck run", JSON.stringify(step));
    cancelled.push(step);
  }
  let redispatched = false;
  if (!alive) {
    const d = await api("/actions/workflows/update.yml/dispatches", {
      method: "POST", body: JSON.stringify({ ref: "main", inputs: { scheduled: "yes" } }),
    });
    console.log("watch: dispatch", d.status);
    redispatched = d.ok;
  }
  return { cancelled, redispatched, alive, open: runs.filter(x => x.status !== "completed").length };
}

// 結果を D1 に残す（最新の30件だけ）
export async function recordWatch(env, result) {
  if (!env.DB) return;
  try {
    await env.DB.prepare("INSERT INTO watch_log (at, result) VALUES (?, ?)").bind(new Date().toISOString(), JSON.stringify(result)).run();
    await env.DB.prepare("DELETE FROM watch_log WHERE id NOT IN (SELECT id FROM watch_log ORDER BY id DESC LIMIT 30)").run();
  } catch (e) { console.log("watch: record failed", String(e)); }
}
