import json,glob,bisect
ff={x['date'][:7]:x['value'] for x in json.load(open('macro/ff.json'))}
g={}
for f in sorted(glob.glob('macro/gold_*.json')):
    for r in json.load(open(f)): g[r['date']]=r['price']
gk=sorted(g); fk=sorted(ff)
h=json.load(open('out/history.json'))
for r in h['rows']:
    d=r['date']
    i=bisect.bisect_right(gk,d)-1; r['gold']=g[gk[i]] if i>=0 else None
    m=d[:7]
    if m in ff: r['ff']=ff[m]
    else:
        j=bisect.bisect_right(fk,m)-1; r['ff']=ff[fk[j]] if j>=0 else None
m=h['meta']
note=" Fed funds: monthly average effective federal funds rate (FMP economics, federalFunds), each month's value applied to every day of that month; the latest month carries forward until the next release. Gold: COMEX gold futures daily settle (FMP GCUSD), carried forward over market holidays."
for e in m:
    if e.get('label','').lower().startswith('input') and 'Fed funds' not in e['value']: e['value']+=note
json.dump(h,open('out/history.json','w'),separators=(',',':'))
x=[r for r in h['rows'] if r['view']=='SPY'];print(x[0]['date'],x[0]['ff'],x[0]['gold'],x[-1]['date'],x[-1]['ff'],x[-1]['gold'])
print([e.get('label') for e in m])
