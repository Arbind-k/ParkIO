"""Read-only cross-format audit. Run from the project root with python3 -m qa.reconcile."""
import csv
import json
import math
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from backend.geo import metres
from backend.integrity import coordinates
from backend.search import Engine

DATA = Path('data')


def rows(filename):
    with (DATA / filename).open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def same(a, b):
    if a in ("True","False") and type(b) is int:
        return b == int(a == "True")
    if a in (None, '') and b in (None, ''):
        return True
    if str(a) == str(b):
        return True
    try:
        return float(a) == float(b)
    except (ValueError, TypeError):
        return False


def audit():
    engine = Engine()
    records = rows('locations.csv')
    nested = json.loads((DATA / 'Vancouver_Parking.json').read_text())['locations']
    features = json.loads((DATA / 'parking.geojson').read_text())['features']
    discrepancies = Counter()
    index = {r['id']: r for r in nested}
    geo = {r['id']: tuple(reversed(r['geometry']['coordinates'])) for r in features}
    ids = set(engine.locations)
    assert len(records) == len(ids) == len(nested) == len(features)
    assert set(index) == set(geo) == ids == {r['id'] for r in records}
    pins = defaultdict(list)
    outside = []
    for r in records:
        k = r['id']
        p = coordinates(r)
        pins[p].append(k)
        if not engine.places.boundary.contains(*p):
            outside.append(k)
        if p != geo[k] or p != coordinates(engine.locations[k]):
            discrepancies['coordinates'] += 1
        for field, value in r.items():
            if not same(value, index[k].get(field)):
                discrepancies['JSON ' + field] += 1
    with closing(sqlite3.connect('file:data/parking.sqlite?mode=ro&immutable=1', uri=True)) as db:
        assert db.execute('pragma integrity_check').fetchone()[0] == 'ok'
        assert not db.execute('pragma foreign_key_check').fetchall()
        checks = {}
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for path in sorted(DATA.glob('*.csv')):
            if path.stem not in tables or not path.stem.replace('_','').isalnum():
                continue
            table = rows(path.name)
            cursor = db.execute(f'SELECT * FROM "{path.stem}" ORDER BY rowid')
            columns = [c[0] for c in cursor.description]
            assert len(table) == db.execute(f'SELECT count(*) FROM "{path.stem}"').fetchone()[0]
            checks[path.stem] = len(table)
            for row, stored in zip(table, cursor):
                for field, value in zip(columns, stored):
                    if field in row and not same(row[field], value):
                        discrepancies[path.stem + '.' + field] += 1
    # WGS84 geodesic is independent of the local tangent-plane approximation.
    from pyproj import Geod
    geod = Geod(ellps='WGS84')
    def length(p, q):
        return geod.inv(p[1], p[0], q[1], q[0])[2]
    errors, path_errors, walk_errors = [], [], []
    missing_walk = 0
    for name in ['Rogers Arena', 'BC Place', 'Canada Place', 'Stanley Park']:
        place, snap = engine.origin(dict(address=name))
        pin = coordinates(place)
        drive = engine.roads.distances(snap, 12000)
        walks = engine.walking.to(pin, label=place['label'])
        errors.extend(abs(length(p, pin) - metres(p, pin)) for p in pins)
        for k, station, target in engine.options:
            if k in engine.unmatched_meters:
                continue
            route = drive.route(target)
            if not route:
                continue
            line = drive.path(target, route[1])
            assert tuple(line[0]) == tuple(snap.point) and tuple(line[-1]) == tuple(target.point)
            path_errors.append(abs(route[0] - sum(map(length, line, line[1:]))))
            point = coordinates(station or engine.route_sites[k])
            dist = walks.measure(point)
            if dist is None:
                missing_walk += 1
                continue
            line = [point, *walks.path(point), pin]
            walk_errors.append(abs(dist - sum(map(length, line, line[1:]))))
            assert dist + .1 >= length(point, pin)
    return dict(locations=len(ids), sqlite_csv_rows=checks, discrepancies=discrepancies,
                repeated_pins=[v for v in pins.values() if len(v)>1], outside_boundary=outside,
                excluded_wrong_street=sorted(engine.unmatched_meters),
                adjusted_approaches=[k for k, v in engine.route_sites.items()
                                     if coordinates(v) != coordinates(engine.locations[k])],
                geodesic={k:dict(count=len(a), max_abs_error_m=round(max(a),6))
                          for k,a in [('pin',errors),('drive',path_errors),('walk',walk_errors)]},
                missing_walk=missing_walk, availability=Counter(r['live_availability'] for r in engine.locations.values()),
                tariffs=len([r for group in engine.rates.values() for r in group]),
                missing_verification_dates=sum(not r['last_verified_date'] for r in engine.locations.values()))


if __name__ == '__main__':
    print(json.dumps(audit(), indent=2))
