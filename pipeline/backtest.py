import json,pandas as pd,numpy as np
d=json.load(open('out/history.json'))
df=pd.DataFrame(d['rows'])
def q(z,a):
    if pd.isna(z) or pd.isna(a): return None
    return 'Buy' if a>=50 and z<0 else 'Hold' if a>=50 else 'Watch' if z<0 else 'Sell'
res={}
for v,s in df.groupby('view'):
    s=s.sort_values('date').reset_index(drop=True)
    o=s.Overall
    sig1=[q(z,a) for z,a in zip(s.zOverall,o)]
    y=o.rolling(63).mean(); x=(o-o.rolling(21).mean())/o.rolling(252).std()
    sig3=[q(a,b) for a,b in zip(x,y)]
    y12=o.rolling(252).mean(); x12=(o-o.rolling(63).mean())/o.rolling(252).std()
    sig12=[q(a,b) for a,b in zip(x12,y12)]
    start=next((i for i in range(len(s)) if sig1[i] and sig3[i] and sig12[i]),None)
    if start is None:   # no signals yet (holdings history too short): no backtest
        res[v]=None; print(v,'no signals yet'); continue
    inc=json.load(open('work/launch.json'))[v]['launch']
    start=max(start,next(i for i in range(len(s)) if s.date[i]>=inc))
    ret=s.price.pct_change().fillna(0).values
    def run(sig):
        pos=1.0; f=1e6; out=[None]*len(s); n=0
        for i in range(start,len(s)):
            if i>start: f*=1+pos*ret[i]
            out[i]=f
            # signal at close i applies from i+1
            ns=pos
            if sig is not None and sig[i] is not None:
                if sig[i]=='Buy': ns=1.0
                elif sig[i]=='Sell': ns=0.0
            if ns!=pos: n+=1
            pos=ns
        return out,n
    bh,_=run(None); f1,n1=run(sig1); f3,n3=run(sig3); f12,n12=run(sig12); f12,n12=run(sig12)
    first12=next((s.date[i] for i in range(len(s)) if sig12[i]),None)
    idx=s.index
    for i,r in s.iterrows():
        pass
    res[v]=dict(start=s.date[start],bh=bh,f1=f1,f3=f3,f12=f12,n1=n1,n3=n3,dates=list(s.date))
    print(v,'1Y signals from',first12)
    yrs=(pd.Timestamp(s.date.iloc[-1])-pd.Timestamp(s.date[start])).days/365.25
    def stats(f):
        a=np.array(f[start:]); dd=(a/np.maximum.accumulate(a)-1).min()
        return a[-1], (a[-1]/1e6)**(1/yrs)-1, dd
    print(v,s.date[start],'yrs %.1f'%yrs)
    for nm,f,n in [('buy&hold',bh,0),('σ-1yr',f1,n1),('3M',f3,n3),('12M',f12,n12)]:
        e,c,dd=stats(f); print(f'   {nm:9s} end ${e/1e6:.2f}M  CAGR {c*100:.1f}%  maxDD {dd*100:.0f}%  trades {n}')
# write into rows
m={v:{dt:(r['bh'][i],r['f1'][i],r['f3'][i],r['f12'][i]) for i,dt in enumerate(r['dates'])} for v,r in res.items() if r}
for row in d['rows']:
    a,b,c,e=m[row['view']][row['date']] if row['view'] in m else (None,)*4
    row['fund12M']=None if e is None else round(e)
    row['fundHold']=None if a is None else round(a); row['fundSig1Y']=None if b is None else round(b); row['fund3M']=None if c is None else round(c)
json.dump(d,open('out/history.json','w'))
