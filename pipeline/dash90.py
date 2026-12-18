import json
import pandas as pd, numpy as np
import store
# No data before an ETF launched: its own-price signals start at launch. Holdings signals (breadth, McClellan,
# advance/decline thrusts, up-volume) use each day's index members (data/reference/members) and start on the
# first day from which FMP prices at least config.json holdings_min_coverage of that day's members.
CFG=store.config(); MIN=CFG['holdings_min_coverage']
C=store.prices('close')   # dividend-adjusted
V=store.prices('volume').reindex(index=C.index,columns=C.columns)
sk=json.load(open('reference/skcb.json'))
for s in sk:   # holdings FMP doesn't carry: prices from reference/skcb.json
    x=pd.Series(dict(sk[s]))
    C[s]=C[s].combine_first(x) if s in C.columns else x
C=C.sort_index(); C=C[C.index>='1989-01-01']; V=V.reindex(index=C.index,columns=C.columns)
GSPC=pd.Series(store.read_daily('idx_gspc'))   # trading calendar before SPY's launch (for members' lookbacks)
cal=sorted(set(GSPC.index[GSPC.index>='1989-01-01'])|set(C['SPY'].dropna().index))
close=C.reindex(cal); vol=V.reindex(cal)
zero=[c for c in close.columns if (close[c]<=0).any()]
close=close.where(close>0)   # a few delisted stocks carry 0 closes in FMP's data: treat as missing
print('tickers with nonpositive closes (dropped those days):',zero)
print('last date',close.index[-1])
ETF=['SPY','RSP','SOXX','QQQ','DIA']
LAUNCH={v:close[v].first_valid_index() for v in ETF+['IWM']}
dates=pd.Index(close.index)
def membership(etf):
    """(member mask date x symbol, members per day, priced members per day) from the dated membership file."""
    M={}; n=pd.Series(0,index=dates); npx=pd.Series(0,index=dates)
    have=close.ffill(limit=5).notna()
    for tkr,added,removed,sym in store.etf_members(etf):
        if sym is None and tkr in sk: sym=tkr
        on=(dates>=added)&((dates<removed) if removed else True)
        on=pd.Series(on,index=dates)
        n+=on
        if sym is not None and sym in close.columns:
            M[sym]=(M[sym]|on) if sym in M else on
            npx+=on&have[sym]
    return pd.DataFrame(M),n,npx
MEM={}; HSTART={}; COV={}
for v in ETF:
    M,n,npx=membership(v)
    cov=(npx/n.replace(0,np.nan)).fillna(0)
    i0=store.coverage_start((cov<MIN).values,CFG['coverage_dip_days'])   # see store.coverage_start
    start=None if i0 is None else dates[i0]
    MEM[v]=M; COV[v]=cov
    HSTART[v]=max(start,LAUNCH[v]) if start is not None else None
    print(v,'launch',LAUNCH[v],'holdings from',HSTART[v],'members today',int(n.iloc[-1]),'coverage today %.3f'%cov.iloc[-1])
json.dump({v:{'launch':LAUNCH[v],'holdings':HSTART[v],'coverage':round(float(COV[v].iloc[-1]),4)} for v in ETF},
          open('work/launch.json','w'))
vix=pd.Series(store.read_daily('vix'))   # ^VIX from 1990 (FMP)
vix=vix.reindex(close.index).ffill()
# VXN (Cboe Nasdaq-100 volatility, daily from Sep 2009) replaces the VIX on the QQQ tab; before VXN starts, QQQ uses the VIX.
vxn=pd.Series(store.read_daily('vxn'))
vxn=vxn.reindex(close.index).ffill()
lin=lambda x,lo,hi: np.clip((x-lo)/(hi-lo)*100,0,100)
def rsi(p,n=14):
    d=p.diff();u=d.clip(lower=0);l=-d.clip(upper=0)
    au=u.ewm(alpha=1/n,adjust=False).mean();al=l.ewm(alpha=1/n,adjust=False).mean()
    return 100-100/(1+au/al)
spy=close['SPY']
rsp_spy=close['RSP']/spy; iwm_spy=close['IWM']/spy
HOLD_IND={'B_20','B_50','B_200','B_ad','B_hl','B_ew','B_rise','M_mco','M_msi','M_upv','M_wadt','M_zbt'}
out={}
for v in ETF:
    P=close[v]; Mk=MEM[v]; H=list(Mk.columns); h=close[H]; hv=vol[H]
    hs=HSTART[v]
    live=pd.Series(dates>=hs,index=dates) if hs is not None else pd.Series(False,index=dates)
    Mk=Mk.astype(bool).mul(live,axis=0).astype(bool)   # count members only from the holdings start
    on=lambda x: x.where(Mk)              # keep a per-stock reading only on days the stock is a member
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
        ma=h.rolling(n).mean(); valid=ma.notna()&h.notna()&Mk
        x=((h>ma)&valid).sum(axis=1)/valid.sum(axis=1)*100; ind[k]=(x,x)
    ch=h.diff()
    A=((ch>0)&Mk).sum(axis=1).where(live); Dn=((ch<0)&Mk).sum(axis=1).where(live)
    net=(A-Dn).rolling(20).sum()/(A+Dn).rolling(20).sum()
    ind['B_ad']=(net*100, lin(net,-.5,.5))
    hi252=h.rolling(252,min_periods=60).max(); lo252=h.rolling(252,min_periods=60).min()
    nh=on((h>=hi252).astype(int).rolling(10).max()).sum(axis=1); nl=on((h<=lo252).astype(int).rolling(10).max()).sum(axis=1)
    x=np.where(nh+nl>0, nh/(nh+nl).replace(0,np.nan)*100, 50); x=pd.Series(x,index=h.index).fillna(50)
    ind['B_hl']=(pd.Series(list(zip(nh,nl)),index=h.index), x)
    ew=on(h/h.shift(50)-1).mean(axis=1); x=ew-(P/P.shift(50)-1)
    ind['B_ew']=(x*100, lin(x,-.10,.10))
    x=rsp_spy/rsp_spy.shift(50)-1; ind['B_rsp']=(x*100, lin(x,-.05,.05))
    x=iwm_spy/iwm_spy.shift(50)-1; ind['B_iwm']=(x*100, lin(x,-.10,.10))
    ma50h=h.rolling(50).mean(); valid=ma50h.notna()&ma50h.shift(10).notna()&Mk
    x=((ma50h>ma50h.shift(10))&valid).sum(axis=1)/valid.sum(axis=1)*100; ind['B_rise']=(x,x)
    # MOMENTUM
    x=rsi(P); ind['M_rsi']=(x,x)
    e12=P.ewm(span=12,adjust=False).mean(); e26=P.ewm(span=26,adjust=False).mean(); m=e12-e26; sig=m.ewm(span=9,adjust=False).mean()
    hist=(m-sig)/P; ind['M_macd']=(hist*100, lin(hist,-.015,.015))
    x=P/P.shift(20)-1; ind['M_roc']=(x*100, lin(x,-.10,.10))
    rana=(A-Dn)/(A+Dn).replace(0,np.nan)*1000
    osc=rana.ewm(alpha=.1,adjust=False).mean()-rana.ewm(alpha=.05,adjust=False).mean()
    ind['M_mco']=(osc, lin(osc,-100,100))
    summ=osc.cumsum(); x=summ-summ.shift(10); ind['M_msi']=(x, lin(x,-500,500))
    upv=on(hv*(ch>0)).sum(axis=1).where(live); totv=on(hv*(ch!=0)).sum(axis=1).where(live)
    if store.live():   # a part day: keep today's up-volume share, weighted like an average full day
        day=totv.iloc[-5:-1].mean(); upv.iloc[-1]*=day/totv.iloc[-1]; totv.iloc[-1]=day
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
    for k,(raw,sc) in ind.items():   # nothing before launch; holdings signals only from the holdings start
        keep=(dates>=LAUNCH[v])&(live.values if k in HOLD_IND else True)
        if k in ('B_rsp',): keep&=dates>=LAUNCH['RSP']
        if k in ('B_iwm',): keep&=dates>=LAUNCH['IWM']
        keep=pd.Series(keep,index=dates)
        ind[k]=(raw.where(keep), pd.Series(sc,index=dates).where(keep))
    out[v]=ind
import pickle; pickle.dump((out,close.index,close[ETF]),open('work/dash.pkl','wb'))
for v,ind in out.items():
    print(v,{k:(None if pd.isna(s.iloc[-1]) else round(float(s.iloc[-1]))) for k,(r,s) in ind.items()})
