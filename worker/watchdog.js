// 毎日の更新の見張り（2026-12-08〜）
//
// Cloudflare から合図を出しても、GitHub 側で実行が「待ち」のまま止まり、ジョブが一度も作られないことがある
// （2026-12-08 朝 4:17。予備の 5:56 の回が動くまで1時間40分止まった）。
// 合図の少し後（5:02・17:02）に様子を見て、止まった実行があれば取り消し、動いている更新がなければ合図を出し直す。
// 出し直した回も「済んでいれば何もしない」判定（update.yml の check）を通るので、二重に更新されることはない。

export const WATCH_CRONS = ["2 8,20 * * *"]; // 日本時間 5:02・17:02（4:17・16:32 の合図の45分後・30分後。wrangler.toml の crons と同じ文字列）
const STUCK_MIN = 20; // ジョブが作られないまま、これより長く待っている実行は止まったとみなす（分）

// api(path, options) は GitHub API（repos/hako1ba-bit/hakodig 以下）を呼ぶ関数。テストでは差し替える
export async function watchdog(env, api, nowMs = Date.now()) {
  const r = await api("/actions/workflows/update.yml/runs?per_page=20");
  if (!r.ok) { console.log("watch: list failed", r.status); return { error: r.status }; }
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
  const cancelled = [];
  for (const id of stuck) {
    let c = await api(`/actions/runs/${id}/cancel`, { method: "POST" });
    if (!c.ok) c = await api(`/actions/runs/${id}/force-cancel`, { method: "POST" });
    console.log("watch: cancel stuck run", id, c.status);
    cancelled.push(id);
  }
  let redispatched = false;
  if (!alive) {
    const d = await api("/actions/workflows/update.yml/dispatches", {
      method: "POST", body: JSON.stringify({ ref: "main", inputs: { scheduled: "yes" } }),
    });
    console.log("watch: dispatch", d.status);
    redispatched = d.ok;
  }
  return { cancelled, redispatched };
}
