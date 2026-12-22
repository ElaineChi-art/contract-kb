#!/bin/zsh
# 雙擊開啟：本機契約知識庫瀏覽器（資料不出這台電腦，只聽 127.0.0.1）
# 每次都重開伺服器，確保看到的是最新發布的版本
cd "$(dirname "$0")"
PORT=8701
lsof -ti tcp:$PORT | xargs kill 2>/dev/null; sleep 1
.venv/bin/datasette serve -m viewer/metadata.json --template-dir viewer/templates -p $PORT -h 127.0.0.1 \
  --immutable data/build/kb.sqlite data/state/state.sqlite \
  --setting default_page_size 50 --setting sql_time_limit_ms 5000 --setting truncate_cells_html 300 \
  > "${TMPDIR:-/tmp}/contract-kb-viewer.log" 2>&1 &
for i in {1..20}; do curl -s -o /dev/null "http://127.0.0.1:$PORT/" && break; sleep 0.5; done
[ -n "${NO_OPEN:-}" ] || open "http://127.0.0.1:$PORT/"   # 每週排程重開時不跳視窗
