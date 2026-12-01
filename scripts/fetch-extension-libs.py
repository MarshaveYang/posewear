#!/usr/bin/env python3
"""补齐 7 个扩展图库：表情 / 发型 / 历代服饰 / 场景 / 光影 / 道具 / 家具。

为什么需要：v1.5.x 的 build.py 要求 assets-raw 下有 8 份「扩展库档案」
（expression/dynasty/scene/light/prop/furn 的 data.json + charadb/hair.json
+ charadb/outfits.json），这些档案在维护者本地 posewear-assets-archive，
不随仓库分发，官方 prep-modules.py 需要它才能生成。

做法：作者的生产站已经把这些库构建上线了，数据与图片都是 CC0（CharaDB
部分为热链，不下载图片），所以直接从线上还原：
  数据  https://posewear.pages.dev/assets/<lib>.<hash>.json
  缩略图 https://pwimg.0vo.pro/<t>      （作者 R2 自定义域，w300）
  原图   https://pwimg.0vo.pro/<o>      （w900）

产出（与 prep-modules.py 同构，build.py 可直接消费）：
  assets-raw/<sub>/data.json                 条目 + views 视角映射
  assets-raw/<sub>/files/w300|w900/<id>_<view>.webp
  assets-raw/charadb/hair.json               发型 122 条（热链，无图）
  assets-raw/charadb/outfits.json            CharaDB 服装 440 条（热链，无图）

用法：python3 scripts/fetch-extension-libs.py [--only expression,dynasty,...]
可重复执行，已存在的文件会跳过。
"""
import json
import os
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor

SITE = 'https://posewear.pages.dev'
IMG = 'https://pwimg.0vo.pro'
RAW = os.environ.get('POSEWEAR_RAW', 'assets-raw')
UA = {'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                    'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'}
WORKERS = 6

VIEW_KEY = {'正面': 'front', '斜侧': 'diag', '侧面': 'side', '背面': 'back',
            '俯视': 'above', '仰视': 'below', '平视': 'eye', '3/4 侧': 'tq'}
VIEW_ORDER = ['front', 'diag', 'side', 'back', 'above', 'below', 'eye', 'tq']

# sub 目录, 资源前缀, 官方数据名
MODULES = {
    'expression': ('expression', 'e', 'expressions'),
    'dynasty': ('dynasty', 'y', 'dynasties'),
    'scene': ('scene', 's', 'scenes'),
    'light': ('light', 'l', 'lights'),
    'prop': ('prop', 't', 'props'),
    'furn': ('furn', 'f', 'furniture'),
}


def get(url, tries=4):
    last = None
    for _ in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()
        except Exception as exc:  # noqa: BLE001 - 网络抖动一律重试
            last = exc
    raise RuntimeError(f'下载失败: {url}') from last


def save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.part'
    with open(tmp, 'wb') as fh:
        fh.write(data)
    os.replace(tmp, path)


def hashed_names():
    """从线上 JS 里解析出 <lib>.<hash>.json，上游换哈希也能跟上。"""
    html = get(SITE + '/').decode('utf-8', 'replace')
    js = set(re.findall(r'/assets/[A-Za-z0-9._-]+\.js', html))
    names = {}
    for path in sorted(js):
        try:
            text = get(SITE + path).decode('utf-8', 'replace')
        except RuntimeError:
            continue
        for lib, h in re.findall(r'\b([a-z]+)\.([0-9a-f]{10})\.json', text):
            names.setdefault(lib, f'{lib}.{h}.json')
    return names


def prep_module(key, names):
    sub, prefix, lib = MODULES[key]
    filename = names.get(lib)
    if not filename:
        raise RuntimeError(f'{lib}: 线上没找到数据文件')
    raw = get(f'{SITE}/assets/{filename}')
    save(f'{RAW}/{sub}/source/{filename}', raw)
    records = json.loads(raw)

    items, jobs, skipped = [], [], []
    for it in records:
        views = {}
        for ang in it.get('angles') or []:
            view = VIEW_KEY.get(ang['zh'])
            if not view:
                skipped.append(f"{it['id']}:{ang['zh']}")
                continue
            name = f"{it['id']}_{view}.webp"
            views[view] = name
            t_url = f"{IMG}/{ang['t']}" if ang.get('t') else None
            o_url = f"{IMG}/{ang['o']}" if ang.get('o') else f"{SITE}/{ang['i']}"
            if t_url:
                jobs.append((t_url, f'{RAW}/{sub}/files/w300/{name}'))
            jobs.append((o_url, f'{RAW}/{sub}/files/w900/{name}'))
        if not views:
            print(f'  跳过零视角条目 {it["id"]}')
            continue
        extra = {k: v for k, v in it.items()
                 if k not in ('id', 'cat', 'ti', 'zh', 'en', 'ja', 'line', 'lineEn', 'no', 'angles')}
        items.append({
            'id': it['id'], 'cat': it['cat'], 'ti': it['ti'], 'zh': it['zh'],
            'en': it['en'], 'ja': it.get('ja', ''), 'line': it['line'], 'lineEn': it['lineEn'],
            'views': {v: views[v] for v in VIEW_ORDER if v in views},
            'extra': extra,
        })

    todo = [(u, p) for u, p in jobs if not os.path.exists(p)]
    done = [0]

    def work(job):
        url, path = job
        save(path, get(url))
        done[0] += 1
        if done[0] % 100 == 0 or done[0] == len(todo):
            print(f'  {done[0]}/{len(todo)} 张', flush=True)

    if todo:
        with ThreadPoolExecutor(WORKERS) as ex:
            list(ex.map(work, todo))

    with open(f'{RAW}/{sub}/data.json', 'w') as fh:
        json.dump(items, fh, ensure_ascii=False, separators=(',', ':'))
    note = f'，{len(skipped)} 个未知视角已跳过' if skipped else ''
    print(f'{sub}: {len(items)} 条 / {len(jobs)} 张图（新增 {len(todo)} 张）{note}')
    return len(items)


def prep_charadb(names):
    hair_name = names.get('hair')
    if not hair_name:
        raise RuntimeError('hair: 线上没找到数据文件')
    hair = get(f'{SITE}/assets/{hair_name}')
    save(f'{RAW}/charadb/source/{hair_name}', hair)
    save(f'{RAW}/charadb/hair.json', hair)
    print(f'charadb/hair: {len(json.loads(hair))} 条（图片热链，不下载）')

    anime_name = names.get('anime')
    if not anime_name:
        raise RuntimeError('anime: 线上没找到数据文件')
    anime = json.loads(get(f'{SITE}/assets/{anime_name}'))
    outfits = []
    for it in anime:
        if not it.get('ext'):
            continue
        name = it['ti']
        zh = it.get('zh') or ''
        zh = zh[len(name) + 1:] if zh.startswith(name + '，') else ''
        tags = [name] + (zh.rstrip('。').split('、') if zh else [])
        outfits.append({
            'id': it['id'], 'cat': it['cat'], 'catEn': it['catEn'], 'kw': it['kw'],
            'name': name, 'tagsZh': tags, 't': it['t'], 'm': it['m'], 'i': it['i'],
            'sens': bool(it.get('a')),
        })
    with open(f'{RAW}/charadb/outfits.json', 'w') as fh:
        json.dump(outfits, fh, ensure_ascii=False, separators=(',', ':'))
    print(f'charadb/outfits: {len(outfits)} 条（图片热链，不下载）')
    return len(outfits)


def main():
    only = None
    for arg in sys.argv[1:]:
        if arg.startswith('--only'):
            only = set((arg.split('=', 1)[1] if '=' in arg else sys.argv[sys.argv.index(arg) + 1]).split(','))
    names = hashed_names()
    print('线上数据文件:', ', '.join(sorted(names.values())))
    for key in MODULES:
        if only and key not in only:
            continue
        prep_module(key, names)
    if not only or 'charadb' in only:
        prep_charadb(names)
    print('完成。可以运行：python3 build.py')


if __name__ == '__main__':
    main()
