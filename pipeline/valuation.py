import json,glob,os,pickle,numpy as np,pandas as pd,warnings;warnings.filterwarnings('ignore')
out,idx,px=pickle.load(open('work/dash.pkl','rb'))
H=int((idx>='1991-01-02').sum()); cal=pd.DatetimeIndex(pd.to_datetime([str(d)[:10] for d in idx]))
L=json.load(open('lists.json')); SP=json.load(open('sp500.json'))
soxx='AMD AVGO NVDA MU INTC TXN ADI QCOM NXPI MPWR KLAC AMAT LRCX MRVL TSM TER MCHP ALAB ON ASML ENTG CRDO MTSI TSEM ASX UMC STM ARM'.split()
stale={'MMC','BK','DAY','PSKY','CTRA','KVUE','AVB','EQR','HOLX','EA','WBD'}
dual={'GOOG','NWS','FOX'}  # second share class: company totals already counted under GOOGL/NWSA/FOXA
stale|=dual
hold={'SPY':[t for t in SP if t not in stale],'QQQ':[t for t in L['qqq'] if t not in stale],'DIA':L['dia'],'SOXX':soxx}
hold['RSP']=hold['SPY']
cpi=pd.Series({pd.Timestamp(x['date']):float(x['value']) for x in json.load(open('fund/cpi.json'))}).sort_index()
t10=pd.Series({pd.Timestamp(x['date']):x['year10'] for x in json.load(open('fund/t10.json')) if x.get('year10') is not None}).sort_index().astype(float)
t10=t10.reindex(t10.index.union(cal)).interpolate(method='time').reindex(cal).ffill()
cpi_d=cpi.reindex(cal,method='ffill')   # CPI known by month start (ignores ~2-week release lag)
names=sorted(set(sum(hold.values(),[])))
import gzip
INC=json.load(gzip.open('store/income_quarterly.json.gz','rt'))
PXU=pd.read_csv('store/px_unadj.csv.gz',index_col=0)
ADJ=pd.read_csv('store/close.csv.gz',index_col=0)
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
res={}
for v,hl in hold.items():
    ts=[t for t in hl if t in M]
    m=np.vstack([M[t] for t in ts]); ni=np.vstack([NI[t] for t in ts]); rv=np.vstack([RV[t] for t in ts]); e=np.vstack([E10[t] for t in ts])
    okp=np.isfinite(m)&np.isfinite(ni); oks=np.isfinite(m)&np.isfinite(rv); okc=np.isfinite(m)&np.isfinite(e)
    if v=='RSP':
        pe=1/np.nanmean(np.where(okp,ni/m,np.nan),0); ps=1/np.nanmean(np.where(oks,rv/m,np.nan),0); cape=1/np.nanmean(np.where(okc,e/m,np.nan),0)
    else:
        pe=np.nansum(np.where(okp,m,0),0)/np.nansum(np.where(okp,ni,0),0)
        ps=np.nansum(np.where(oks,m,0),0)/np.nansum(np.where(oks,rv,0),0)
        cape=np.nansum(np.where(okc,m,0),0)/np.nansum(np.where(okc,e,0),0)
    cnt=okp.sum(0); ccnt=okc.sum(0)
    pe=np.where((cnt>=max(5,0.3*len(ts)))&(pe>0)&(pe<1000),pe,np.nan)
    ps=np.where(oks.sum(0)>=max(5,0.3*len(ts)),ps,np.nan)
    cape=np.where((ccnt>=max(5,0.3*len(ts)))&(cape>0)&(cape<1000),cape,np.nan)
    gap=np.where(np.isfinite(pe),100/pe-t10.values,np.nan)
    df=pd.DataFrame({'pe':pe,'cape':cape,'ps':ps,'eyGap':gap,'valN':cnt,'capeN':ccnt},index=cal)
    for k in ('pe','cape','ps','eyGap'):
        s=df[k]; df['z_'+k]=(s-s.expanding(1260).mean())/s.expanding(1260).std()
    res[v]=df
    last=df.iloc[-1]; print(v,len(ts),{k:(round(float(last[k]),2) if pd.notna(last[k]) else None) for k in df.columns})
pickle.dump(res,open('work/valuation.pkl','wb'))
