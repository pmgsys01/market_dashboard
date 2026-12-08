import pickle,json,re,pandas as pd,numpy as np
import warnings;warnings.filterwarnings('ignore')
out,idx,px=pickle.load(open('work/dash.pkl','rb'))
src=open(__import__('os').path.join(__import__('os').path.dirname(__file__),'export90.py')).read(); META=eval(src[src.index('META=')+5:src.index('\n}\n')+2])
LAUNCH=json.load(open('work/launch.json'))
# every array starts at SPY's launch (the earliest), so position i is the i-th date of SPY's history rows,
# which is how the page indexes them; days before an ETF's own launch are null
H=int((idx>=min(x['launch'] for x in LAUNCH.values())).sum())
rows=[]
for v,ind in out.items():
    for k,(raw,sc) in ind.items():
        sec,label,fmt,rule=META[k]
        s=pd.Series(sc,index=idx).astype(float).iloc[-H:]
        r={'view':v,'id':k,'fmt':fmt,'s':[None if pd.isna(x) else int(round(x)) for x in s]}
        if k=='B_hl':
            rr=raw.iloc[-H:]
            r['h']=[None if not isinstance(x,tuple) or pd.isna(x[0]) else int(x[0]) for x in rr]; r['l']=[None if not isinstance(x,tuple) or pd.isna(x[1]) else int(x[1]) for x in rr]
        else:
            dec=int(re.search(r'\.(\d)f',fmt).group(1)) if '.' in fmt else 0
            rr=pd.Series(raw,index=idx).astype(float).iloc[-H:]
            r['v']=[None if not np.isfinite(x) else round(float(x),dec) for x in rr]
        rows.append(r)
meta=[{'label':'Input','value':'For each ETF view and each signal id, the daily 0-100 score (s) and raw reading (v; for B_hl the new-high count h and new-low count l) for every trading day from SPY\'s launch (null before each ETF\'s own launch) to '+str(idx[-1])[:10]+', aligned with the history dataset dates. fmt is the display format of the reading.'},
      {'label':'Code','value':open(__import__('os').path.join(__import__('os').path.dirname(__file__),'build_signals.py')).read()},{'label':'As of','value':str(idx[-1])[:10]}]
json.dump({'rows':rows,'meta':meta},open('out/signals.json','w'),separators=(',',':'))
print(len(rows))
