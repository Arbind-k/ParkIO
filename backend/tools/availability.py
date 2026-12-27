"""Research-only training and monitoring, isolated from the public planner."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path

from backend.clock import local
from backend.observations import examples, partitions, read, readiness, temporal
from backend.search import Engine

FEATURE_VERSION = "calendar-location-v1"


def metrics(actual, probabilities):
    from sklearn import metrics as m
    labels=[int(p>=.5) for p in probabilities]
    bins=defaultdict(list)
    for target,p in zip(actual, probabilities):
        if not 0<=p<=1:
            raise ValueError("Probability outside unit interval")
        bins[min(9,int(p*10))].append((target,p))
    curve=[]
    for k, pairs in sorted(bins.items()):
        curve.append(dict(bin=k,n=len(pairs),predicted=sum(float(p) for _,p in pairs)/len(pairs),
                          observed=sum(int(y) for y,_ in pairs)/len(pairs)))
    both=len(set(actual))==2
    return dict(n=len(labels),brier=float(m.brier_score_loss(actual,probabilities, pos_label=1)),
                log_loss=float(m.log_loss(actual,probabilities,labels=[0,1])),
                precision=float(m.precision_score(actual,labels,zero_division=0)),
                recall=float(m.recall_score(actual,labels,zero_division=0)),
                f1=float(m.f1_score(actual,labels,zero_division=0)),
                roc_auc=float(m.roc_auc_score(actual,probabilities)) if both else None,
                pr_auc=float(m.average_precision_score(actual,probabilities)) if both else None,
                calibration=curve, ece=sum(b["n"]*abs(b["observed"]-b["predicted"]) for b in curve)/len(labels))


def site_rates(rows):
    rates=defaultdict(list)
    for r in rows:
        rates[r["site"]].append(r["y"])
    return {k:sum(values)/len(values) for k,values in rates.items()}


def vector(site, target, sites):
    return temporal(target)+[int(site==key) for key in sites]


def portable(model, sites):
    if hasattr(model,"coef_"):
        return dict(kind="logistic",sites=sites,bias=float(model.intercept_[0]),weights=model.coef_[0].tolist())
    trees=[]
    for estimator in model.estimators_:
        t=estimator.tree_
        trees.append(dict(left=t.children_left.tolist(),right=t.children_right.tolist(),
                        feature=t.feature.tolist(),threshold=t.threshold.tolist(),
                        probabilities=(t.value[:,0,1]/t.value[:,0,:].sum(axis=1)).tolist()))
    return dict(kind="forest",sites=sites,trees=trees)


def research_probability(model, site, target):
    """Portable shadow inference for the offline evaluator. Unknown sites abstain."""
    if site not in model["sites"]:
        return None
    x=vector(site,target,model["sites"])
    if model["kind"]=="logistic":
        z=model["bias"]+sum(a*b for a,b in zip(model["weights"],x,strict=True))
        return 1/(1+math.exp(-max(-500,min(500,z))))
    if model["kind"]!="forest":
        raise ValueError("Unrecognized model")
    from struct import pack,unpack
    x=unpack(f"{len(x)}f",pack(f"{len(x)}f",*x))
    values=[]
    for tree in model["trees"]:
        node=0
        while tree["left"][node]!=-1:
            direction="left" if x[tree["feature"][node]]<=tree["threshold"][node] else "right"
            node=tree[direction][node]
        values.append(tree["probabilities"][node])
    return sum(values)/len(values)


def fit(parts, locations, directory, version):
    from sklearn.linear_model import LogisticRegression
    from sklearn.ensemble import RandomForestClassifier
    train, validation, test=parts
    rates=site_rates(train)
    base=sum(r["y"] for r in train)/len(train)
    sites=sorted(rates)
    def matrix(rows):
        return [vector(r["site"],r["target"],sites) for r in rows]
    def y(rows):
        return [r["y"] for r in rows]
    def historical(rows):
        return [rates.get(r["site"],base) for r in rows]
    trained={"logistic":LogisticRegression(max_iter=500),
             "forest":RandomForestClassifier(n_estimators=80,min_samples_leaf=15,max_depth=9,random_state=41)}
    scores={"historical":metrics(y(validation),historical(validation))}
    X=matrix(train)
    for name,model in trained.items():
        model.fit(X,y(train))
        scores[name]=metrics(y(validation),model.predict_proba(matrix(validation))[:,1])
    selected=min(trained,key=lambda name:scores[name]["brier"])
    model=trained[selected]
    pred=model.predict_proba(matrix(test))[:,1]
    baseline=metrics(y(test),historical(test))
    result=metrics(y(test),pred)
    segments=defaultdict(list)
    artifact=portable(model,sites)
    with (directory/"shadow.jsonl").open("x") as log:
        for i,(r,p) in enumerate(zip(test,pred)):
            site=r["site"]
            portable_p=research_probability(artifact,site,r["target"])
            if portable_p is not None and abs(portable_p-float(p))>1e-6:
                raise ValueError("Portable model disagrees with the evaluator")
            dt=local(datetime.fromtimestamp(r["target"],timezone.utc))
            for key in ("site/"+site, "area/"+locations[site]["area"], "hour/"+str(dt.hour),
                        "coverage/"+("seen" if site in rates else "new")):
                segments[key].append(i)
            log.write(json.dumps(dict(model_version=version,parking_location_id=site,
                                     target_arrival_time=r["target"],probability=portable_p,
                                     outcome=r["y"],mode="retrospective"))+"\n")
    grouped={k:metrics([test[i]["y"] for i in idx],[float(pred[i]) for i in idx])
             for k,idx in segments.items() if len(idx)>=20}
    def mix(rows):
        return {k:n/len(rows) for k,n in Counter(r["site"] for r in rows).items()}
    a,b=mix(train),mix(test)
    drift=sum(abs(a.get(k,0)-b.get(k,0)) for k in a.keys()|b.keys())/2
    warnings=[]
    if drift>.2:
        warnings.append("Site mix drift")
    if result["ece"]>.05:
        warnings.append("Calibration gap")
    if result["brier"]>=baseline["brier"] or result["log_loss"]>=baseline["log_loss"]:
        warnings.append("No improvement over site baseline on both proper scoring rules")
    if result["brier"]>scores[selected]["brier"]+.03:
        warnings.append("Brier score degradation")
    (directory/"candidate.json").write_text(json.dumps(dict(feature_version=FEATURE_VERSION,
        model_version=version,model=artifact),allow_nan=False))
    return dict(status="offline_review_only",validation=scores,selected=selected,
                held_out=result,historical=baseline,by_group=grouped,site_drift=drift,warnings=warnings)


def run(path, output, engine):
    data=list(read(path,engine.locations))
    parts=partitions(list(examples(data)))
    version=hashlib.sha256(path.read_bytes()).hexdigest()
    report=dict(schema=1,dataset_sha256=version,feature_version=FEATURE_VERSION,
                generated_at=datetime.now(timezone.utc).isoformat(),records=len(data),
                fold_counts=list(map(len,parts)),publish=False,status="unavailable")
    reason=readiness(parts)
    output.mkdir(exist_ok=False,parents=True)
    if reason:
        report["reason"]=reason
    else:
        report.update(fit(parts,engine.locations,output,version[:12]+"-"+FEATURE_VERSION))
    (output/"validation.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    return report


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("observations",type=Path)
    cli.add_argument("output",type=Path)
    args=cli.parse_args()
    result=run(args.observations,args.output,Engine())
    print(result["status"],result.get("reason","Review validation.json before any further use."))
