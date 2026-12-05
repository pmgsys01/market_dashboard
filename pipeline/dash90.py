import json,glob,re
import pandas as pd, numpy as np
C=pd.read_csv('store/close.csv.gz',index_col=0)
V=pd.read_csv('store/volume.csv.gz',index_col=0).reindex(index=C.index,columns=C.columns)
C=C[C.index>='1989-01-01']; V=V.reindex(C.index)
C={k:C[k].dropna().to_dict() for k in C.columns}; V={k:V[k].to_dict() for k in V.columns}
IDX={}
for k in ('GSPC','DJI','IXIC','RUT','VIX'):
    IDX[k]=pd.Series({x['date']:float(x['price']) for x in json.load(open(f'proxy/IDX_{k}.json'))}).sort_index()
sk=json.load(open('skcb.json'))
for s in ('SKHY','CBRS'):
    C.setdefault(s,{})
    for dd,p in sk[s]: C[s].setdefault(dd,p)
close=pd.DataFrame(C).sort_index(); vol=pd.DataFrame(V).reindex(close.index)
close=close[close.index>='1989-01-01']
cal=sorted(set(IDX['GSPC'].index)|set(close['SPY'].dropna().index))
close=close.reindex(cal); vol=vol.reindex(cal)
def splice(etf,proxy_ret):
    x=close[etf]; first=x.first_valid_index(); i0=close.index.get_loc(first)
    r=proxy_ret.reindex(close.index)
    vals=x.values.copy()
    for i in range(i0-1,-1,-1):
        rr=r.iloc[i+1]
        vals[i]=vals[i+1]/(1+rr) if pd.notna(rr) else vals[i+1]
    close[etf]=vals
    return first
PROXY_START={}
for etf,k in (('SPY','GSPC'),('DIA','DJI'),('QQQ','IXIC'),('IWM','RUT')):
    PROXY_START[etf]=splice(etf,IDX[k].reindex(close.index).ffill().pct_change())
print('last date',close.index[-1], 'stale:',[c for c in close.columns if pd.isna(close[c].iloc[-1])])
L=json.load(open('lists.json'))
hold0={'SOXX':'AMD AVGO NVDA MU INTC TXN ADI QCOM NXPI MPWR KLAC AMAT LRCX MRVL TSM SKHY TER MCHP ALAB ON ASML ENTG CRDO MTSI TSEM ASX CBRS UMC STM ARM'.split(),
      'QQQ':[x for x in L['qqq'] if x not in ('WBD','EA')],'DIA':L['dia']}
U=[]
for k in ('DIA','QQQ','SOXX'):
    for t in hold0[k]:
        if t not in U: U.append(t)
SP=[t for t in json.load(open('sp500.json'))]
hold={'SPY':[t for t in SP if t in close.columns and pd.notna(close[t].iloc[-1])],**hold0}; hold['RSP']=hold['SPY']
for etf in ('RSP','SOXX'):
    ew=close[hold[etf]].pct_change(fill_method=None).mean(axis=1)
    PROXY_START[etf]=splice(etf,ew)
print('proxy starts',PROXY_START)
json.dump({k:str(v) for k,v in PROXY_START.items()},open('proxy_start.json','w'))
print('SPY universe',len(hold['SPY']),'missing',[t for t in SP if t not in close.columns])
vix=pd.Series({x['date']:float(x['price']) for x in json.load(open('vix_full.json'))}).sort_index()
vl=json.load(open('vix_long.json'))
vix=pd.concat([pd.Series({x['date']:x['price'] for x in vl}),vix]).groupby(level=0).last().sort_index()
vix=pd.concat([IDX['VIX'],vix]).groupby(level=0).last().sort_index()
vix=vix.reindex(close.index).ffill()
# VXN (Cboe Nasdaq-100 volatility, daily from Sep 2009) replaces the VIX on the QQQ tab; before VXN starts, QQQ uses the VIX.
vxn=pd.read_csv('vxn.csv'); vxn.index=pd.to_datetime(vxn['DATE']).dt.strftime('%Y-%m-%d'); vxn=vxn['CLOSE'].astype(float).sort_index()
vxn=vxn.reindex(close.index).ffill()
lin=lambda x,lo,hi: np.clip((x-lo)/(hi-lo)*100,0,100)
def rsi(p,n=14):
    d=p.diff();u=d.clip(lower=0);l=-d.clip(upper=0)
    au=u.ewm(alpha=1/n,adjust=False).mean();al=l.ewm(alpha=1/n,adjust=False).mean()
    return 100-100/(1+au/al)
spy=close['SPY']
rsp_spy=close['RSP']/spy; iwm_spy=close['IWM']/spy
out={}
for v,H in hold.items():
    P=close[v]; h=close[H]; hv=vol.reindex(columns=H)
    ma50=P.rolling(50).mean(); ma200=P.rolling(200).mean()
    ind={}
    # TREND
    ind['T_p50']=( (P/ma50-1)*100, lin(P/ma50-1,-.10,.10))
    ind['T_p200']=((P/ma200-1)*100, lin(P/ma200-1,-.15,.15))
    s50=ma50/ma50.shift(20)-1
    ind['T_slope']=(s50*100, lin(s50,-.05,.05))
    x=ma50/ma200-1; ind['T_cross']=(x*100, lin(x,-.10,.10))
    lo=P.rolling(63).min(); hi=P.rolling(63).max(); x=(P-lo)/(hi-lo)*100
    ind['T_range']=(x, x)
    if v!='SPY':
        r=(P/spy); x=r/r.shift(50)-1; ind['T_rs']=(x*100, lin(x,-.10,.10))
    # BREADTH
    for n,k in ((20,'B_20'),(50,'B_50'),(200,'B_200')):
        ma=h.rolling(n).mean(); valid=ma.notna()&h.notna()
        x=((h>ma)&valid).sum(1)/valid.sum(1)*100; ind[k]=(x,x)
    ch=h.diff(); A=(ch>0).sum(1); Dn=(ch<0).sum(1)
    net=(A-Dn).rolling(20).sum()/(A+Dn).rolling(20).sum()
    ind['B_ad']=(net*100, lin(net,-.5,.5))
    hi252=h.rolling(252,min_periods=60).max(); lo252=h.rolling(252,min_periods=60).min()
    nh=(h>=hi252).astype(int).rolling(10).max().sum(1); nl=(h<=lo252).astype(int).rolling(10).max().sum(1)
    x=np.where(nh+nl>0, nh/(nh+nl).replace(0,np.nan)*100, 50); x=pd.Series(x,index=h.index).fillna(50)
    ind['B_hl']=(pd.Series(list(zip(nh,nl)),index=h.index), x)
    ew=(h/h.shift(50)-1).mean(1); x=ew-(P/P.shift(50)-1)
    ind['B_ew']=(x*100, lin(x,-.10,.10))
    x=rsp_spy/rsp_spy.shift(50)-1; ind['B_rsp']=(x*100, lin(x,-.05,.05))
    x=iwm_spy/iwm_spy.shift(50)-1; ind['B_iwm']=(x*100, lin(x,-.10,.10))
    ma50h=h.rolling(50).mean(); valid=ma50h.notna()&ma50h.shift(10).notna()
    x=((ma50h>ma50h.shift(10))&valid).sum(1)/valid.sum(1)*100; ind['B_rise']=(x,x)
    # MOMENTUM
    x=rsi(P); ind['M_rsi']=(x,x)
    e12=P.ewm(span=12,adjust=False).mean(); e26=P.ewm(span=26,adjust=False).mean(); m=e12-e26; sig=m.ewm(span=9,adjust=False).mean()
    hist=(m-sig)/P; ind['M_macd']=(hist*100, lin(hist,-.015,.015))
    x=P/P.shift(20)-1; ind['M_roc']=(x*100, lin(x,-.10,.10))
    rana=(A-Dn)/(A+Dn).replace(0,np.nan)*1000
    osc=rana.ewm(alpha=.1,adjust=False).mean()-rana.ewm(alpha=.05,adjust=False).mean()
    ind['M_mco']=(osc, lin(osc,-100,100))
    summ=osc.cumsum(); x=summ-summ.shift(10); ind['M_msi']=(x, lin(x,-500,500))
    upv=(hv*(ch>0)).sum(1); totv=(hv*(ch!=0)).sum(1)
    x=upv.rolling(5).sum()/totv.rolling(5).sum()*100; ind['M_upv']=(x, lin(x,16.41,77.88))
    x=A.rolling(5).sum()/(A+Dn).rolling(5).sum()*100; ind['M_wadt']=(x, lin(x,19.05,73.66))
    x=(P/P.shift(5)-1)*100; ind['M_wspt']=(x, lin(x,-13.85,10.05))
    z=(A/(A+Dn)).ewm(span=10,adjust=False).mean(); ind['M_zbt']=(z*100, lin(z,.40,.615))
    x=vix/vix.rolling(20).mean()
    if v=='QQQ':
        # VXN level: 35+ -> 0, 15 -> 100 (the VXN values at the same percentiles as the VIX's 30 and 12, 2009-2026)
        xn=vxn/vxn.rolling(20).mean(); has=xn.notna()
        ind['M_vxn']=(vxn.where(vxn.notna(),vix), lin(-vxn,-35,-15).where(vxn.notna(),lin(-vix,-30,-12)))
        ind['M_vxnt']=(((xn-1)*100).where(has,(x-1)*100), lin(-xn,-1.3,-0.8).where(has,lin(-x,-1.3,-0.8)))
    else:
        ind['M_vix']=(vix, lin(-vix,-30,-12))
        ind['M_vixt']=((x-1)*100, lin(-x,-1.3,-0.8))
    out[v]=ind
json.dump({'ok':1},open('work/ok.json','w'))
import pickle; pickle.dump((out,close.index,close[['SPY','RSP','SOXX','QQQ','DIA']]),open('work/dash.pkl','wb'))
for v,ind in out.items():
    print(v,{k:round(float(s.iloc[-1]),0) for k,(r,s) in ind.items()})
