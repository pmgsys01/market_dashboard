import json
import store
# Put/call: Cboe put volume / call volume, 5-day average, for equity, total, index and ETP options, Nov 2006 on:
# Cboe's free archive files to Oct 2019, then Cboe's daily market statistics pages (fetched by update.py).
import datetime as dt
def avg5(pre):
    """{date: 5-day average put/call} for one Cboe product; a window spanning a gap (days not yet filled) is skipped."""
    calls=store.read_daily(pre+'_calls'); puts=store.read_daily(pre+'_puts')
    vals=[(d,puts[d]/c) for d,c in sorted(calls.items()) if c>0 and d in puts]
    out={}
    for i in range(4,len(vals)):
        if (dt.date.fromisoformat(vals[i][0])-dt.date.fromisoformat(vals[i-4][0])).days<=10:
            out[vals[i][0]]=round(sum(v for _,v in vals[i-4:i+1])/5,3)
    return out
PC={'pcr':avg5('pc'),'pcrT':avg5('pc_tot'),'pcrI':avg5('pc_idx'),'pcrE':avg5('pc_etp')}
h=json.load(open('out/history.json'))
for r in h['rows']:
    for k,v in PC.items(): r[k]=v.get(r['date'])
    r['pcrS']='Cboe' if r['pcr'] is not None else None
m=h['meta']
note=" Sentiment: put/call ratios are 5-day averages of Cboe put volume / call volume for equity options, index options, exchange-traded products (ETFs) and all products together (total), Nov 2006 on (Cboe's free archive files to Oct 2019, its daily market statistics pages after). NAAIM Exposure Index as described above."
for e in m:
    if e.get('label','').lower().startswith('input'):
        e['value']=e['value'].replace(" Sentiment: put/call ratio is the 5-day average of Cboe equity-option put volume / call volume, Nov 2006 on (Cboe's free archive to Oct 2019, its daily market statistics pages after). NAAIM Exposure Index as described above.","")
        if 'Sentiment: put/call' not in e['value']: e['value']+=note
json.dump(h,open('out/history.json','w'),separators=(',',':'))
x=[r for r in h['rows'] if r['view']=='SPY' and r.get('pcr') is not None]
print(len(x),x[0]['date'],x[0]['pcr'],x[-1]['date'],x[-1]['pcr'],x[-1]['pcrS'])
import statistics as st
c=[r['pcr'] for r in x]
print('median',st.median(c),'range',min(c),max(c))
