import json,glob,os,pickle,numpy as np,pandas as pd,warnings;warnings.filterwarnings('ignore')
out,idx,px=pickle.load(open('work/dash.pkl','rb'))
H=int((idx>='1991-01-02').sum()); cal=pd.DatetimeIndex(pd.to_datetime([str(d)[:10] for d in idx]))
import store
CFG=store.config(); MIN=CFG['holdings_min_coverage']
LAUNCH=json.load(open('work/launch.json'))
dual={'GOOG','NWS','FOX'}  # second share class: company totals already counted under GOOGL/NWSA/FOXA
def membership(etf):
    """{FMP symbol: bool array over cal}: the days each stock was in the ETF's index. Members FMP has no prices
    for get a key of their own ('-ticker') so they count as members without data."""
    M={}
    for tkr,added,removed,sym in store.etf_members(etf):
        if sym in dual: continue
        sym=sym or '-'+tkr
        on=np.asarray((cal>=added)&((cal<removed) if removed else True))
        M[sym]=M[sym]|on if sym in M else on
    return M
ETF=['SPY','RSP','QQQ','DIA','SOXX']
MEM={v:membership(v) for v in ETF}
cpi=pd.Series({pd.Timestamp(k+'-01'):v for k,v in store.read('monthly','cpi').items()}).sort_index()
t10=pd.Series({pd.Timestamp(k):v for k,v in store.read_daily('ust10y').items()}).sort_index().astype(float)
t10=t10.reindex(t10.index.union(cal)).interpolate(method='time').reindex(cal).ffill()
cpi_d=cpi.reindex(cal,method='ffill')   # CPI known by month start (ignores ~2-week release lag)
names=sorted(set().union(*MEM.values()))
INC=store.read_income()
PXU=store.prices('close_unadj')
ADJ=store.prices('close')
M={};NI={};RV={};E10={};skipped={}
for t in names:
    if t not in INC or t not in PXU.columns: skipped[t]='missing'; continue
    q=INC[t]; p=[{'date':d,'price':v} for d,v in PXU[t].dropna().items()]
    if not q or not p: skipped[t]='empty'; continue
    if any(x.get('reportedCurrency') not in (None,'USD') for x in q[:4]): skipped[t]='non-USD'; continue
    qq={}
    for x in sorted(q,key=lambda x:(x['date'],1 if x.get('filingDate') else 0)): qq[x['date']]=x
    q=sorted(qq.values(),key=lambda x:x['date'])
    qd=pd.DataFrame({'end':pd.to_datetime([x['date'] for x in q]),
                     'known':pd.to_datetime([x.get('filingDate') or x.get('acceptedDate','')[:10] or x['date'] for x in q],errors='coerce'),
                     'ni':[x.get('netIncome') for x in q],'rev':[x.get('revenue') for x in q],'sh':[x.get('weightedAverageShsOutDil') or x.get('weightedAverageShsOut') for x in q]})
    qd['known']=qd['known'].fillna(qd['end']+pd.Timedelta(days=45))
    qd=qd.dropna(subset=['ni','rev']).reset_index(drop=True)
    if len(qd)<4: skipped[t]='few quarters'; continue
    # real quarterly earnings in end-of-quarter dollars
    qd['cpi']=cpi.reindex(qd['end'],method='ffill').values
    ttm_ni=qd.ni.rolling(4).sum(); ttm_rv=qd.rev.rolling(4).sum()
    gap=(qd.end-qd.end.shift(3)).dt.days  # 4 consecutive quarters within ~13 months
    ok=gap<=400
    ttm_ni[~ok]=np.nan; ttm_rv[~ok]=np.nan
    # 10y real earnings sum expressed per unit of CPI (divide by cpi; multiply by cpi(t) later)
    rq=qd.ni/qd.cpi
    n10=qd.end.rolling(40,min_periods=32).count() if False else None
    s10=rq.rolling(40,min_periods=32).sum(); c10=rq.rolling(40,min_periods=32).count()
    span=(qd.end-qd.end.shift(31)).days if False else (qd.end-qd.end.shift(31)).dt.days
    e10=(s10/c10*4).where(span<=3000)   # average annual real earnings (per CPI unit)
    # map to calendar by known date
    kd=qd.known.values
    pos=np.searchsorted(kd,cal.values,side='right')-1
    valid=pos>=0
    def tocal(s):
        a=np.full(len(cal),np.nan); a[valid]=s.values[pos[valid]]; return a
    sh=tocal(qd.sh.astype(float)); ni=tocal(ttm_ni); rv=tocal(ttm_rv); e=tocal(e10)
    # stale fundamentals (no filing in 15 months) -> drop
    lastk=np.full(len(cal),np.datetime64('NaT'),dtype='datetime64[ns]'); lastk[valid]=kd[pos[valid]]
    fresh=(cal.values-lastk)<=np.timedelta64(460,'D')
    pm={x['date']:x['price'] for x in p}
    if t in ADJ.columns and pm:
        adj=ADJ[t].dropna().to_dict()
        ld=max(pm)
        if ld in adj:
            for dd in sorted(k for k in adj if k>ld): pm[dd]=pm[ld]*adj[dd]/adj[ld]
    pr=pd.Series({pd.Timestamp(k):v for k,v in pm.items()}).sort_index().reindex(cal)
    pr=pr.where(pr.ffill(limit=5).notna()).ffill(limit=5).values
    mc=pr*sh
    good=fresh&np.isfinite(mc)&(mc>0)
    M[t]=np.where(good,mc,np.nan); NI[t]=np.where(good,ni,np.nan); RV[t]=np.where(good,rv,np.nan); E10[t]=np.where(good,e*cpi_d.values,np.nan)
print('usable',len(M),'skipped',len(skipped),{k:v for k,v in skipped.items()})
nonusd={t for t,r in skipped.items() if r=='non-USD'}   # left out by design, not counted as missing
res={}; VSTART={}
for v in ETF:
    ts=[t for t in MEM[v] if t in M]
    on=lambda D: np.vstack([np.where(MEM[v][t],D[t],np.nan) for t in ts])   # a stock counts only while a member
    m=on(M); ni=on(NI); rv=on(RV); e=on(E10)
    active=np.vstack([MEM[v][t] for t in MEM[v] if t not in nonusd]).sum(0)
    okp=np.isfinite(m)&np.isfinite(ni); oks=np.isfinite(m)&np.isfinite(rv); okc=np.isfinite(m)&np.isfinite(e)
    if v=='RSP':
        pe=1/np.nanmean(np.where(okp,ni/m,np.nan),0); ps=1/np.nanmean(np.where(oks,rv/m,np.nan),0); cape=1/np.nanmean(np.where(okc,e/m,np.nan),0)
    else:
        pe=np.nansum(np.where(okp,m,0),0)/np.nansum(np.where(okp,ni,0),0)
        ps=np.nansum(np.where(oks,m,0),0)/np.nansum(np.where(oks,rv,0),0)
        cape=np.nansum(np.where(okc,m,0),0)/np.nansum(np.where(okc,e,0),0)
    cnt=okp.sum(0); ccnt=okc.sum(0)
    # valuation starts on the first day from which at least MIN of the day's members have usable statements
    # and prices (and never before the ETF's launch); CAPE needs 8+ years of statements, so it also needs MIN
    vcov=cnt/np.maximum(active,1)
    i0=store.coverage_start(vcov<MIN,CFG['coverage_dip_days'])
    live=(np.arange(len(cal))>=i0 if i0 is not None else np.zeros(len(cal),bool))&np.asarray(cal>=LAUNCH[v]['launch'])
    clive=live&(ccnt/np.maximum(active,1)>=MIN)
    VSTART[v]=str(cal[live][0])[:10] if live.any() else None
    pe=np.where(live&(pe>0)&(pe<1000),pe,np.nan)
    ps=np.where(live,ps,np.nan)
    cape=np.where(clive&(cape>0)&(cape<1000),cape,np.nan)
    gap=np.where(np.isfinite(pe),100/pe-t10.values,np.nan)
    df=pd.DataFrame({'pe':pe,'cape':cape,'ps':ps,'eyGap':gap,'valN':cnt,'capeN':ccnt},index=cal)
    for k in ('pe','cape','ps','eyGap'):
        s=df[k]; df['z_'+k]=(s-s.expanding(1260).mean())/s.expanding(1260).std()
    res[v]=df
    print(v,'valuation from',VSTART[v],'coverage today %.3f'%vcov[-1],'members today',int(active[-1]))
    last=df.iloc[-1]; print(v,len(ts),{k:(round(float(last[k]),2) if pd.notna(last[k]) else None) for k in df.columns})
pickle.dump(res,open('work/valuation.pkl','wb')); json.dump(VSTART,open('work/valuation_start.json','w'))
