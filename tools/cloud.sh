#!/usr/bin/env bash
# 雲端（GitHub Actions）每週更新用：還原上一版 → （建庫在 workflow 裡）→ 發布到 GitHub Release。
#   tools/cloud.sh restore   下載最新一版的正式庫、狀態庫、原始快照
#   tools/cloud.sh publish   新版本 → 建新 Release；內容沒變 → 只更新最新 Release 的狀態庫
#   tools/cloud.sh rollback kb-<版本>   把現行版改回舊版（之後要重新部署網頁）
#   tools/cloud.sh prune     只保留最近 KEEP 版（可退版的範圍），更舊的刪掉（每版都能用 raw＋git 重建）
# 需要環境變數 GH_TOKEN（workflow 內建的 github.token）。
set -euo pipefail
cd "$(dirname "$0")/.."
KEEP=${KEEP:-4}
PY=${PY:-python3}
sq() { "$PY" -c 'import sqlite3,sys; print(sqlite3.connect(sys.argv[1]).execute(sys.argv[2]).fetchone()[0])' "$@"; }   # 不依賴 sqlite3 指令
TMP=${RUNNER_TEMP:-/tmp}/kb-release

# 「現行版」＝標記為 Latest 的 Release（退版就是把 Latest 標回舊版）；沒有標記時取最新建立的
latest_tag() { gh release list --limit 50 --json tagName,createdAt,isLatest \
  -q 'map(select(.tagName|startswith("kb-")))|((map(select(.isLatest))|.[0].tagName) // (sort_by(.createdAt)|reverse|.[0].tagName) // "")'; }

case "${1:-}" in
restore)
  tag=$(latest_tag)
  if [ -z "$tag" ]; then echo "第一次執行：沒有上一版，從零開始"; exit 0; fi
  rm -rf "$TMP"; mkdir -p "$TMP" data/build data/state data/raw
  gh release download "$tag" -D "$TMP" -p kb.sqlite.gz -p state.sqlite.gz -p raw-latest.tar.gz
  gunzip -c "$TMP/kb.sqlite.gz" > data/build/kb.sqlite
  gunzip -c "$TMP/state.sqlite.gz" > data/state/state.sqlite
  tar -xzf "$TMP/raw-latest.tar.gz" -C data/raw
  [ "$(sq data/build/kb.sqlite 'PRAGMA quick_check')" = ok ]
  [ "$(sq data/state/state.sqlite 'PRAGMA quick_check')" = ok ]
  echo "已還原 $tag"; rm -rf "$TMP" ;;
publish)
  v=$(sq data/build/kb.sqlite "SELECT value FROM kb_meta WHERE key='kb_version'")
  mkdir -p "$TMP"
  gzip -c data/state/state.sqlite > "$TMP/state.sqlite.gz"
  if gh release view "kb-$v" >/dev/null 2>&1; then
    gh release upload "kb-$v" "$TMP/state.sqlite.gz" --clobber      # 內容沒變：只更新建庫紀錄
    echo "內容沒變（$v），已更新狀態庫"; echo "new_version=" >> "${GITHUB_OUTPUT:-/dev/null}"; exit 0
  fi
  gzip -c data/build/kb.sqlite > "$TMP/kb.sqlite.gz"
  # 原始層只帶每個來源的 LATEST 快照（下次增量抓取與重建都只需要它）；
  # 滾動式來源（金管會 RSS 只列最新 20 則）帶全部快照，建庫時合併才會累積（ADR-13）
  keep=" $("$PY" -c 'from pipeline.fetch import keep_all; print(" ".join(keep_all()))') "
  list=(); for d in data/raw/*/; do s=$(basename "$d"); [ -f "$d/LATEST" ] || continue
    if [[ "$keep" == *" $s "* ]]; then
      list+=("$s/LATEST"); for q in "$d"*/; do n=$(basename "$q"); [[ $n == _* ]] && continue; [ -f "$q/manifest.json" ] && list+=("$s/$n"); done
    else list+=("$s/LATEST" "$s/$(cat "$d/LATEST")"); fi; done
  tar -czf "$TMP/raw-latest.tar.gz" -C data/raw "${list[@]}"
  rep="docs/reports/build-$v.md"; [ -f "$rep" ] || rep=/dev/null
  { echo "正式庫版本 $v（git $(git rev-parse --short HEAD)）。"; echo; echo "- kb.sqlite.gz：正式庫"; echo "- state.sqlite.gz：建庫與變動紀錄"; echo "- raw-latest.tar.gz：這版用到的原始快照"; echo; cat "$rep"; } > "$TMP/notes.md"
  gh release create "kb-$v" "$TMP/kb.sqlite.gz" "$TMP/state.sqlite.gz" "$TMP/raw-latest.tar.gz" \
     --title "正式庫 $v" --notes-file "$TMP/notes.md" --latest
  echo "new_version=$v" >> "${GITHUB_OUTPUT:-/dev/null}"; echo "已發布 kb-$v" ;;
rollback)
  t=${2:?要退回哪一版，例如 kb-2026.12.23-72bdfc5c}
  gh release view "$t" >/dev/null
  gh release edit "$t" --latest; echo "現行版改為 $t" ;;
prune)
  gh release list --limit 100 --json tagName,createdAt -q 'map(select(.tagName|startswith("kb-")))|sort_by(.createdAt)|reverse|.[].tagName' \
    | tail -n +$((KEEP+1)) | while read -r t; do [ "$t" = "$(latest_tag)" ] && continue; gh release delete "$t" --yes --cleanup-tag; echo "刪除舊版 $t"; done ;;
*) echo "用法：$0 restore|publish|prune"; exit 2 ;;
esac
