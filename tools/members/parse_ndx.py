"""Parse Wikipedia 'Historical components of the Nasdaq-100' changes table -> dl_ndx/changes.json
[{date, added: [ticker], removed: [ticker], reason}] (one entry per table row)."""
import json, re, datetime as dt, os, sys
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dl_ndx')
t = open(os.path.join(D, 'hist.wiki')).read()
t = t[t.index('id="changes"'):]
t = t[:t.index('\n|}')]
t = re.sub(r'<ref[^>]*/>', '', t); t = re.sub(r'<ref.*?</ref>', '', t, flags=re.S)
rows = [r for r in t.split('\n|-') ]
out, carry = [], None
def clean(c):
    c = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r'\1', c)
    c = re.sub(r'\{\{[^}]*\}\}', '', c)
    c = re.sub(r'(rowspan|colspan|style|data-sort-value)="[^"]*"\s*\|', '', c)
    return c.strip()
spans = {}
for r in rows:
    cells = [x for x in r.split('\n|')][1:]
    cells = [c for c in cells if not c.startswith('-') and not c.startswith('!')]
    if not cells or r.strip().startswith('!'):
        continue
    raw = cells
    # handle rowspan on the date cell: a row without a parseable date inherits the previous date
    vals = [clean(c) for c in raw]
    rs = [re.search(r'rowspan="(\d+)"', c) for c in raw]
    try:
        d = dt.datetime.strptime(vals[0], '%B %d, %Y').date().isoformat(); vals = vals[1:]; rs = rs[1:]
        if rs and False: pass
        carry = d
    except ValueError:
        d = carry
    while len(vals) < 5: vals.append('')
    out.append({'date': d, 'add': vals[0], 'add_name': vals[1], 'rem': vals[2], 'rem_name': vals[3], 'reason': vals[4][:160]})
json.dump(out, open(os.path.join(D, 'changes.json'), 'w'), indent=0)
print(len(out), 'rows', min(o['date'] for o in out if o['date']), max(o['date'] for o in out if o['date']))
bad = [o for o in out if not o['date'] or (not o['add'] and not o['rem'])]
print('odd rows', len(bad)); [print(b) for b in bad[:15]]
import collections
print(sorted(collections.Counter(o['date'][:4] for o in out).items()))
