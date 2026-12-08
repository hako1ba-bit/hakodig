// 見張り（worker/watchdog.js）のテスト。GitHub API の返事を差し替えて動きを確かめる
// 実行: node tests/watchdog.mjs
import { watchdog } from "../worker/watchdog.js";

const NOW = Date.parse("2026-12-07T20:02:00Z"); // 日本時間 12/8 5:02
const ago = m => new Date(NOW - m * 60000).toISOString();
const res = (status, body = {}) => ({ ok: status >= 200 && status < 300, status, json: async () => body });

function fakeApi(runs, jobs = {}, cancelStatus = 202, cancelWorks = true) {
  const calls = [];
  const gone = new Set();
  const api = async (path, opt = {}) => {
    calls.push(`${opt.method || "GET"} ${path}`);
    if (path.startsWith("/actions/workflows/update.yml/runs")) return res(200, { workflow_runs: runs });
    const m = path.match(/^\/actions\/runs\/(\d+)\/jobs$/);
    if (m) return res(200, { total_count: jobs[m[1]] ?? 0 });
    if (path.endsWith("/force-cancel")) { gone.add(path.split("/")[3]); return res(202); }
    if (path.endsWith("/cancel")) { if (cancelStatus === 202 && cancelWorks) gone.add(path.split("/")[3]); return res(cancelStatus); }
    const st = path.match(/^\/actions\/runs\/(\d+)$/);
    if (st) return res(200, { status: gone.has(st[1]) ? "completed" : "queued" });
    if (path.endsWith("/dispatches")) return res(204);
    return res(404);
  };
  return { api, calls };
}

let fail = 0;
async function check(name, runs, jobs, want, cancelStatus, cancelWorks) {
  const { api, calls } = fakeApi(runs, jobs, cancelStatus, cancelWorks);
  const log = console.log; console.log = () => {};
  const res0 = await watchdog({}, api, NOW, async () => {});
  console.log = log;
  const got = { cancelled: res0.cancelled.map(c => c.id), redispatched: res0.redispatched };
  const afterOk = res0.cancelled.every(c => c.after === "completed");
  const ok = afterOk && JSON.stringify(got) === JSON.stringify(want.result) &&
    (want.calls || []).every(c => calls.includes(c)) && (want.notCalls || []).every(c => !calls.includes(c));
  console.log(ok ? "OK  " : "NG  ", name, ok ? "" : JSON.stringify({ got, calls }));
  if (!ok) fail++;
}

const done = { id: 1, status: "completed", created_at: ago(600) };
// 12/8 の再現：4:17 の実行が45分間ジョブなしで待ち → 取り消して合図し直す
await check("止まった実行を取り消して合図し直す", [{ id: 9, status: "queued", created_at: ago(45) }, done], {},
  { result: { cancelled: [9], redispatched: true }, calls: ["POST /actions/runs/9/cancel", "POST /actions/workflows/update.yml/dispatches"] });
// ふつうの朝：更新が動いている → 何もしない
await check("更新が動いていれば何もしない", [{ id: 2, status: "in_progress", created_at: ago(45) }, done], {},
  { result: { cancelled: [], redispatched: false }, notCalls: ["POST /actions/workflows/update.yml/dispatches"] });
// 作られた直後でまだジョブがない → 待つ
await check("作られたばかりの実行は待つ", [{ id: 3, status: "queued", created_at: ago(5) }], {},
  { result: { cancelled: [], redispatched: false } });
// ジョブはあるが順番待ち（ランナー待ち）→ 待つ
await check("ジョブがある待ちは取り消さない", [{ id: 4, status: "queued", created_at: ago(45) }], { 4: 1 },
  { result: { cancelled: [], redispatched: false } });
// 前の更新の終わり待ち（pending）→ 待つ
await check("前の更新の終わり待ちは取り消さない", [{ id: 5, status: "pending", created_at: ago(45) }], {},
  { result: { cancelled: [], redispatched: false } });
// 止まった実行と動いている更新が両方 → 取り消すだけ
await check("動いている更新があれば合図は出さない", [{ id: 6, status: "queued", created_at: ago(45) }, { id: 7, status: "in_progress", created_at: ago(40) }], {},
  { result: { cancelled: [6], redispatched: false }, notCalls: ["POST /actions/workflows/update.yml/dispatches"] });
// 合図そのものが届かず実行がない → 合図し直す（済んでいれば update.yml の check で止まる）
await check("実行がなければ合図し直す", [done], {}, { result: { cancelled: [], redispatched: true } });
// ふつうの取り消しが効かない → 強制取り消し
await check("取り消せないときは強制取り消し", [{ id: 8, status: "queued", created_at: ago(45) }], {},
  { result: { cancelled: [8], redispatched: true }, calls: ["POST /actions/runs/8/force-cancel"] }, 409);

// 取り消しの合図は受け付けられたのに残る（12/8 17:02 の再現）→ 確かめて強制取り消し
await check("取り消しが効かず残ったら強制取り消し", [{ id: 10, status: "queued", created_at: ago(45) }], {},
  { result: { cancelled: [10], redispatched: true }, calls: ["POST /actions/runs/10/cancel", "GET /actions/runs/10", "POST /actions/runs/10/force-cancel"] }, 202, false);
// 取り消しが効いたら強制取り消しはしない
await check("取り消しが効けば強制取り消しはしない", [{ id: 11, status: "queued", created_at: ago(45) }], {},
  { result: { cancelled: [11], redispatched: true }, notCalls: ["POST /actions/runs/11/force-cancel"] });

console.log(fail ? `${fail} 件 NG` : "すべて OK");
process.exit(fail ? 1 : 0);
