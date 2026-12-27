"""Compare engine startup, first request and stress memory in a fresh interpreter."""
import gc
import json
from pathlib import Path
import resource
import statistics
import sys
import time

sys.path.insert(0,str(Path.cwd()))
from backend.search import Engine

start=time.perf_counter()
engine=Engine()
meta=engine.metadata()
loaded=time.perf_counter()
view=sys.argv[1]
queries=[dict(address=addr,arrival='2026-12-28T10:00',duration_minutes=120,
              radius_km=1.5,view=view) for addr in
         ['Rogers Arena','Canada Place','BC Place','Burrard & Robson','550 Taylor Street']]
def peak():
    mib=1024*1024 if sys.platform=='darwin' else 1024
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/mib,2)
rows=[peak()]
def search(q):
    begin=time.perf_counter()
    engine.search(q)
    return (time.perf_counter()-begin)*1000
first=search(queries[0])
samples=[]
for epoch in range(3):
    for i in range(25):
        samples.append(search(queries[i%len(queries)] | dict(arrival=f"2027-01-{i+1:02d}T{9+i%10:02}:15")))
    gc.collect()
    rows.append(peak())
print(json.dumps(dict(view=view,load_ms=round((loaded-start)*1000,2), first_ms=round(first,2),
    n=len(samples), median_ms=round(statistics.median(samples),2),p95_ms=round(sorted(samples)[71],2),
    peak_mib_at_load_and_after_each_25=rows,
    price_cache=engine._price.cache_info()._asdict(),
    drive_cache=engine._drive.cache_info()._asdict() if hasattr(engine,'_drive') else None),indent=2))
