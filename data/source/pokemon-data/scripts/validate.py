#!/usr/bin/env python3
"""Stdlib-only check: JSON syntax, record counts and Pokemon id references. Run from the repository root."""
import json,glob,sys
D={f.replace("\\","/"):json.load(open(f,encoding="utf8")) for f in glob.glob("*/*.json") if not f.startswith("scripts")}
P=D["reference/pokemon.json"]["records"]; ids={r["id"] for r in P}; errs=[]
if len(ids)!=len(P): errs.append("duplicate pokemon ids")
def walk(o,f):
    if isinstance(o,dict):
        for k,v in o.items():
            if k in("pokemon_id","base_pokemon_id") and v not in ids: errs.append(f"{f}: {v}")
            if k=="team" and v: errs.extend(f"{f}: {x}" for x in v if x not in ids)
            walk(v,f)
    elif isinstance(o,list):
        for x in o: walk(x,f)
for f,d in D.items(): walk(d,f)
for v in D["metadata/dataset_versions.json"]["records"]:
    if len(D[v["file"]]["records"])!=v["records"]: errs.append("count mismatch "+v["file"])
E=D["competitive/eligibility.json"]["records"]
if any(e.get("confidence") not in("confirmed","inferred","unverified") for e in E): errs.append("bad confidence")
if any(e["verification"].startswith("third_party") and e["confidence"]=="confirmed" for e in E): errs.append("third-party evidence marked confirmed")
m=D["competitive/md_online_stats.json"]
if m["meta"]["regulation_set"]!="M-D": errs.append("md stats mislabelled")
el={e["pokemon_id"] for e in E}; errs+=[f"md stats not eligible: {r['pokemon_id']}" for r in m["records"] if r["pokemon_id"] not in el]
for f in("competitive/tournament_usage.json","competitive/win_rates.json"):
    if any(ev["regulation_set"]=="M-D" for ev in D[f]["meta"]["events"]): errs.append(f+": unexpected M-D event")
print(len(D),"files;",len(errs),"errors",errs[:10]); sys.exit(bool(errs))
