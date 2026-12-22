#!/bin/zsh
# 每週自動更新（launchd 觸發，REQ-19）：抓官方資料 → 建庫 → 品質關卡 → 發布 → 驗收測試 → 通知。
# 任何一步失敗都通知，舊資料庫照常可用。
set -u
cd "$(dirname "$0")/.."
PY=/opt/anaconda3/bin/python3
export PYTHONUNBUFFERED=1   # 紀錄即時寫出
mkdir -p data/logs
LOG=data/logs/weekly-$(date +%Y%m%d-%H%M%S).log
notify() { osascript -e "display notification \"$2\" with title \"契約知識庫\" subtitle \"$1\"" >/dev/null 2>&1; }
{
  echo "== $(date) 開始"
  # 部分來源抓取失敗：那些來源沿用上一份快照（原始層 LATEST 不動），其餘照常建庫，並告警
  if ! $PY -m pipeline.fetch_all; then echo "部分來源抓取失敗"; notify "⚠️ 部分來源未更新" "沿用上一份快照繼續建庫；看 $LOG"; fi
  $PY -m pipeline.build; rc=$?
  case $rc in
    0) v=$(sqlite3 data/build/kb.sqlite "SELECT value FROM kb_meta WHERE key='kb_version'")
       ch=$(sqlite3 data/state/state.sqlite "SELECT count(*) FROM change_event WHERE build_run_id=(SELECT max(id) FROM build_run)")
       notify "✅ 已更新 $v" "依據原文變動 $ch 處；報告在 docs/reports"
       # 瀏覽頁若開著就重開，讓它讀新版
       if lsof -ti tcp:8701 >/dev/null 2>&1; then NO_OPEN=1 ./看契約知識庫.command >/dev/null 2>&1; fi ;;
    2) notify "⚠️ 品質關卡未過" "未發布，舊資料庫照常可用；看 docs/reports" ;;
    *) notify "❌ 建庫失敗" "舊資料庫照常可用；看 $LOG" ;;
  esac
  # 三組驗收測試互不相依，同時跑
  $PY -m pytest -q tests/test_v2.py > "$LOG.v2" 2>&1 & p1=$!
  $PY -m pytest -q tests/test_clean.py > "$LOG.clean" 2>&1 & p2=$!
  $PY -m unittest tests.test_raw > "$LOG.raw" 2>&1 & p3=$!
  fail=0; for p in $p1 $p2 $p3; do wait $p || fail=1; done
  cat "$LOG.v2" "$LOG.clean" "$LOG.raw"; rm -f "$LOG.v2" "$LOG.clean" "$LOG.raw"
  [ $fail = 0 ] || notify "⚠️ 驗收測試有失敗" "看 $LOG"
  echo "== $(date) 結束 rc=$rc tests_fail=$fail"
} >"$LOG" 2>&1
ls -t data/logs/weekly-*.log | tail -n +21 | xargs rm -f 2>/dev/null   # 只留最近 20 份紀錄
