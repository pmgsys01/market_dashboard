import pickle,json,numpy as np,pandas as pd,warnings;warnings.filterwarnings('ignore')
out,idx,px=pickle.load(open('work/dash.pkl','rb'))
META={
'T_p50':('Trend','Price vs 50-day MA','{:+.1f}%','−10% → 0, +10% → 100'),
'T_p200':('Trend','Price vs 200-day MA','{:+.1f}%','−15% → 0, +15% → 100'),
'T_slope':('Trend','50-day MA slope (20d change)','{:+.1f}%','−5% → 0, +5% → 100'),
'T_cross':('Trend','50-day vs 200-day MA','{:+.1f}%','−10% → 0, +10% → 100'),
'T_range':('Trend','Position in 3-month range','{:.0f}%','Bottom of range → 0, top → 100'),
'T_rs':('Trend','Relative strength vs SPY (50d)','{:+.1f}%','−10% → 0, +10% → 100'),
'B_20':('Breadth','% of holdings above 20-day MA','{:.0f}%','Direct %'),
'B_50':('Breadth','% of holdings above 50-day MA','{:.0f}%','Direct %'),
'B_200':('Breadth','% of holdings above 200-day MA','{:.0f}%','Direct %'),
'B_ad':('Breadth','A/D line, 20-day net advances','{:+.0f}%','Net −50% → 0, +50% → 100'),
'B_hl':('Breadth','52-week new highs vs lows (10d)','{}','Share of highs among highs + lows'),
'B_ew':('Breadth','Equal-weight vs ETF (50d)','{:+.1f}%','−10% → 0, +10% → 100'),
'B_rise':('Breadth','% of holdings with rising 50-day MA','{:.0f}%','Direct % (stands in for Bullish % Index)'),
'B_rsp':('Breadth','RSP vs SPY, equal vs cap weight (50d)','{:+.1f}%','−5% → 0, +5% → 100 · market-wide'),
'B_iwm':('Breadth','IWM vs SPY, small vs large (50d)','{:+.1f}%','−10% → 0, +10% → 100 · market-wide'),
'M_rsi':('Momentum','RSI (14)','{:.0f}','Direct'),
'M_macd':('Momentum','MACD histogram (% of price)','{:+.2f}%','−1.5% → 0, +1.5% → 100'),
'M_roc':('Momentum','20-day rate of change','{:+.1f}%','−10% → 0, +10% → 100'),
'M_mco':('Momentum','McClellan Oscillator (holdings)','{:+.0f}','−100 → 0, +100 → 100'),
'M_msi':('Momentum','McClellan Summation, 10-day change','{:+.0f}','−500 → 0, +500 → 100'),
'M_wadt':('Momentum','Whaley advance thrust (5-day advances share)','{:.1f}%','19.05% (capitulation) → 0, 73.66% (thrust) → 100'),
'M_upv':('Momentum','Whaley up-volume thrust (5-day up-volume share)','{:.1f}%','16.41% (capitulation) → 0, 77.88% (thrust) → 100'),
'M_wspt':('Momentum','Whaley price thrust (5-day % change)','{:+.1f}%','−13.85% → 0, +10.05% → 100'),
'M_zbt':('Momentum','Zweig breadth thrust (10-day EMA of advances share)','{:.1f}%','40% → 0, 61.5% (thrust) → 100'),
'M_vix':('Momentum','VIX level','{:.1f}','30+ → 0, 12 → 100 · market-wide'),
'M_vixt':('Momentum','VIX vs its 20-day average','{:+.0f}%','+30% → 0, −20% → 100 · market-wide'),
'M_vxn':('Momentum','VXN level (Nasdaq-100 volatility)','{:.1f}','35+ → 0, 15 → 100 · VIX before Sep 2009'),
'M_vxnt':('Momentum','VXN vs its 20-day average','{:+.0f}%','+30% → 0, −20% → 100 · VIX before Sep 2009'),
}
LAUNCH=json.load(open('work/launch.json'))
rnd=lambda x: None if pd.isna(x) else round(float(x))
res={'asof':str(idx[-1]),'views':{}}
for v,ind in out.items():
    H=int((idx>=LAUNCH[v]['launch']).sum())   # each tab starts the day its ETF launched
    rows=[];sec={'Trend':[],'Breadth':[],'Momentum':[]}
    for k,(raw,sc) in ind.items():
        cat,label,fmt,rule=META[k]
        sc=pd.Series(sc,index=idx).astype(float)
        r=raw.iloc[-1]
        disp=None if not isinstance(r,tuple) and pd.isna(r) else f"{int(r[0])} highs / {int(r[1])} lows" if k=='B_hl' else fmt.format(float(r))
        rows.append(dict(id=k,section=cat,label=label,value=disp,score=rnd(sc.iloc[-1]),w1=rnd(sc.iloc[-6]),m1=rnd(sc.iloc[-22]),rule=rule))
        sec[cat].append(sc)
    hist={}
    for c,l in sec.items(): hist[c]=pd.concat(l,axis=1).mean(axis=1,skipna=False)   # every signal or no score
    hist['Thrust']=pd.concat([pd.Series(ind[k][1],index=idx).astype(float) for k in ('M_wadt','M_upv','M_wspt','M_zbt')],axis=1).mean(axis=1,skipna=False)
    hist['Overall']=pd.concat([hist['Trend'],hist['Breadth'],hist['Momentum']],axis=1).mean(axis=1,skipna=False)
    for k in ('Overall','Trend','Breadth','Momentum','Thrust'):
        s=hist[k]; mu=s.rolling(252,min_periods=200).mean(); sd=s.rolling(252,min_periods=200).std()
        hist['z'+k]=(s-mu)/sd
    res['views'][v]=dict(rows=rows,
        history={k:[(None if pd.isna(x) else round(float(x),1)) for x in s.iloc[-H:]] for k,s in hist.items()},price=[round(float(x),2) for x in px[v].iloc[-H:]],
        dates=[str(d) for d in idx[-H:]])
json.dump(res,open('out/dashboard_data90.json','w'))
for v,d in res['views'].items():
    print(v,{k:(s[-1],s[-6],s[-22]) for k,s in d['history'].items()})
