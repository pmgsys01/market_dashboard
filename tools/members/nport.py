"""QQQ and SOXX holdings from N-PORT-P filings (2019 on) -> dl_sec/nport.json
{etf: {period end: [[cusip, isin, name, shares], ...]}} (equity holdings only)."""
import json, os, re, sys
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
import sec
def holdings(xml):
    s = xml.decode('utf-8', 'replace')
    per = re.search(r'<repPdDate>(.*?)</repPdDate>', s).group(1)
    out = []
    for b in re.findall(r'<invstOrSec>(.*?)</invstOrSec>', s, re.S):
        g = lambda k: (re.search(rf'<{k}>(.*?)</{k}>', b, re.S) or [None, ''])[1].strip()
        if g('assetCat') != 'EC':
            continue
        isin = re.search(r'<isin value="([^"]+)"', b)
        out.append([g('cusip'), isin.group(1) if isin else '', g('name'), float(g('balance') or 0)])
    return per, out
res = {'QQQ': {}, 'SOXX': {}}
q = json.load(open(os.path.join(H, 'dl_sec/qqq_sub.json')))['filings']['recent']
for f, acc in zip(q['form'], q['accessionNumber']):
    if f == 'NPORT-P':
        url = f'https://www.sec.gov/Archives/edgar/data/1067839/{acc.replace("-", "")}/primary_doc.xml'
        per, h = holdings(sec.get(url)); res['QQQ'][per] = h
s = open(os.path.join(H, 'dl_sec/soxx_NPORT-P.xml')).read()
for href in re.findall(r'<filing-href>(.*?)</filing-href>', s):
    url = href.rsplit('/', 1)[0] + '/primary_doc.xml'
    per, h = holdings(sec.get(url)); res['SOXX'][per] = h
for k in res:
    res[k] = dict(sorted(res[k].items()))
    print(k, {d: len(v) for d, v in res[k].items()})
json.dump(res, open(os.path.join(H, 'dl_sec/nport.json'), 'w'))
