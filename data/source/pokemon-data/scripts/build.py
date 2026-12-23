#!/usr/bin/env python3
"""Usage: build.py <pokeapi repo> <sprites repo> <showdown dir> <showdown json> <output root>"""
import csv,json,re,subprocess,sys,os,collections
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),"manual"))
from tournament_data import *
API,SPR,PS,SDJ,OUT=sys.argv[1:6]
VERSION="1.3.2"
MAN=os.path.join(os.path.dirname(os.path.abspath(__file__)),"manual")
PATCH=json.load(open(os.path.join(MAN,"release_1_1_0_patches.json"),encoding="utf8"))
CHANGED={"competitive/eligibility.json"}
PREV={f["file"]:f["version"] for f in json.load(open(os.path.join(MAN,"version_history.json"),encoding="utf8"))["releases"][-1]["files"]}
def fver(p): return VERSION if p in CHANGED else PREV.get(p,VERSION)
def rows(n): return list(csv.DictReader(open(f"{API}/data/v2/csv/{n}.csv",encoding="utf8")))
def sha(d): return subprocess.check_output(["git","-C",d,"rev-parse","HEAD"],text=True).strip()
def norm(x): return re.sub("[^a-z0-9]","",x.lower())
def num(x): return int(x) if x not in ("",None) else None
def en(table,key): return {r[key]:r for r in rows(table) if r["local_language_id"]=="9"}
def save(path,meta,data):
    json.dump({"meta":{"dataset_version":fver(path) if not path.startswith("metadata") else VERSION,"retrieved":RETRIEVED,**meta},"records":data},open(f"{OUT}/{path}","w",encoding="utf8"),ensure_ascii=False,indent=1)
SHA={"pokeapi":sha(API),"pokeapi_sprites":sha(SPR),"pokemon_showdown":sha(PS)}
api_meta={"source_ids":["pokeapi"],"source_commit":SHA["pokeapi"]}
sd=json.load(open(SDJ))
types={r["id"]:r["identifier"] for r in rows("types") if int(r["id"])<10000}
allt={r["id"]:r["identifier"] for r in rows("types")}
abil={r["id"]:r["identifier"] for r in rows("abilities")}
mv={r["id"]:r["identifier"] for r in rows("moves")}
mon={r["id"]:r for r in rows("pokemon")}
species={r["id"]:r for r in rows("pokemon_species")}
sname=en("pokemon_species_names","pokemon_species_id")
fname=en("pokemon_form_names","pokemon_form_id")
def group(table,key):
    g=collections.defaultdict(list)
    for r in rows(table): g[r[key]].append(r)
    return g
ptypes=group("pokemon_types","pokemon_id"); ftypes=group("pokemon_form_types","pokemon_form_id")
pab=group("pokemon_abilities","pokemon_id"); pst=group("pokemon_stats","pokemon_id")
statn={r["id"]:r["identifier"] for r in rows("stats")}
art=set(subprocess.check_output(["git","-C",SPR,"ls-tree","-r","--name-only","HEAD","sprites/pokemon/other/official-artwork"],text=True).split())
ART="sprites/pokemon/other/official-artwork"

pokemon=[]; byid={}
for f in sorted(rows("pokemon_forms"),key=lambda f:(int(mon[f["pokemon_id"]]["species_id"]),int(f["pokemon_id"]),int(f["form_order"]))):
    p=mon[f["pokemon_id"]]; s=species[p["species_id"]]; fid=f["identifier"]
    default=p["is_default"]=="1" and f["is_default"]=="1"
    cat=("mega" if f["is_mega"]=="1" else "gigantamax" if fid.endswith("-gmax") else "species_default" if default
         else "cosmetic_form" if f["is_default"]=="0" else "alternate_form")
    tr=ftypes.get(f["id"]) or ptypes.get(p["id"],[])
    ab=sorted(pab.get(p["id"],[]),key=lambda r:int(r["slot"]))
    fn=fname.get(f["id"],{})
    cand=([f"{p['id']}.png"] if f["is_default"]=="1" else [])+([f"{p['species_id']}-{f['form_identifier']}.png"] if f["form_identifier"] else [])
    hit=next((c for c in cand if f"{ART}/{c}" in art),None)
    rec={"id":fid,"pokeapi_pokemon_id":int(p["id"]),"pokeapi_form_id":int(f["id"]),"species_id":p["species_identifier"] if "species_identifier" in p else s["identifier"],
      "national_dex_number":int(p["species_id"]),"generation":int(s["generation_id"]),"species_name":sname[p["species_id"]]["name"],
      "display_name":fn.get("pokemon_name") or sname[p["species_id"]]["name"],"form_name":fn.get("form_name") or None,"category":cat,
      "is_battle_only":f["is_battle_only"]=="1","is_legendary":s["is_legendary"]=="1","is_mythical":s["is_mythical"]=="1",
      "types":[allt[r["type_id"]] for r in sorted(tr,key=lambda r:int(r["slot"]))],
      "abilities":[{"id":abil[r["ability_id"]],"slot":int(r["slot"]),"is_hidden":r["is_hidden"]=="1"} for r in ab],
      "abilities_status":"available" if ab else "unavailable",
      "base_stats":{statn[r["stat_id"]]:int(r["base_stat"]) for r in pst.get(p["id"],[])} or None,
      "official_artwork_url":f"https://raw.githubusercontent.com/PokeAPI/sprites/{SHA['pokeapi_sprites']}/{ART}/{hit}" if hit else None}
    assert fid not in byid; byid[fid]=rec; pokemon.append(rec)
save("reference/pokemon.json",api_meta,pokemon)
save("reference/types.json",api_meta,[{"id":v,"pokeapi_id":int(k),
  "damage_multipliers":{types[r["target_type_id"]]:int(r["damage_factor"])/100 for r in rows("type_efficacy") if r["damage_type_id"]==k and r["target_type_id"] in types}} for k,v in types.items()])
an=en("ability_names","ability_id")
ap={r["ability_id"]:r for r in rows("ability_prose") if r["local_language_id"]=="9"}
save("reference/abilities.json",api_meta,[{"id":r["identifier"],"pokeapi_id":int(r["id"]),"name":an.get(r["id"],{}).get("name"),
  "generation":int(r["generation_id"]),"is_main_series":r["is_main_series"]=="1","short_effect":ap.get(r["id"],{}).get("short_effect")} for r in rows("abilities")])
mn=en("move_names","move_id"); dc={r["id"]:r["identifier"] for r in rows("move_damage_classes")}
save("reference/moves.json",api_meta,[{"id":r["identifier"],"pokeapi_id":int(r["id"]),"name":mn.get(r["id"],{}).get("name"),"type":types.get(r["type_id"]),
  "damage_class":dc.get(r["damage_class_id"]),"power":num(r["power"]),"pp":num(r["pp"]),"accuracy":num(r["accuracy"]),"priority":num(r["priority"]),
  "generation":int(r["generation_id"])} for r in rows("moves")])
learn=collections.defaultdict(set)
for r in csv.DictReader(open(f"{API}/data/v2/csv/pokemon_moves.csv")): learn[r["pokemon_id"]].add(mv[r["move_id"]])
save("reference/learnsets.json",{**api_meta,"note":"Union over all games. NOT Champions legality."},
  [{"pokeapi_pokemon_id":int(k),"move_ids":sorted(v)} for k,v in sorted(learn.items(),key=lambda x:int(x[0]))])

# ---- Showdown id -> reference id
idx={}
for r in pokemon:
    idx.setdefault(norm(r["id"]),r["id"])
for pid,p in mon.items():
    d=next((r["id"] for r in pokemon if r["pokeapi_pokemon_id"]==int(pid)),None)
    if d:
        idx.setdefault(norm(p["identifier"]),d)
        if p["is_default"]=="1": idx.setdefault(norm(species[p["species_id"]]["identifier"]),d)
ALIAS={"basculegionf":"basculegion-female","meowsticf":"meowstic-female","greninjabond":"greninja-battle-bond","indeedeef":"indeedee-female","taurospaldeacombat":"tauros-paldea-combat-breed",
 "taurospaldeablaze":"tauros-paldea-blaze-breed","taurospaldeaaqua":"tauros-paldea-aqua-breed","meowsticmmega":"meowstic-male-mega",
 "meowsticfmega":"meowstic-female-mega","tatsugiridroopy":"tatsugiri-droopy","oinkolognef":"oinkologne-female",
 "squawkabillyblue":"squawkabilly-blue-plumage","squawkabillyyellow":"squawkabilly-yellow-plumage","squawkabillywhite":"squawkabilly-white-plumage"}
def resolve(k):
    n=norm(sd["pokedex"][k]["name"])
    return ALIAS.get(k) if ALIAS.get(k) in byid else idx.get(n) or idx.get(k)

overrides_note="Simulator implementation; not an official Pokémon publication."
sdm={"source_ids":["pokemon_showdown"],"source_commit":SHA["pokemon_showdown"],"note":overrides_note}
ANNOUNCED={"heatran","dondozo","tatsugiri-curly"}
ANN_MEGA={"heatran-mega","tatsugiri-curly-mega"}
ruleset={"regulation_set":"M-D","starts_utc":"2026-12-02T02:00:00Z","ends_utc":"2027-03-03T01:59:00Z",
 "official_url":"https://champions-news.pokemon-home.com/en/page/878.html"}
elig=[];unmatched=[];conflicts=[];seen=set()
for k,v in sd["champ_formats"].items():
    if v.get("isNonstandard") or k not in sd["pokedex"]: continue
    s=sd["pokedex"][k]; rid=resolve(k)
    if not rid: unmatched.append(s["name"]); continue
    if rid in seen: conflicts.append({"kind":"duplicate_mapping","showdown_id":k,"pokemon_id":rid}); continue
    seen.add(rid); r=byid[rid]
    level=("officially_announced" if rid in ANNOUNCED else "third_party_report_of_announcement" if rid in ANN_MEGA else "simulator_derived")
    elig.append({"pokemon_id":rid,"showdown_id":k,"national_dex_number":r["national_dex_number"],"status":"eligible","verification":level,"showdown_tier":v.get("doublesTier")})
    st=[t.lower() for t in s["types"]]
    if st!=r["types"]: conflicts.append({"kind":"types","pokemon_id":rid,"pokeapi":r["types"],"showdown":st})
    a=sorted({norm(x) for x in s.get("abilities",{}).values() if x}); b=sorted({norm(x["id"]) for x in r["abilities"]})
    if a!=b and not (rid=="greninja" and set(a)-set(b)=={"battlebond"}): conflicts.append({"kind":"abilities","pokemon_id":rid,"pokeapi":b,"showdown":a})
# Official M-D additions and per-entry evidence (checked 2026-12-23, see handoff/KNOWN_ISSUES.md)
for k,rid in (("greninjabond","greninja-battle-bond"),("meowsticf","meowstic-female")):
    if rid not in {e["pokemon_id"] for e in elig}:
        elig.append({"pokemon_id":rid,"showdown_id":k,"national_dex_number":byid[rid]["national_dex_number"],"status":"eligible","verification":None,"showdown_tier":None})
VER=json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"manual","md_verification.json")))
for e in elig: e["verification"]=VER.get(e["pokemon_id"],"simulator_only")
next(e for e in elig if e["pokemon_id"]=="greninja-battle-bond")["restrictions"]="Battle Bond ability cannot be changed through training."
from md_bulbapedia_list import BASE,FORMS,MEGAS
default={r["species_id"]:r["id"] for r in pokemon if r["category"]=="species_default"}
megaid=lambda m:(m[:-2]+"-mega-"+m[-1]) if m[-2:] in("-x","-y","-z") else m+"-mega"
listed={default[x] for x in BASE}|set(FORMS)|{megaid(m) for m in MEGAS}
listed|={"meowstic-male-mega","meowstic-female-mega"}
for x in("meowstic-mega",): listed.discard(x)
assert set(FORMS)<=set(byid)
for e in elig:
    rid=e["pokemon_id"]; rec=byid[rid]
    if rid in("latias-mega","latios-mega","heatran-mega") or (rid.startswith("tatsugiri") and rid.endswith("mega")): e["verification"]="officially_announced"
    v=e["verification"]
    e["confidence"]="confirmed" if v in("officially_announced","official_list_excerpt") else "inferred" if v in("official_item_list_inferred","simulator_only") else "unverified"
    e["bulbapedia_listed"]=True if rid in listed else (None if rec["category"]=="mega" and rec["national_dex_number"]>689 else False)
# ---- 1.3.0 evidence: official page excerpts, full official item list, third-party roster transcription
from md_official_1_3_0 import *
inames={norm(x) for x in ITEMS}
stone={}
for k,v in sd["pokedex"].items():
    if v.get("requiredItem") and resolve(k): stone.setdefault(resolve(k),v["requiredItem"])
for e in elig:
    rid=e["pokemon_id"]; rec=byid[rid]; mega=rec["category"]=="mega"
    old=e["verification"]
    if mega:
        if old!="officially_announced" and norm(stone.get(rid,""))in inames: e["verification"]="official_item_list_inferred"
    elif old not in("officially_announced","official_list_excerpt"):
        if rec["national_dex_number"] in SEEN_DEX and rid not in NOT_NAMED: e["verification"]="official_roster_excerpt"
        elif rid not in THIRD_NOT_LISTED and old!="simulator_only": e["verification"]="third_party_roster_transcription"
    if rid=="floette-eternal": e["verification"]="third_party_roster_transcription"
    v=e["verification"]
    e["confidence"]="confirmed" if v in("officially_announced","official_list_excerpt","official_roster_excerpt") else "inferred" if v in("official_item_list_inferred","simulator_only","third_party_roster_transcription") else "unverified"
    e["third_party_roster_listed"]=None if mega else rid not in THIRD_NOT_LISTED
    if rid in SPECIES_ONLY: e["form_note"]="Official excerpt names the species only; the exact form id is this dataset's representative."
# ---- 1.3.1: user-supplied roster names, recorded without changing confidence
from md_user_roster import USER_ROWS
uids={e["pokemon_id"] for e in elig if byid[e["pokemon_id"]]["category"]!="mega"}
matched=set(); unmatched_user=[]
for n in USER_ROWS:
    n="aegislash-shield" if n=="aegislash" else n
    c=[n] if n in uids else [i for i in uids if i.startswith(n+"-")]
    if len(c)==1: matched.add(c[0])
    else: unmatched_user.append(n)
for e in elig: e["user_roster_listed"]=None if byid[e["pokemon_id"]]["category"]=="mega" else e["pokemon_id"] in matched
save("competitive/eligible_items.json",{"source_ids":["pokemon_champions_items"],"source_url":ITEM_URL,"regulation_set":"M-D","official":True,
 "coverage":"Full page as fetched (stored copy of 2026-12-22)."},[{"name":n} for n in ITEMS])
with open(f"{OUT}/metadata/md_eligibility_review.csv","w",newline="",encoding="utf8") as fh:
    w=csv.writer(fh); w.writerow(["pokemon_id","confidence","verification","bulbapedia_listed"])
    w.writerows([[e["pokemon_id"],e["confidence"],e["verification"],"not_checked" if e["bulbapedia_listed"] is None else e["bulbapedia_listed"]] for e in elig])
listed_not_dataset=sorted(listed-{e["pokemon_id"] for e in elig})
save("competitive/eligibility.json",{**sdm,"source_ids":PATCH["eligibility_meta"]["source_ids"]+["pokemon_champions_items","pokemon_champions_roster_excerpts","pokemonchampionsmd"],"confidence_rule":"confirmed = official announcement or official-page excerpt; inferred = Mega Stone on the official item list, third-party transcription of the official roster, or simulator battle-only form; unverified = no such evidence. bulbapedia_listed is community corroboration and never raises confidence.","ruleset":ruleset,"user_roster_unmatched_names":unmatched_user,"note":"Simulator-based id list with per-entry evidence. Not an official publication; the official list was only partly retrieved (search excerpts).","rule":"Only listed ids are treated as eligible. Unlisted forms (e.g. cosmetic variants) are UNKNOWN, not necessarily illegal."},elig)
L=sd["champ_learnsets"]
def ls(k):
    e=sd["pokedex"][k]
    for c in (k,norm(str(e.get("changesFrom") or "")),norm(str(e.get("battleOnly") or "")),norm(e.get("baseSpecies",""))):
        if c and "learnset" in L.get(c,{}): return sorted(L[c]["learnset"]),c
    return None,None
lrec=[]
for e in elig:
    m,src=ls(e["showdown_id"]); lrec.append({"pokemon_id":e["pokemon_id"],"showdown_move_ids":m,"learnset_from_showdown_id":src})
save("competitive/champions_learnsets.json",{**sdm,"ruleset":{**ruleset,"official_url":"https://www.pokemon.com/us/news/regulation-set-m-d-is-now-live-in-pokemon-champions"}},lrec)
ch=[]
for k,v in sd["champ_moves"].items():
    o={x:y for x,y in v.items() if x in("basePower","pp","accuracy","type","category","priority","isNonstandard")}
    if o: ch.append({"showdown_move_id":k,"overrides":o})
save("competitive/champions_move_overrides.json",sdm,ch)

# ---- Megas
items={norm(v["name"]):v for v in sd["items"].values()}
sd_by_ref={}
for k in sd["pokedex"]:
    x=resolve(k)
    if x: sd_by_ref.setdefault(x,k)
el_ids={e["pokemon_id"] for e in elig}
megas=[]
for r in pokemon:
    if r["category"]!="mega": continue
    k=sd_by_ref.get(r["id"]); s=sd["pokedex"].get(k,{})
    base=s.get("baseSpecies")
    if s.get("battleOnly") and isinstance(s["battleOnly"],str): base=s["battleOnly"]
    bid=(idx.get(norm(base)) if base else None) or next(x["id"] for x in pokemon if x["national_dex_number"]==r["national_dex_number"] and x["category"]=="species_default")
    megas.append({"pokemon_id":r["id"],"base_pokemon_id":bid,"base_link_source":"pokemon_showdown" if base else "species_default_fallback",
      "required_item":s.get("requiredItem"),"required_move":s.get("requiredMove"),"types":r["types"],"abilities":r["abilities"],"base_stats":r["base_stats"],
      "champions_eligible_md":r["id"] in el_ids})
save("reference/mega_evolutions.json",{"source_ids":["pokeapi","pokemon_showdown"],"note":"required_item/required_move come from Showdown; null means not available."},megas)

# ---- tournaments
VEG={"id":"regional-las-vegas-2027","name":"2027 Las Vegas Regional Championships","dates":"2026-12-05/2026-12-06","regulation_set":"M-C","division":"masters","players":984,"teams":980}
def ref(x):
    assert x in byid or x in idx or norm(x) in idx, x
    return x if x in byid else idx[norm(x)]
usage=[{"event_id":VEG["id"],"source_url":PZ,"grouping":"species_including_mega","pokemon_id":ref(n),"team_count":c,"usage_pct":u,"day2_pct":d,"day2_count":dn,"top_cut_pct":t,"top_cut_count":tn} for n,c,u,w,d,dn,t,tn in PZ_ROWS]
usage+=[{"event_id":VEG["id"],"source_url":VH,"grouping":"mega_separate","pokemon_id":ref(n),"team_count":c,"usage_pct":u,"day2_pct":d,"day2_count":None,"top_cut_pct":None,"top_cut_count":None} for n,c,u,d in VH_ROWS]
tm={"events":[VEG],"applies_to_current_ruleset_md":False,"source_ids":["pokemon_zone","vgchistory"],"coverage":"Partial: one event, most-used rows only. Absence of a row means UNAVAILABLE, not zero."}
save("competitive/tournament_usage.json",tm,usage)
save("competitive/win_rates.json",{**tm,"source_ids":["pokemon_zone"],"definition":"Win % as published by Pokémon Zone; formula and match counts not captured."},
  [{"event_id":VEG["id"],"source_url":PZ,"grouping":"species_including_mega","pokemon_id":ref(n),"win_rate_pct":w,"sample_teams":c,"match_count":None} for n,c,u,w,*_ in PZ_ROWS])
res=[{"event_id":VEG["id"],"placement":i,"player":p,"record":rec,"team":[ref(x) for x in t.split()],"team_status":"complete","source_url":PZ} for i,(p,rec,t) in enumerate(VEGAS,1)]
res+=[{"event_id":"worlds-2026","placement":i,"player":p,"record":None,"team":[ref(x) for x in t.split()] if t else None,"team_status":"complete" if t else "not_collected","source_url":OFF if i<=3 else PB,"country":c} for i,p,c,t in WORLDS]
W={"id":"worlds-2026","name":"2026 Pokémon World Championships (VGC)","dates":"2026-08-28/2026-08-30","regulation_set":"M-B","division":"masters","players":395}
top=collections.Counter(x for r in res if r["event_id"]==VEG["id"] and r["placement"]<=8 for x in set(r["team"]))
save("competitive/championship_results.json",{"events":[VEG,W],"source_ids":["pokemon_zone","pokemon_com","pokebase"],"team_note":"Team ids are base species unless a form was listed; Mega use and items not recorded.",
  "derived_vegas_top8_representation":[{"pokemon_id":k,"teams_of_8":v,"pct":round(100*v/8,1)} for k,v in sorted(top.items(),key=lambda x:(-x[1],x[0]))]},res)

# ---- M-D online statistics (kept apart from the M-C files)
from md_online import *
md=[]
for n,u,w in PIKA_ROWS:
    md.append({"source_id":"pikalytics_md","source_url":PIKA,"pokemon_id":ref(n),"usage_pct":u,"win_rate_pct":w,"win_rate_games":None,"top16_usage_pct":None})
mm={}
def row(n): return mm.setdefault(n,{"source_id":"munchstats_md","source_url":MUNCH,"pokemon_id":ref(n),"usage_pct":None,"win_rate_pct":None,"win_rate_games":None,"top16_usage_pct":None})
for x in MUNCH_WIN.split(";"):
    n,u,w,g=x.split(); row(n).update(usage_pct=float(u),win_rate_pct=float(w),win_rate_games=int(g))
for x in MUNCH_CUT.split(";"):
    n,u,t=x.split(); row(n).update(usage_pct=float(u),top16_usage_pct=float(t))
md+=mm.values()
save("competitive/md_online_stats.json",{"regulation_set":"M-D","event_type":"online_only","official":False,"grouping":"mega_separate",
 "source_ids":["pikalytics_md","munchstats_md"],"do_not_merge_sources":True,
 "coverage":"Partial: only rows visible on each page. A missing row or null means UNAVAILABLE, not zero.",
 "sources":{"pikalytics_md":{"page_updated":"2026-12-18","tournament_teams":6844,"caveat":"The page FAQ says win rates come from rated Pokemon Showdown battles while teams come from tournament lists; treat the win-rate basis as unclear."},
  "munchstats_md":{"retrieved_copy":"2026-12-22","events":53,"teams":4161,"top16_teams":833,"min_event_players":25,"window_days":30,"data_from":"Limitless TCG","win_rate_definition":"Tournament records, a tie counts half"}}},md)

# ---- metadata
S=[("pokeapi","PokéAPI data repository","https://github.com/PokeAPI/pokeapi","Reference data","community, high"),
("pokeapi_sprites","PokéAPI sprites repository","https://github.com/PokeAPI/sprites","Artwork URLs","community mirror of artwork"),
("pokemon_showdown","Pokémon Showdown","https://github.com/smogon/pokemon-showdown","Champions eligibility, learnsets, overrides, Mega items","community simulator, not official"),
("pokemon_com","Pokémon.com / Play! Pokémon",ruleset["official_url"],"Regulation M-D dates and named additions","official"),
("pokemon_com_worlds","Play! Pokémon Worlds 2026 VGC Masters",OFF,"Worlds top 3","official"),
("pocketmonsters","PocketMonsters.Net","https://www.pocketmonsters.net/news/9755","Report of M-D announced Megas","third party"),
("pokemon_zone","Pokémon Zone",PZ,"Las Vegas usage, win %, top 16","third party aggregator"),
("vgchistory","VGC History",VH,"Las Vegas usage with Megas separated","third party aggregator"),
("pokebase","Pokebase",PB,"Worlds placements 4-8","third party aggregator"),
("victoryroad","Victory Road","https://victoryroad.pro/2027-las-vegas/","Confirms Las Vegas used M-C","third party")]
base=[{"id":a,"name":b,"url":c,"used_for":d,"reliability":e,"retrieved":RETRIEVED,"commit":SHA.get(a)} for a,b,c,d,e in S]
base=[PATCH["sources_override"].get(x["id"],x) for x in base]+PATCH["extra_sources"]
for a,b,c,d,e in [("pokemon_home_regulation_updated","Pokémon HOME news: Regulation Set M-D (Updated December 2)","https://news.pokemon-home.com/en/page/878.html","Four new Megas, Battle Bond Greninja, official list links","official"),
 ("bulbapedia_roster_md","Bulbapedia: Regular Roster M-D","https://bulbapedia.bulbagarden.net/wiki/Regular_Roster_M-D","Roster count cross-check (295)","community wiki"),
 ("pikalytics_md","Pikalytics Reg M-D tournament usage",PIKA,"Online M-D usage and win rates","third party aggregator"),
 ("munchstats_md","MunchStats M-D insights (Limitless data)",MUNCH,"Online M-D usage, win rates, Top 16 conversion","third party aggregator")]:
    base.append({"id":a,"name":b,"url":c,"used_for":d,"reliability":e,"retrieved":"2026-12-23","commit":None})
for a,b,c,d,e in [("pokemon_champions_items","Pokémon Champions: Eligible Held Items (M-D)",ITEM_URL,"Item list, Mega eligibility inference","official"),
 ("pokemon_champions_roster_excerpts","Pokémon Champions: Eligible Pokémon (M-D), search excerpts",ROSTER_URL,"Per-species confirmation","official, partial retrieval"),
 ("pokemonchampionsmd","Pokémon Champions MD (fan site)",THIRD_URL,"Claimed 288-form transcription of the official roster","third party")]:
    base.append({"id":a,"name":b,"url":c,"used_for":d,"reliability":e,"retrieved":"2026-12-23","commit":None})
save("metadata/sources.json",{},base)
files=[f"{d}/{f}" for d in("reference","competitive") for f in sorted(os.listdir(f"{OUT}/{d}"))]
counts={f:len(json.load(open(f"{OUT}/{f}"))["records"]) for f in files}
save("metadata/dataset_versions.json",{"upstream_commits":SHA,"history":json.load(open(os.path.join(MAN,"version_history.json")))["releases"]},[{"file":f,"version":fver(f),"records":n} for f,n in counts.items()])
errs=[]
ids=set(byid); A={x["id"] for x in json.load(open(f"{OUT}/reference/abilities.json"))["records"]}; M=set(mv.values()); T=set(types.values())
for r in pokemon:
    errs+=[f"{r['id']}: ability {a['id']}" for a in r["abilities"] if a["id"] not in A]+[f"{r['id']}: type {t}" for t in r["types"] if t not in T and t!="unknown"]
for f in("competitive/md_online_stats.json","competitive/eligibility.json","competitive/tournament_usage.json","competitive/win_rates.json"):
    errs+=[f"{f}: {x['pokemon_id']}" for x in json.load(open(f"{OUT}/{f}"))["records"] if x["pokemon_id"] not in ids]
errs+=[f"result team {x}" for r in res for x in (r["team"] or []) if x not in ids]
errs+=[f"mega {m['pokemon_id']}" for m in megas if m["base_pokemon_id"] not in ids]
errs+=[f"duplicate eligibility"] if len(el_ids)!=len(elig) else []
not_el=sorted({ref(x) for r in res if r["event_id"]==VEG["id"] for x in r["team"]}-el_ids)
stats={"pokemon_forms":len(pokemon),"species":len({r['species_id'] for r in pokemon}),"by_category":collections.Counter(r["category"] for r in pokemon),
 "eligible_forms":len(elig),"eligible_species":len({e['national_dex_number'] for e in elig}),"eligible_megas":sum(m["champions_eligible_md"] for m in megas),
 "missing_artwork":[r["id"] for r in pokemon if not r["official_artwork_url"]],"missing_abilities":[r["id"] for r in pokemon if not r["abilities"]],
 "missing_base_stats":[r["id"] for r in pokemon if not r["base_stats"]],"megas_without_item_or_move":[m["pokemon_id"] for m in megas if not(m["required_item"] or m["required_move"])],
 "eligible_without_champions_learnset":[x["pokemon_id"] for x in json.load(open(f"{OUT}/competitive/champions_learnsets.json"))["records"] if x["showdown_move_ids"] is None],
 "vegas_top16_members_not_in_eligibility":not_el}
stats["eligible_megas_without_official_stone"]=[e["pokemon_id"] for e in elig if byid[e["pokemon_id"]]["category"]=="mega" and norm(stone.get(e["pokemon_id"],"")) not in inames]
stats["eligibility_by_confidence"]=dict(collections.Counter(e["confidence"] for e in elig))
stats["listed_on_bulbapedia_not_in_dataset"]=listed_not_dataset
stats["eligible_not_on_bulbapedia"]=sorted(e["pokemon_id"] for e in elig if e["bulbapedia_listed"] is False)
stats["eligible_not_checked_on_bulbapedia"]=sorted(e["pokemon_id"] for e in elig if e["bulbapedia_listed"] is None)
# artwork gaps and unfilled Mega abilities: report only, reference data is not modified
tree=set(subprocess.check_output(["git","-C",SPR,"ls-tree","-r","--name-only","HEAD","sprites/pokemon"],text=True).split())
gaps=[]
for r in pokemon:
    if r["official_artwork_url"]: continue
    sfx=r["id"][len(r["species_id"])+1:]
    cands=[f"{r['national_dex_number']}-{sfx}.png"]
    hit=next((f"{d}/{c}" for d in("sprites/pokemon/other/home","sprites/pokemon") for c in cands if f"{d}/{c}" in tree),None)
    gaps.append({"pokemon_id":r["id"],"category":r["category"],"fallback_kind":None if not hit else "home_render" if "/home/" in hit else "game_sprite",
      "fallback_url":f"https://raw.githubusercontent.com/PokeAPI/sprites/{SHA['pokeapi_sprites']}/{hit}" if hit else None})
save("metadata/artwork_gaps.json",{"note":"Fallbacks are NOT official artwork and are not written to pokemon.json."},gaps)
save("metadata/mega_ability_review.json",{"note":"PokeAPI has no ability. Showdown values are for entries it marks isNonstandard Future: unverified placeholders, not used."},
  [{"pokemon_id":i,"showdown_unverified_abilities":list(sd["pokedex"][norm(i)]["abilities"].values()),"showdown_status":sd["champ_formats"].get(norm(i),{}).get("isNonstandard"),"eligible_md":i in el_ids} for i in stats["missing_abilities"]])
stats["artwork_fallbacks_found"]=sum(bool(g["fallback_url"]) for g in gaps)
json.dump({"dataset_version":VERSION,"explained_differences":[{"pokemon_id":"greninja","detail":"Showdown lists Battle Bond as a special slot on base Greninja; PokeAPI and this dataset model it as the separate form greninja-battle-bond. Not merged into base."}],"generated":RETRIEVED,"passed":not errs and not unmatched,"reference_errors":errs,"unmatched_showdown_eligible":unmatched,"record_counts":counts,"coverage":stats,"source_conflicts":conflicts},
 open(f"{OUT}/metadata/validation_report.json","w"),ensure_ascii=False,indent=1)
print(json.dumps(counts),"\nERR",errs[:10],"\nUNMATCHED",unmatched,"\nCONFLICTS",len(conflicts),json.dumps(conflicts[:25]))
for k,v in stats.items(): print(k, v if not isinstance(v,list) else (len(v),v[:12]))
