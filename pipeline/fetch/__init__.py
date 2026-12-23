"""每個資料源一支：SOURCE_ID、LICENSE、HOME、fetch(web, snap)；有舊手動檔的另有 legacy(old_dir)。
KEEP_ALL_SNAPSHOTS=True 的來源（滾動式 RSS）雲端發布時保留全部快照，建庫時合併。"""
SOURCES = ('sali', 'cuad', 'ey', 'moj', 'commonpaper', 'contractnli', 'acord', 'maud', 'fsc', 'fscbank', 'ledgar')


def keep_all():
    import importlib
    return tuple(s for s in SOURCES if getattr(importlib.import_module(f'pipeline.fetch.{s}'), 'KEEP_ALL_SNAPSHOTS', False))
