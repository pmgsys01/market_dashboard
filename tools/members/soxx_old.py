"""SOXX holdings from iShares Trust N-Q / N-CSR(S) filings (2006-2019): -> dl_sec/soxx_old.json
{period date: [[name, shares], ...]} by parsing the fund's Schedule of Investments text."""
import html, json, os, re, sys, datetime as dt
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
import sec
FUND = re.compile(r'iSHARES\s*®?\s*(?:S&P\s*GSTI|PHLX\s*SOX|PHLX)?\s*SEMICONDUCTOR\s*(?:SECTOR\s*)?(?:INDEX\s*FUND|ETF)', re.I)
MON = r'(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}'
def filings(form):
    s = open(os.path.join(H, f'dl_sec/soxx_{form}.xml')).read()
    return re.findall(r'<filing-date>(.*?)</filing-date>.*?<filing-href>(.*?)</filing-href>.*?<filing-type>(.*?)</filing-type>', s, re.S) or \
        [(a, b, form) for a, b in re.findall(r'<filing-date>(.*?)</filing-date>.*?<filing-href>(.*?)</filing-href>', s, re.S)]
def text(url):
    h = sec.get(url).decode('utf-8', 'replace')
    t = re.sub(r'<[^>]+>', '\n', h); t = html.unescape(t).replace('\xa0', ' ')
    return '\n'.join(x.strip() for x in t.split('\n') if x.strip())
NUM = re.compile(r'^\$?\s*\(?[\d,]+\)?$')
def parse(block):
    out, name = [], []
    lines = block.split('\n')
    i = 0
    while i < len(lines):
        ln = lines[i]
        if re.match(r'(?i)^(TOTAL|SHORT-TERM|MONEY MARKET|NET ASSETS|Other Assets|Investment Companies)', ln): break
        if NUM.match(ln) or ln == '$':
            if name and NUM.match(ln):
                nm = ' '.join(name)
                nm = re.sub(r'(\s+[a-z](,[a-z])*|(\([a-z]\))+)$', '', nm).strip()
                if not re.search(r'—|\d+\.\d+%|^(Security|Shares|Value)$', nm):
                    sh = int(re.sub(r'[^\d]', '', ln)); i += 1
                    while i < len(lines) and lines[i] == '$': i += 1
                    val = int(re.sub(r'[^\d]', '', lines[i])) if i < len(lines) and NUM.match(lines[i]) else None
                    out.append([nm, sh, val])
            name = []
        elif re.search(r'—\s*\(?\d+\.\d+\)?%|^(Security|Shares|Value|COMMON STOCKS.*|Schedule of Investments.*|\(Unaudited\))$', ln) or re.match(r'^\d{1,3}$', ln):
            name = []
        else:
            name.append(ln)
        i += 1
    return out
res = {}
for form in ('N-Q', 'N-CSR'):
    for fdate, href, ftype in filings(form):
        idx = sec.get(href).decode('utf-8', 'replace')
        docs = re.findall(r'href="(/Archives/[^"]+\.(?:htm|txt))"[^>]*>[^<]+</a></td>\s*<td[^>]*>([^<]*)</td>\s*<td[^>]*>([^<]*)<', idx)
        main = [d for d, typ, size in docs if typ.strip() in ('N-Q', 'N-CSR', 'N-CSRS')]
        if not main:
            print('no main doc', fdate, href); continue
        t = text('https://www.sec.gov' + main[0])
        got = 0
        for m in re.finditer(r'Schedule of Investments', t):
            head = t[m.end():m.end() + 400]
            k = head.find('\nSecurity\n')
            if k < 0: continue
            head = head[:k]
            if not re.search(r'(?i)semiconductor', head) or re.search(r'(?i)continued|global|msci|emerging', head):
                continue
            dm = re.search(MON, head.replace('\n', ' '))
            if not dm: continue
            d = dt.datetime.strptime(re.sub(r'\s+', ' ', dm.group(0)), '%B %d, %Y').date().isoformat()
            hold = parse(t[m.end() + k:m.end() + k + 60000])
            if len(hold) >= 10 and (d not in res or len(hold) > len(res[d])):
                res[d] = hold; got += 1
        print(fdate, ftype, main[0].split('/')[-1], 'snapshots', got, flush=True)
json.dump(dict(sorted(res.items())), open(os.path.join(H, 'dl_sec/soxx_old.json'), 'w'), indent=0)
print({d: len(v) for d, v in sorted(res.items())})
