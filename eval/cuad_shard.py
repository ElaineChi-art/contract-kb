"""CUAD 官方評分基準（GitHub Actions 平行版）。
  python eval/cuad_shard.py split  <cuad目錄> <份數>      把 test.json 依合約切成 N 份（data/shards/test_XX.json）
  python eval/cuad_shard.py merge  <cuad目錄> <預測目錄> <輸出json> <模型名>
       合併各份 nbest_predictions_.json，用官方 evaluate.py 算 AUPR、80%/90% 召回率下的精確率。
預測本身由官方 train.py --do_eval 產生（見 .github/workflows/cuad-eval.yml）。全部是公開資料。"""
import glob, json, os, sys


def split(root, n):
    d = json.load(open(f'{root}/data/test.json'))
    os.makedirs(f'{root}/data/shards', exist_ok=True)
    docs = d['data']
    for i in range(n):
        part = {'version': d.get('version', 'v1'), 'data': docs[i::n]}
        json.dump(part, open(f'{root}/data/shards/test_{i:02d}.json', 'w'))
    print(f'{len(docs)} 份合約 → {n} 份')


def merge(root, pred_dir, out, name):
    root, pred_dir, out = map(os.path.abspath, (root, pred_dir, out))
    sys.path.insert(0, root)
    os.chdir(root)
    import evaluate as ev
    gt = ev.get_answers(ev.load_json('./data/test.json'))
    allp = {}
    files = sorted(glob.glob(f'{pred_dir}/**/nbest_predictions_.json', recursive=True))
    for f in files:
        allp.update(json.load(open(f)))
    missing = set(gt) - set(allp)
    assert not missing, f'缺 {len(missing)} 題的預測（{len(files)} 個檔）'
    tmp = f'{pred_dir}/merged'
    os.makedirs(tmp, exist_ok=True)
    json.dump({k: allp[k] for k in gt}, open(f'{tmp}/nbest_predictions_.json', 'w'))
    res = ev.get_results(tmp, gt, verbose=True)
    res.update(model=name, questions=len(gt), shards=len(files), evaluator='TheAtticusProject/cuad evaluate.py')
    json.dump(res, open(out, 'w'), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'split':
        split(sys.argv[2], int(sys.argv[3]))
    elif cmd == 'merge':
        merge(*sys.argv[2:6])
