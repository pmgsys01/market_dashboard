import json,pickle,pandas as pd,numpy as np
out,idx,px=pickle.load(open('work/dash.pkl','rb'))
dd=json.load(open('out/dashboard_data90.json'))
old=json.load(open('out/history.json'))
rows=[]
for v,vd in dd['views'].items():
    ind=out[v]; dates=vd['dates']; h=vd['history']
    # standardized thrust sigma (expanding, no look-ahead)
    zs=[]
    for i in ('M_wadt','M_upv','M_wspt','M_zbt'):
        x=pd.Series(ind[i][0].values,index=idx).astype(float)
        zs.append((x-x.expanding(200).mean())/x.expanding(200).std())
    c=pd.concat(zs,axis=1).mean(axis=1); zt=(c-c.expanding(200).mean())/c.expanding(200).std()
    raw={k:pd.Series(ind[k][0].values,index=idx).astype(float) for k in ('M_zbt','M_wadt','M_upv','B_20','B_50')}   # B_20, B_50: % of the ETF's own stocks above their 20-/50-day average
    key=[str(d)[:10] for d in idx]
    pos={k:i for i,k in enumerate(key)}
    r1=lambda x,n=1: None if x is None or (isinstance(x,float) and np.isnan(x)) else round(float(x),n)
    for j,d in enumerate(dates):
        ds=str(d)[:10]; i=pos[ds]
        r={'view':v,'date':ds,'price':vd['price'][j]}
        for k in ('Overall','Trend','Breadth','Momentum','Thrust'): r[k]=h[k][j]
        for k in ('Overall','Trend','Breadth','Momentum'): r['z'+k]=h['z'+k][j]
        r['zThrust']=r1(zt.iloc[i]); r['zweig']=r1(raw['M_zbt'].iloc[i],2); r['wadt']=r1(raw['M_wadt'].iloc[i],2); r['upv']=r1(raw['M_upv'].iloc[i],1); r['b20']=r1(raw['B_20'].iloc[i],1); r['b50']=r1(raw['B_50'].iloc[i],1)
        rows.append(r)
json.dump({'rows':rows,'meta':old['meta']},open('out/history.json','w'))
print(len(rows))
