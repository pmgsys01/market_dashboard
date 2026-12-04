"""Build site/index.html: the dashboard page (page/artifact_page.html) wrapped in site/shell.html,
which stands in for the artifact runtime (dash.data/draw/calc, theme variables, d3).

    python site/build.py
"""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

page = open(os.path.join(ROOT, 'page/artifact_page.html'), encoding='utf-8').read()
page = re.sub(r'<meta name="dash-[^"]*"[^>]*>\n?', '', page)
shell = open(os.path.join(HERE, 'shell.html'), encoding='utf-8').read()
assert shell.count('<!--PAGE-->') == 1
open(os.path.join(HERE, 'index.html'), 'w', encoding='utf-8').write(shell.replace('<!--PAGE-->', page.strip()))
print('wrote site/index.html')
