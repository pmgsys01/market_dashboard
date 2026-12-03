import json,bisect,datetime as dt,csv,os
D=lambda s: dt.date.fromisoformat(s)
# FINRA margin debt (FINRA margin-statistics.xlsx via thetrading.tools CSV; recent months checked against finra.org)
md={}
for l in open('macro/margin_raw.txt'):
    k,v=l.split(); md[k]=float(v)
ev=[]
for k,v in md.items():
    y,m=map(int,k.split('-')); p=f'{y-1}-{m:02d}'
    if p in md:
        ny,nm=(y+1,1) if m==12 else (y,m+1)
        ev.append((f'{ny:04d}-{nm:02d}-20',k,round(100*(v/md[p]-1),1),round(v/1000)))
ev.sort(); MK=[e[0] for e in ev]
# CFTC TFF E-mini S&P 500: leveraged funds net (long - short) as % of open interest; report as of Tuesday, released Friday
cf=[]
if os.path.exists('macro/cftc_es_clean.csv'):
    for r in csv.reader(open('macro/cftc_es_clean.csv')):
        try: d,oi,ll,ls=r[0],float(r[1]),float(r[2]),float(r[3])
        except: continue
        cf.append(((D(d)+dt.timedelta(3)).isoformat(),d,round(100*(ll-ls)/oi,1)))
cf.sort(); CK=[e[0] for e in cf]
# NAAIM Exposure Index (public table, 3-month delay); survey closes Wednesday, published Thursday
na=[]
for l in open('macro/naaim_raw.txt'):
    d,v=l.split(); mo,da,yr=d.split('/'); iso=f'{yr}-{mo}-{da}'
    na.append(((D(iso)+dt.timedelta(1)).isoformat(),iso,float(v)))
na.sort(); NK=[e[0] for e in na]
h=json.load(open('out/history.json'))
for r in h['rows']:
    d=r['date']
    i=bisect.bisect_right(MK,d)-1
    r['mdY']=ev[i][2] if i>=0 else None; r['mdB']=ev[i][3] if i>=0 else None; r['mdM']=ev[i][1] if i>=0 else None
    j=bisect.bisect_right(CK,d)-1
    r['lev']=cf[j][2] if j>=0 and (D(d)-D(cf[j][1])).days<=21 else None; r['levD']=cf[j][1] if r['lev'] is not None else None
    k=bisect.bisect_right(NK,d)-1
    r['naaim']=na[k][2] if k>=0 and (D(d)-D(na[k][1])).days<=14 else None
m=h['meta']
note=" Positioning: FINRA margin debt (debit balances in customers' securities margin accounts), shown as % change from a year earlier, applied from the 20th of the following month (FINRA publishes in the third week); full history read from the FINRA margin-statistics.xlsx file as republished by thetrading.tools, with recent months checked against finra.org. CFTC Traders in Financial Futures report for E-mini S&P 500 futures: leveraged funds (mostly hedge funds) long minus short as % of open interest, applied from the Friday release after each Tuesday report. NAAIM Exposure Index from the free public table, which starts Feb 2024 and runs about three months behind; full history needs a NAAIM subscription."
for e in m:
    if e.get('label','').lower().startswith('input') and 'Positioning:' not in e['value']: e['value']+=note
json.dump(h,open('out/history.json','w'),separators=(',',':'))
x=[r for r in h['rows'] if r['view']=='SPY']
for d in ['2000-04-03','2008-12-01','2022-10-14','2025-04-10','2026-12-02']:
    r=next(r for r in x if r['date']>=d);print(r['date'],{k:r.get(k) for k in ['mdY','mdB','mdM','lev','levD','naaim']})
