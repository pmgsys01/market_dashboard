import json,pickle,pandas as pd,numpy as np
r=pickle.load(open('work/valuation.pkl','rb'))
d=json.load(open('out/history.json'))
f=lambda x,n: None if x is None or not np.isfinite(x) else round(float(x),n)
import bisect
def xpct(s,minn=1260):
    out=np.full(len(s),np.nan); hist=[]
    for i,x in enumerate(s.values):
        if np.isfinite(x):
            if len(hist)>=minn: out[i]=bisect.bisect_left(hist,x)/len(hist)*100
            bisect.insort(hist,x)
    return out
for v,df in r.items():
    for k in ('pe','cape','ps','eyGap'): df['p_'+k]=xpct(df[k])
m={v:{str(k)[:10]:row for k,row in df.iterrows()} for v,df in r.items()}
for row in d['rows']:
    x=m[row['view']].get(row['date'])
    for k,n in (('pe',1),('cape',1),('ps',2),('eyGap',2),('z_pe',1),('z_cape',1),('z_ps',1),('z_eyGap',1),('p_pe',0),('p_cape',0),('p_ps',0),('p_eyGap',0)):
        row[k]=f(x[k],n) if x is not None else None
for mm in d['meta']:
    if mm['label']=='Input' and 'p_* =' not in mm['value']:
        mm['value']=mm['value'].split(' Valuation (from FMP')[0]

        mm['value']+=(" Valuation (from FMP quarterly income statements and split-adjusted, not dividend-adjusted, prices of the current holdings; a quarter counts from its filing date; holdings reporting in non-USD currencies and ~50 recently listed or unavailable names are left out): pe = market value / trailing 4-quarter net income; cape = market value / 10-year average inflation-adjusted net income (CPI); ps = market value / trailing 4-quarter revenue; summed across holdings (cap-weighted) except RSP, which uses the equal-weighted average of each stock's yield (harmonic mean). eyGap = earnings yield (100/pe) minus the 10-year Treasury yield (quarterly samples, interpolated), in percentage points. p_* = percentile rank (0-100) of that day's reading among all earlier days (at least 5 years), no look-ahead. z_* = standard deviations from that measure's own history up to that day (at least 5 years).")
    if mm['label']=='dash.py + export.py':
        mm['value']=mm['value'].split('\n\n# ---- valuation.py ----')[0]

        mm['value']+="\n\n# ---- valuation.py ----\n"+open(__import__('os').path.join(__import__('os').path.dirname(__file__),'valuation.py')).read()+"\n\n# ---- add_valuation.py ----\n"+open(__import__('os').path.join(__import__('os').path.dirname(__file__),'add_valuation.py')).read()
json.dump(d,open('out/history.json','w'),separators=(',',':'))
print('ok')
