#!/usr/bin/env python3
"""深度姿势图片自存。

上游 build.py 在设 POSEWEAR_ASSET_HOST 时会把 depths.json 里的图片地址改写成
<asset_host>/d/thumbs|img/，但图片本身要自己放到素材站。本脚本从 depth/packs
的 items.json 取相对路径，按 manifest 的 base 下载到 assets-raw/depth/，再
硬链接进 dist-assets/d/。可重复执行，已存在的文件跳过。

用法：python3 scripts/fetch-depth-images.py [--jobs 16] [--no-link]
"""
import argparse
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS = os.path.join(ROOT, 'depth', 'packs')
RAW = os.path.join(ROOT, 'assets-raw', 'depth')
OUT = os.path.join(ROOT, 'dist-assets', 'd')
UA = {'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                    'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'}


def collect():
    """返回 [(url, 相对路径)]，相对路径形如 thumbs/xxx.jpg。"""
    jobs, seen = [], set()
    for folder in sorted(os.listdir(PACKS)):
        base = os.path.join(PACKS, folder)
        mp = os.path.join(base, 'manifest.json')
        if not os.path.isfile(mp):
            continue
        man = json.load(open(mp, encoding='utf-8'))
        if (man.get('source') or 'hotlink') != 'hotlink':
            continue  # local 包的图由 build.py 复制
        origin = (man.get('base') or man.get('site') or '').rstrip('/')
        ip = os.path.join(base, man.get('items') or 'items.json')
        doc = json.load(open(ip, encoding='utf-8'))
        rows = doc.get('items') if isinstance(doc, dict) else doc
        fields = {'thumb': 'サムネ', 'full': '原寸'}
        fields.update(man.get('fields') or {})
        for row in rows:
            for key in ('thumb', 'full'):
                rel = row.get(fields[key])
                if not rel or rel in seen:
                    continue
                seen.add(rel)
                jobs.append((origin + '/' + rel, rel))
    return jobs


def fetch(url, dst):
    if os.path.isfile(dst) and os.path.getsize(dst) > 0:
        return 'skip'
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + '.part'
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r, open(tmp, 'wb') as f:
                shutil.copyfileobj(r, f)
            if os.path.getsize(tmp) == 0:
                raise IOError('空文件')
            os.replace(tmp, dst)
            return 'ok'
        except Exception as e:
            if os.path.exists(tmp):
                os.remove(tmp)
            if attempt == 2:
                return 'FAIL %s (%s)' % (url, e)
            time.sleep(1 + attempt)
    return 'FAIL'


def link(src_root, dst_root):
    """把 assets-raw/depth 下的图硬链接进 dist-assets/d。"""
    n = 0
    for dirpath, _, files in os.walk(src_root):
        rel_dir = os.path.relpath(dirpath, src_root)
        for name in files:
            src = os.path.join(dirpath, name)
            dst = os.path.join(dst_root, rel_dir, name)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if os.path.exists(dst):
                os.remove(dst)
            try:
                os.link(src, dst)
            except OSError:
                shutil.copy2(src, dst)
            n += 1
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--jobs', type=int, default=16)
    ap.add_argument('--no-link', action='store_true', help='只下载，不链接进 dist-assets')
    a = ap.parse_args()

    jobs = collect()
    if not jobs:
        sys.exit('未找到热链包的图片清单')
    print('待处理 %d 个文件（%d 缩略图 / %d 原图）' % (
        len(jobs), sum(1 for _, r in jobs if r.startswith('thumbs/')),
        sum(1 for _, r in jobs if r.startswith('img/'))))

    results = {}
    with ThreadPoolExecutor(max_workers=a.jobs) as pool:
        futures = [pool.submit(fetch, u, os.path.join(RAW, r)) for u, r in jobs]
        for f in futures:
            r = f.result()
            key = r.split(' ')[0]
            results[key] = results.get(key, 0) + 1
            if r.startswith('FAIL'):
                print(r, file=sys.stderr)

    print('下载结果:', results)
    if results.get('FAIL'):
        sys.exit('有 %d 个文件失败，重跑本脚本补齐' % results['FAIL'])

    if not a.no_link:
        n = link(RAW, OUT)
        print('已链接进 dist-assets/d: %d 个文件' % n)
    size = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(RAW) for f in fs)
    print('本地深度图合计 %.1f MB' % (size / 1048576))


if __name__ == '__main__':
    main()
