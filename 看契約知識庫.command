#!/bin/zsh
# 雙擊開啟契約知識庫（雲端網頁，本機不需要任何資料）
open "https://elainechi-art.github.io/contract-kb/"
# 開發用：本機有 data/ 時可用 Datasette 檢視 → DEV=1 ./看契約知識庫.command
if [ -n "${DEV:-}" ] && [ -f data/build/kb.sqlite ]; then
  cd "$(dirname "$0")"
  python3 -m datasette serve -m viewer/metadata.json --template-dir viewer/templates -p 8701 -h 127.0.0.1 \
    --immutable data/build/kb.sqlite data/state/state.sqlite --setting default_page_size 50 &
  sleep 3; open "http://127.0.0.1:8701/"
fi
