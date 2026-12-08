-- 毎日の更新の見張り（worker/watchdog.js）の結果。GitHub の実行IDと状態だけで、利用者の情報は入らない。最新30件だけ残す
CREATE TABLE IF NOT EXISTS watch_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL,
  result TEXT NOT NULL
);
