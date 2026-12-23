"""Read-only validation of an unpacked ParkIO export. Optionally pass the original ZIP as the sole argument."""
from pathlib import Path
import csv,json,sys,datetime,hashlib,zipfile,io,re
from decimal import Decimal
from collections import defaultdict,Counter
csv.field_size_limit(5_000_000)
root=Path(__file__).resolve().parents[1]
tables={};log=[]
def record(obj,check,units,miss=0,detail=''):
 log.append([obj,check,units,miss,'PASS' if not miss else 'FAIL',detail])
for path in sorted(root.rglob('*.csv')):
 assert path.stem not in tables,path.name
 with path.open(encoding='utf-8',newline='') as f:
  rd=csv.DictReader(f,strict=True);a=list(rd);head=rd.fieldnames
  err=sum(None in row or None in row.values() for row in a)+int(len(set(head))!=len(head) or any(not re.fullmatch(r'[a-z][a-z0-9_]*',s) for s in head))
  record(path.name,'UTF-8, columns, row widths',len(a),err,str(len(head))+' fields')
  tables[path.stem]=a
def valid(t,v):
 if v=='':return True
 try:
  if t=='integer':int(v)
  if t=='decimal':
   if not Decimal(v).is_finite():return False
  if t=='date':datetime.date.fromisoformat(v)
  if t=='time':datetime.time.fromisoformat(v)
  if t=='timestamp':datetime.datetime.fromisoformat(v)
  if t=='boolean' and v not in ['TRUE','FALSE']:return False
  if t=='JSON':json.loads(v)
  return True
 except Exception:return False
dicts=defaultdict(dict)
for r in tables['data_dictionary']:dicts[r['table_file'][:-4]][r['column']]=r
for k,cols in dicts.items():
 d=tables[k];p,=[c for c,v in cols.items() if v['primary_key']=='TRUE'];vals=[r[p] for r in d]
 record(k,'Key '+p,len(d),len(d)-len(set(vals)-{''}))
 err=Counter(c for c,v in cols.items() for r in d if not valid(v['logical_type'],r[c]))
 record(k,'Typed import',len(d)*len(cols),sum(err.values())+int(set(d[0])!=set(cols)),str(dict(err)))
for r in tables['table_relationships']:
 k,c,u,z=[r[i] for i in ['child_table','child_column','parent_table','parent_column']]
 vs={x[z] for x in tables[u]};test=[x[c] for x in tables[k] if x[c]!='']
 record(k,c+' to '+u+'.'+z,len(test),sum(v not in vs for v in test))
fromzip=None
if len(sys.argv)>1:
 fromzip=zipfile.ZipFile(sys.argv[1])
 assert fromzip.testzip()==None
 for v in tables['file_inventory']:
  assert hashlib.sha256(fromzip.read('ParkIO-main/'+v['original_path'])).hexdigest()==v['sha256']
 record('Original ZIP','SHA-256 for every member',len(tables['file_inventory']))
lookup={(r['original_file'],r['original_row'],r['column']):r for r in tables['corrections_log']}
cols=defaultdict(dict);links=defaultdict(dict)
for r in tables['column_mapping']:cols[r['original_file']][r['source_column']]=r['clean_column']
for r in tables['record_mapping']:links[r['original_file']][r['original_row']]=r
applied=0
for v in tables['data_quality_report']:
 f=v['original_file'];u=v['output_file'][:-4];d=tables[u];a=cols[f];bad=0
 record(f,'Mapped row count',len(d),int(len(d)!=int(v['original_rows']) or len(d)!=len(links[f])))
 if fromzip:
  old=list(csv.DictReader(io.TextIOWrapper(fromzip.open('ParkIO-main/data/'+f),encoding='utf-8-sig',newline='')))
 for j,r in enumerate(d):
  n=r['original_row'];l=links[f][n];bad+=int(r[l['key_column']]!=l['clean_record_id'] or l['clean_file']!=u+'.csv');rev={}
  for c,b in a.items():
   val=r[b];item=lookup.get((f,n,c))
   if item:
    applied+=1;bad+=int(val!=item['corrected_value']);val=item['original_value']
   rev[c]=val
  bad+=int(hashlib.sha256(json.dumps(list(rev.values()),ensure_ascii=False).encode()).hexdigest()!=l['original_row_sha256'])
  if fromzip:bad+=int(rev!=old[int(n)-2])
 record(f,'Reverse all logged changes and compare original cells',len(d)*len(a),bad)
record('corrections_log','All entries used once',len(lookup),int(applied!=len(lookup) or len(lookup)!=len(tables['corrections_log'])))
idx={r['location_id']:r for r in tables['parking_locations']}
rates=tables['parking_rates'];meter={r['location_id']:r for r in tables['parking_meters']}
for d,k in [('parking_rates','rate_count'),('free_parking','free_offer_count'),('parking_restrictions','restriction_count')]:
 cnt=Counter(x['location_id'] for x in tables[d]);record(d,'Reconcile master counts',len(idx),sum(int(x[k])!=cnt[i] for i,x in idx.items()))
for n in ['parking_facilities','parking_meters','property_evidence']:
 record(n,'Shared fields agree with master',len(tables[n]),sum(any(r[c]!=idx[r['location_id']][c] for c in set(r)&set(idx[r['location_id']])-{'original_row','review'}) for r in tables[n]))
ratekey={r['rate_id']:r for r in rates}
for n in ['parking_price_caps','parking_discounts','caps_and_discounts','weekly_and_multiday','conditional_offers','free_parking']:
 record(n,'Master tariff fields',len(tables[n]),sum(any(r[c]!=ratekey[r['rate_id']][c] for c in (set(r)&set(rates[0]))-{'original_row','window_type'}) for r in tables[n]))
record('parking_rates','Nonnegative and ordered amounts',len(rates),sum(float(x['amount_cad'] or 0)<0 or (bool(x['upper_amount_cad']) and float(x['amount_cad'])>float(x['upper_amount_cad'])) for x in rates))
record('parking_rates','All unknowns retained',300,abs(sum(x['amount_cad']=='' for x in rates)-300))
record('parking_rates','CAD and ordered validity dates',len(rates),sum(x['currency']!='CAD' or (bool(x['expiration_date']) and x['effective_date']>x['expiration_date']) for x in rates))
record('parking_rates','Conflict and missing-price holds',len(rates),sum((not x['amount_cad'] or x['verification_status']=='Conflicting') and x['use_policy']!='hold' for x in rates))
record('parking_locations','WGS84 point ranges',len(idx),sum(not (49.26<float(x['latitude'])<49.33 and -123.18<float(x['longitude'])<-123.07) for x in idx.values()))
record('parking_locations','No live availability or automatic final quote',len(idx),sum(x['live_availability']!='unknown' or x['public_quote_allowed']!='FALSE' for x in idx.values()))
candidates={i for i in idx if idx[i]['use_policy']=='meter_estimate'}
record('parking_locations','Only screened ordinary meters',len(candidates),len(candidates^{i for i,x in meter.items() if x['overnight_shortlist']=='TRUE' and x['ordinary_search']=='TRUE' and not x['full_sign_check']}))
record('parking_locations','Exclude time-restricted rows from conservative set',len(candidates),len(candidates&{x['location_id'] for x in tables['parking_restrictions']}))
record('parking_rates','Four full City bands for each active meter',len(meter),sum(Counter((x['days'],x['start_local']) for x in rates if x['location_id']==i and x['product']=='hourly')!=Counter([(d,t) for d in ('Mon-Fri','Sat-Sun') for t in ('09:00','18:00')]) for i in meter if idx[i]['rate_status']=='meter_rates'))
record('parking_rates','Published values in the City comparison',3668,sum(v['amount_cad']!=m['city_day_cad' if v['start_local']=='09:00' else 'city_evening_cad'] for m in tables['city_meter_comparison'] for v in rates if v['location_id']==m['location_id'] and v['product']=='hourly'))
record('parking_rates','Restricted cases do not enter standard tariff records',3,sum(v['location_id'] in ['cov-180319','cov-040096','cov-550731'] for v in rates))
record('pricing_test_results','Reference fee checks',len(tables['pricing_test_results']),sum(x['result']!='PASS' for x in tables['pricing_test_results']))
record('parking_verifications','Score reconstruction',len(idx),sum(min(int(x['score_cap']),sum(int(x[k]) for k in x if k.endswith('_points')))!=int(x['confidence_score']) for x in tables['parking_verifications']))
w=csv.writer(sys.stdout,lineterminator='\n');w.writerow(['object','test','units','exceptions','result','detail']);w.writerows(log)
if any(x[3] for x in log):sys.exit(1)
