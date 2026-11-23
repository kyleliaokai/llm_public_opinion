"""Export the static data snapshots used by the prototype pages.

Run: backend/.venv/bin/python scripts/export_snapshot.py backend/local.db frontend/src/mock/snapshot
warning.json is exported once by hand (see git history); this script refreshes the others.
"""
import json, re, sqlite3, sys
db, out = sys.argv[1], sys.argv[2]
c = sqlite3.connect(db); c.row_factory = sqlite3.Row
def dump(name, obj):
    open(f"{out}/{name}.json", "w").write(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))
as_of = c.execute("select value from meta_kv where key='as_of'").fetchone()[0]
pname = {r["code"]: r["name_zh"] for r in c.execute("select code,name_zh from province")}
cname = {r["iso3"]: r["name_zh"] for r in c.execute("select iso3,name_zh from country")}
pat = {r["code"]: r["name_zh"] for r in c.execute("select code,name_zh from pathogen")}

# warning
cols = ["region_code","region_name","record_type","forecast_type","year","week","start_date","end_date","origin_year","origin_week",
        "forecast_origin_date","horizon","actual_rate","predicted_rate","threshold_rate","level_code","level_name","is_alarm","risk_score","model_version","rule_version","source_metadata"]
pass

# ingest
daily = [dict(r) for r in c.execute("""select pub_date d, sum(scope='domestic') dom, sum(scope='overseas') ovs from opinion
    where pub_date > date(?, '-120 day') group by pub_date order by pub_date""", (as_of,))]
src = {s: [dict(r) for r in c.execute("select source name, count(*) n from opinion where scope=? group by source order by n desc limit 8", (s,))] for s in ("domestic","overseas")}
prov = [{"code": r["province_code"], "name": pname.get(r["province_code"]), "n": r["n"]} for r in c.execute("select province_code, count(*) n from opinion where scope='domestic' and province_code is not null group by 1 order by n desc")]
ctry = [{"iso3": r["country_iso3"], "name": cname.get(r["country_iso3"]), "n": r["n"]} for r in c.execute("select country_iso3, count(*) n from opinion where scope='overseas' group by 1 order by n desc")]
tot = {r["scope"]: {"rows": r["n"], "latest": r["mx"], "days": r["days"]} for r in c.execute("select scope, count(*) n, max(pub_time) mx, count(distinct pub_date) days from opinion group by scope")}
logs = [dict(r) for r in c.execute("select started_at, finished_at, status, rows_domestic, rows_overseas, rows_warning, unmatched, skipped, error from sync_log order by id desc limit 8")]
dump("ingest", {"as_of": as_of, "daily": daily, "sources": src, "provinces": prov, "countries": ctry, "totals": tot, "logs": logs,
                "warning_rows": c.execute("select count(*) from flu_warning").fetchone()[0],
                "daily_count_rows": int(c.execute("select value from meta_kv where key='daily_count_rows'").fetchone()[0])})
dump("pending", [dict(r) for r in c.execute("select kind, alias_raw, scope, count from alias_pending order by count desc limit 40")])

# samples (on-topic, readable)
rows = c.execute("""select o.doc_key, o.scope, o.headline, o.summary, o.source, o.pub_time, o.province_code, o.country_iso3,
    group_concat(p.pathogen_code) pats from opinion o join opinion_pathogen p using(doc_key)
    where length(o.headline) between 12 and 90 and o.headline not like '%Anthropic%' and o.headline not like '% IA %'
    and o.headline not like '%http%' and o.headline not like '%转发%' group by o.doc_key order by o.pub_time desc""").fetchall()
want = {"chikungunya": 14, "covid19": 12, "influenza": 14, "rsv": 6, "dengue": 6, "avian_flu": 4, "hmpv": 4}
picked, taken, seen = [], {}, set()
rows = sorted(rows, key=lambda r: (r["scope"] != "domestic", r["pub_time"]), reverse=False)
rows = [r for r in rows if r["scope"] == "domestic"][::-1][:4000] + [r for r in rows if r["scope"] == "overseas" and r["headline"].isascii()][::-1][:400]
quota = {"domestic": 46, "overseas": 14}
for r in rows:
    first = r["pats"].split(",")[0]
    key = r["headline"].strip()[:24]
    if key in seen or taken.get(first, 0) >= want.get(first, 0) or quota[r["scope"]] <= 0: continue
    if any(w in r["headline"] for w in ("Lula", "Bolsonaro", "Trump", "股", "基金")): continue
    seen.add(key); quota[r["scope"]] -= 1
    taken[first] = taken.get(first, 0) + 1
    picked.append({"id": r["doc_key"], "scope": r["scope"], "headline": r["headline"].strip(), "source": r["source"], "pub_time": r["pub_time"],
                   "place": pname.get(r["province_code"]) or cname.get(r["country_iso3"]) or "未知", "pathogens": r["pats"].split(","),
                   "pathogen_names": [pat.get(x, x) for x in r["pats"].split(",")]})
    if len(picked) >= 60: break
dump("samples", picked)

# symptom x province mentions (domestic, last 90 days of data)
SYM = {"发热": ["发热", "发烧", "高烧"], "咳嗽": ["咳嗽"], "咽痛": ["咽痛", "嗓子疼", "喉咙痛"], "皮疹": ["皮疹", "红疹", "出疹"],
       "关节痛": ["关节痛", "关节疼"], "肌肉痛": ["肌肉痛", "肌肉酸痛", "浑身酸痛"], "腹泻": ["腹泻", "拉肚子"], "呕吐": ["呕吐"], "乏力": ["乏力", "疲劳"], "呼吸困难": ["呼吸困难", "气促"]}
cnt, base = {}, {}
for r in c.execute("select province_code, headline, content from opinion where scope='domestic' and province_code is not null and pub_date > date(?, '-365 day')", (as_of,)):
    t = (r["headline"] or "") + (r["content"] or "")
    base[r["province_code"]] = base.get(r["province_code"], 0) + 1
    for s, kws in SYM.items():
        if any(k in t for k in kws): cnt[(s, r["province_code"])] = cnt.get((s, r["province_code"]), 0) + 1
top = sorted(base, key=lambda k: -base[k])[:14]
dump("symptoms", {"symptoms": list(SYM), "provinces": [{"code": p, "name": pname[p], "n": base[p]} for p in top],
                  "cells": [[s, p, cnt.get((s, p), 0)] for s in SYM for p in top]})
print("ok", len(picked), "samples;", len(daily), "days")
