import json,bisect,datetime as dt
import store
def yoy(s):  # s: {ym: value}
    out={}
    for k,v in s.items():
        y,m=k.split('-'); p=f'{int(y)-1}-{m}'
        if p in s: out[k]=round(100*(v/s[p]-1),2)
        else:  # base month never published (e.g. Oct 2025 shutdown): average of the months around it
            y0,m0=int(y)-1,int(m); a=f'{y0-(m0==1):04d}-{12 if m0==1 else m0-1:02d}'; b=f'{y0+(m0==12):04d}-{1 if m0==12 else m0+1:02d}'
            if a in s and b in s: out[k]=round(100*(v/((s[a]+s[b])/2)-1),2)
    return out
# CPI
cpi=store.read('monthly','cpi')
cpiY=yoy(cpi)
# PPI: finished goods yoy through 2010-10, final demand yoy from 2010-11
FG=store.read('monthly','ppi_fg');FD=store.read('monthly','ppi_fd')
fgY=yoy(FG); fdY=yoy(FD)
ppiY={k:v for k,v in fgY.items() if k<='2010-10'}; ppiY.update({k:v for k,v in fdY.items() if k>='2010-11'})
# PCE (BEA, via FRED): headline and core (excluding food and energy), released late the next month
PREL={k:r for k,(v,r) in store.read('monthly','pce',released=True).items()}
PCREL={k:r for k,(v,r) in store.read('monthly','pce_core',released=True).items()}
pceY=yoy(store.read('monthly','pce')); pcecY=yoy(store.read('monthly','pce_core'))
# Unemployment and payrolls moved to add_labor.py (Labor market panel).
# each month applies from its release date as stored (about the 15th of the next month)
REL={**{k:r for k,(v,r) in store.read('monthly','ppi_fg',released=True).items()},**{k:r for k,(v,r) in store.read('monthly','ppi_fd',released=True).items()}}
CREL={k:r for k,(v,r) in store.read('monthly','cpi',released=True).items()}
def series(vals,rel):
    ev=sorted((rel[k],k,v) for k,v in vals.items()); return [e[0] for e in ev],ev
S={'cpiY':series(cpiY,CREL),'ppiY':series(ppiY,REL),'pceY':series(pceY,PREL),'pcecY':series(pcecY,PCREL)}
h=json.load(open('out/history.json'))
for r in h['rows']:
    d=r['date']
    for f,(ks,ev) in S.items():
        i=bisect.bisect_right(ks,d)-1
        r[f]=ev[i][2] if i>=0 else None
        if f in ('cpiY','pceY'): r[f+'M']=ev[i][1] if i>=0 else None
m=h['meta']
note=" Inflation: CPI and PPI are shown as % change from a year earlier; PPI is finished goods (FRED WPSFD49207) through Oct 2010 and final demand (FRED PPIFIS, today's headline PPI) from Nov 2010; CPI is FMP's CPI index. Each month's figure is applied from about when it was released, the 15th of the following month. Values are today's revised figures, not first-reported."
note2=" PCE: the personal consumption expenditures price index (BEA, FRED PCEPI) and core PCE excluding food and energy (FRED PCEPILFE, the Fed's preferred gauge), % change from a year earlier; each month applies from the last day of the following month (BEA publishes it in the last week or so), never earlier than its release."
for e in m:
    if e.get('label','').lower().startswith('input') and 'Inflation:' not in e['value']: e['value']+=note
    if e.get('label','').lower().startswith('input') and 'PCE:' not in e['value']: e['value']+=note2
json.dump(h,open('out/history.json','w'),separators=(',',':'))
x=[r for r in h['rows'] if r['view']=='SPY']
for d in ['1991-01-02','2008-10-10','2020-05-15','2022-07-15','2026-12-02']:
    r=next(r for r in x if r['date']>=d);print(r['date'],{k:r.get(k) for k in ['cpiY','cpiYM','ppiY','pceY','pceYM','pcecY']})
