import json,bisect
import store
ff=store.read('monthly','fed_funds')
g=store.read_daily('gold')
gk=sorted(g); fk=sorted(ff)
bt=store.read_daily('btc'); btk=sorted(bt)
dx=store.read_daily('dxy'); dxk=sorted(dx)
EN={k:store.read_daily(k) for k in ('wti','brent','natgas')}; ENK={k:sorted(v) for k,v in EN.items()}
# uranium: IMF monthly average, applied from its release date (mid next month)
UR=sorted((r,k,v) for k,(v,r) in store.read('monthly','uranium',released=True).items()); URK=[e[0] for e in UR]
h=json.load(open('out/history.json'))
for r in h['rows']:
    d=r['date']
    i=bisect.bisect_right(gk,d)-1; r['gold']=g[gk[i]] if i>=0 else None
    i=bisect.bisect_right(btk,d)-1; r['btc']=bt[btk[i]] if i>=0 else None
    i=bisect.bisect_right(dxk,d)-1; r['dxy']=dx[dxk[i]] if i>=0 else None
    for k in EN:
        i=bisect.bisect_right(ENK[k],d)-1; r[k]=EN[k][ENK[k][i]] if i>=0 else None
    i=bisect.bisect_right(URK,d)-1; r['urn']=UR[i][2] if i>=0 else None; r['urnM']=UR[i][1] if i>=0 else None
    m=d[:7]
    if m in ff: r['ff']=ff[m]
    else:
        j=bisect.bisect_right(fk,m)-1; r['ff']=ff[fk[j]] if j>=0 else None
m=h['meta']
note=" Fed funds: monthly average effective federal funds rate (FMP economics, federalFunds), each month's value applied to every day of that month; the latest month carries forward until the next release. Gold: COMEX gold futures daily settle (FMP GCUSD), carried forward over market holidays."
note2=" Bitcoin: FMP BTCUSD daily close (00:00 UTC), from 2010-07-17 when Mt. Gox opened; each trading day shows the latest close on or before it. US dollar index: the ICE DXY formula (50.14348112 x EURUSD^-0.576 x USDJPY^0.136 x GBPUSD^-0.119 x USDCAD^0.091 x USDSEK^0.042 x USDCHF^0.036) applied to FMP's daily exchange rates (FMP Starter can't serve DXY itself), from 1999-01-04 when the euro began; carried forward over holidays."
note3=" Energy: WTI crude at Cushing (EIA daily spot via FRED DCOILWTICO, 1986 on) and Henry Hub natural gas (EIA daily spot via FRED DHHNGSP, 1997 on), because FMP Starter can't serve their futures; ICE Brent crude futures (FMP BZUSD, 2006-05-25 on). Each trading day shows the latest price on or before it. Uranium: IMF monthly average spot price in $ per pound U3O8 (FRED PURANUSDM, 1992 on), applied from the 15th of the next month."
for e in m:
    if e.get('label','').lower().startswith('input'):
        if 'Fed funds' not in e['value']: e['value']+=note
        if 'Bitcoin:' not in e['value']: e['value']+=note2
        if 'Energy:' not in e['value']: e['value']+=note3
json.dump(h,open('out/history.json','w'),separators=(',',':'))
x=[r for r in h['rows'] if r['view']=='SPY'];print(x[0]['date'],x[0]['ff'],x[0]['gold'],x[-1]['date'],x[-1]['ff'],x[-1]['gold'],x[-1]['btc'],x[-1]['dxy'],x[-1]['wti'],x[-1]['brent'],x[-1]['natgas'],x[-1]['urn'],x[-1]['urnM'])
print([e.get('label') for e in m])
