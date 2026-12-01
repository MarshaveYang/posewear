#!/usr/bin/env python3
"""构建后收尾：隐藏图库导航中条目数为 0 的栏目。

背景：v1.5.x 的 12 个图库里有 7 个（表情/发型/历代服饰/场景/光影/道具/家具）
素材来自上游维护者本地档案 posewear-assets-archive，不随仓库分发，因此本部署
构建出来是 0 项。直接留着会显示「没有找到匹配的内容」，容易被误认为搜索坏了。

做法：只改写 dist/index.html（单页外壳，导航写死在这里）中 data-n="0" 的
导航按钮，再删掉因此变空的 <section>。不改上游任何源码，上游补齐档案后
（或删掉本步骤）栏目会自动回来。

用法：python3 scripts/hide-empty-tabs.py [dist 目录]
"""
import re
import sys

DIST = sys.argv[1] if len(sys.argv) > 1 else 'dist'
PAGE = f'{DIST}/index.html'

BUTTON = re.compile(
    r'[ \t]*<button type="button" data-tab="[a-z]+"><span>[^<]*</span>'
    r'<i class="nav-count" id="[^"]*"><b data-stat="[a-z]+" data-n="0"[^>]*>0</b></i></button>\n'
)
EMPTY_SECTION = re.compile(r'[ \t]*<section>\s*<h2>[^<]*</h2>\s*</section>\n')


def main():
    with open(PAGE, encoding='utf-8') as fh:
        html = fh.read()

    before = html.count('data-tab="')
    html, removed = BUTTON.subn('', html)
    html, sections = EMPTY_SECTION.subn('', html)
    after = html.count('data-tab="')

    if not removed:
        print('没有 0 项栏目，页面未改动')
        return

    with open(PAGE, 'w', encoding='utf-8') as fh:
        fh.write(html)
    print(f'隐藏 {removed} 个空栏目按钮，清掉 {sections} 个空分组；'
          f'导航按钮 {before} → {after}')


if __name__ == '__main__':
    main()
