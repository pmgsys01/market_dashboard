import json,csv,os
# Put/call: Cboe equity-option put/call (daily put volume / call volume), 5-day average, Nov 2006 - Oct 2019 (Cboe's free archive);
# CNN Fear & Greed "put and call options" component (already a 5-day average) for the last ~12 months.
pc={}
rows=[r for r in csv.reader(open('macro/cboe_equity_pc_clean.csv')) if r and r[0][:2] in('19','20')]
rows.sort()
vals=[(r[0],float(r[2])/float(r[1])) for r in rows if float(r[1])>0]
for i in range(4,len(vals)):
    pc[vals[i][0]]=(round(sum(v for _,v in vals[i-4:i+1])/5,3),'Cboe')
cnn=[r for r in csv.reader(open('macro/cnn_pc_clean.csv')) if r and r[0][:2]=='20']
for d,v in cnn: pc[d]=(round(float(v),3),'CNN')
h=json.load(open('out/history.json'))
for r in h['rows']:
    x=pc.get(r['date']); r['pcr']=x[0] if x else None; r['pcrS']=x[1] if x else None
m=h['meta']
note=" Sentiment: put/call ratio is the 5-day average of Cboe equity-option put volume / call volume from Cboe's free archive (Nov 2006 - Oct 2019), and CNN Fear & Greed's put/call component (also a 5-day average) for the last 12 months; nothing in between. NAAIM Exposure Index as described above."
for e in m:
    if e.get('label','').lower().startswith('input') and 'Sentiment: put/call' not in e['value']: e['value']+=note
json.dump(h,open('out/history.json','w'),separators=(',',':'))
x=[r for r in h['rows'] if r['view']=='SPY' and r.get('pcr') is not None]
print(len(x),x[0]['date'],x[0]['pcr'],x[-1]['date'],x[-1]['pcr'],x[-1]['pcrS'])
import statistics as st
c=[r['pcr'] for r in x if r['pcrS']=='Cboe'];n=[r['pcr'] for r in x if r['pcrS']=='CNN']
print('cboe median',st.median(c),'range',min(c),max(c),'| cnn median',st.median(n) if n else None, min(n) if n else None, max(n) if n else None)
