import json,csv,os
# Put/call: Cboe equity-option put/call (daily put volume / call volume), 5-day average, Nov 2006 on:
# Cboe's free archive to Oct 2019, then Cboe's daily market statistics pages (same series, fetched by update.py).
pc={}
rows=[r for r in csv.reader(open('macro/cboe_equity_pc_clean.csv')) if r and r[0][:2] in('19','20')]
rows.sort()
vals=[(r[0],float(r[2])/float(r[1])) for r in rows if float(r[1])>0]
for i in range(4,len(vals)):
    pc[vals[i][0]]=(round(sum(v for _,v in vals[i-4:i+1])/5,3),'Cboe')
h=json.load(open('out/history.json'))
for r in h['rows']:
    x=pc.get(r['date']); r['pcr']=x[0] if x else None; r['pcrS']=x[1] if x else None
m=h['meta']
note=" Sentiment: put/call ratio is the 5-day average of Cboe equity-option put volume / call volume, Nov 2006 on (Cboe's free archive to Oct 2019, its daily market statistics pages after). NAAIM Exposure Index as described above."
for e in m:
    if e.get('label','').lower().startswith('input') and 'Sentiment: put/call' not in e['value']: e['value']+=note
json.dump(h,open('out/history.json','w'),separators=(',',':'))
x=[r for r in h['rows'] if r['view']=='SPY' and r.get('pcr') is not None]
print(len(x),x[0]['date'],x[0]['pcr'],x[-1]['date'],x[-1]['pcr'],x[-1]['pcrS'])
import statistics as st
c=[r['pcr'] for r in x]
print('median',st.median(c),'range',min(c),max(c))
