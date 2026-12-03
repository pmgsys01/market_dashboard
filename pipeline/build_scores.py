import json
d=json.load(open('out/dashboard_data90.json')); old=json.load(open('out/scores.json'))
rows=[{'view':v,'section':r['section'],'id':r['id'],'indicator':r['label'],'value':r['value'],'score':r['score'],'score_1w_ago':r['w1'],'score_1m_ago':r['m1'],'scale':r['rule']} for v,vd in d['views'].items() for r in vd['rows']]
for m in old['meta']:
    if m['label']=='As of': m['value']=d['asof']
json.dump({'rows':rows,'meta':old['meta']},open('out/scores.json','w')); print(len(rows),d['asof'],[m['label'] for m in old['meta']])
