import json,bisect,datetime as dt
def nxt(ym):
    y,m=map(int,ym.split('-')); y,m=(y+1,1) if m==12 else (y,m+1); return y,m
def rel15(ym): y,m=nxt(ym); return f'{y:04d}-{m:02d}-15'
def relfri(ym):
    y,m=nxt(ym); d=dt.date(y,m,1)
    while d.weekday()!=4: d+=dt.timedelta(1)
    return d.isoformat()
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
cpi={x['date'][:7]:float(x['value']) for x in json.load(open('fund/cpi.json'))}
cpiY=yoy(cpi)
# PPI: finished goods yoy through 2010-10, final demand yoy from 2010-11
FG={};FD={}
for ln in open('macro/ppi_src.txt'):
    p=ln.split()
    if not p or p[0].startswith('#'): continue
    for i,v in enumerate(p[2:]):
        if v!='na': (FG if p[0]=='FG' else FD)[f'{p[1]}-{i+1:02d}']=float(v)
fgY=yoy(FG); fdY=yoy(FD)
ppiY={k:v for k,v in fgY.items() if k<='2010-10'}; ppiY.update({k:v for k,v in fdY.items() if k>='2010-11'})
un={x['date'][:7]:float(x['value']) for x in json.load(open('macro/unrate.json'))}
pe={x['date'][:7]:float(x['value']) for x in json.load(open('macro/payems.json'))}
jobs={}
for k in sorted(pe):
    y,m=map(int,k.split('-')); y0,m0=(y-1,12) if m==1 else (y,m-1); pk=f'{y0:04d}-{m0:02d}'
    if pk in pe: jobs[k]=round(pe[k]-pe[pk])
def series(vals,relf):
    ev=sorted((relf(k),k,v) for k,v in vals.items()); return [e[0] for e in ev],ev
S={'cpiY':series(cpiY,rel15),'ppiY':series(ppiY,rel15),'unr':series(un,relfri),'jobs':series(jobs,relfri)}
h=json.load(open('out/history.json'))
for r in h['rows']:
    d=r['date']
    for f,(ks,ev) in S.items():
        i=bisect.bisect_right(ks,d)-1
        r[f]=ev[i][2] if i>=0 else None
        if f in('cpiY','jobs'): r[f+'M']=ev[i][1] if i>=0 else None
m=h['meta']
note=" Inflation and jobs: CPI and PPI are shown as % change from a year earlier; PPI is finished goods (FRED WPSFD49207) through Oct 2010 and final demand (FRED PPIFIS, today's headline PPI) from Nov 2010; CPI is FMP's CPI index. Unemployment rate and nonfarm payrolls (monthly change in jobs, thousands) are from FMP. Each month's figure is applied from about when it was released: the 15th of the following month for CPI and PPI, the first Friday of the following month for jobs. Values are today's revised figures, not first-reported."
for e in m:
    if e.get('label','').lower().startswith('input') and 'Inflation and jobs' not in e['value']: e['value']+=note
json.dump(h,open('out/history.json','w'),separators=(',',':'))
x=[r for r in h['rows'] if r['view']=='SPY']
for d in ['1991-01-02','2008-10-10','2020-05-15','2022-07-15','2026-12-02']:
    r=next(r for r in x if r['date']>=d);print(r['date'],{k:r.get(k) for k in ['ff','gold','cpiY','cpiYM','ppiY','unr','jobs','jobsM']})
