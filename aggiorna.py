"""Legge Intervals.icu e scrive oggi.json per il widget iOS.

Il repo e i log sono pubblici: non stampare mai dati, URL o risposte dell'API.
"""
import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

FILE = Path(__file__).with_name("oggi.json")
RACES = ("RACE_A", "RACE_B", "RACE_C")
# Niente "description": può contenere note personali.
FIELDS = {
    "events": "start_date_local,category,name,moving_time,icu_training_load,workout_doc",
    "activities": "start_date_local,type,moving_time,icu_training_load,icu_zone_times,icu_hr_zone_times",
    "wellness": "id,ctl,atl",
}


def fetch(kind, oldest, newest):
    query = urllib.parse.urlencode({"oldest": oldest, "newest": newest, "fields": FIELDS[kind]})
    url = f"https://intervals.icu/api/v1/athlete/{os.environ['INTERVALS_ATHLETE_ID']}/{kind}?{query}"
    token = base64.b64encode(f"API_KEY:{os.environ['INTERVALS_API_KEY']}".encode()).decode()
    request = urllib.request.Request(
        url, headers={"Authorization": f"Basic {token}", "User-Agent": "widget-sync/1.0"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def total(values):
    """Somma, oppure None se manca anche un solo valore: niente somme parziali."""
    values = list(values)
    return None if None in values else sum(values)


def minutes(secs):
    return None if secs is None else round(secs / 60)


def short(text, size):
    return text if len(text) <= size else text[: size - 1].rstrip() + "…"


def steps_of(event):
    return (event.get("workout_doc") or {}).get("steps") or []


def seconds(steps):
    durations = []
    for step in steps:
        secs = seconds(step["steps"]) if step.get("steps") else step.get("duration")
        durations.append(None if secs is None else secs * (step.get("reps") or 1))
    return total(durations)


def is_rest(event):
    return "riposo" in (event.get("name") or "").lower() and not steps_of(event) and not event.get("moving_time")


def planned_seconds(event):
    if is_rest(event):
        return 0
    return seconds(steps_of(event)) if steps_of(event) else event.get("moving_time")


def planned_load(event):
    return 0 if is_rest(event) else event.get("icu_training_load")


def describe_step(step):
    if step.get("steps"):
        return f"{step.get('reps') or 1}×({' + '.join(map(describe_step, step['steps']))})"
    mins, secs = divmod(step.get("duration") or 0, 60)
    text = (f"{mins}'" if mins else "") + (f'{secs}"' if secs else "")
    power = step.get("power") or {}
    if step.get("freeride"):
        return f"{text} liberi"
    if power.get("units") != "%ftp":
        return text
    if power.get("value") is not None:
        return f"{text} {power['value']:g}%"
    if power.get("start") is not None and power.get("end") is not None:
        return f"{text} {power['start']:g}-{power['end']:g}%"
    return text


def describe(steps):
    """Parte centrale della seduta: senza riscaldamento, defaticamento e recuperi isolati."""
    def is_main(step):
        easy = ((step.get("power") or {}).get("value") or 100) < 60
        return not (step.get("warmup") or step.get("cooldown") or easy)

    main = [step for step in steps if is_main(step)] or steps
    return short(" + ".join(filter(None, map(describe_step, main))), 110) or None


def zone_percentages(rides):
    groups = [0, 0, 0]
    for ride in rides:
        # La zona SS si sovrappone a Z3 e Z4.
        secs = [z.get("secs") or 0 for z in ride.get("icu_zone_times") or [] if z.get("id") != "SS"]
        if not sum(secs):
            secs = ride.get("icu_hr_zone_times") or []
        if not sum(secs):
            return None
        groups[0] += sum(secs[:2])
        groups[1] += sum(secs[2:4])
        groups[2] += sum(secs[4:])
    if not sum(groups):
        return None
    exact = [100 * group / sum(groups) for group in groups]
    result = [int(value) for value in exact]
    by_remainder = sorted(range(3), key=lambda i: exact[i] - result[i], reverse=True)
    for i in by_remainder[: 100 - sum(result)]:
        result[i] += 1
    return result


def build(today, events, activities, wellness):
    monday = today - timedelta(days=today.weekday())
    week = [(monday + timedelta(days=i)).isoformat() for i in range(7)]
    last7 = [(today - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    now = today.isoformat()

    def on(items, day):
        return [item for item in items if item["start_date_local"][:10] == day]

    def loads(day):
        return total(a.get("icu_training_load") for a in on(activities, day))

    # Prima le gare, poi gli allenamenti; note e altre categorie restano fuori.
    plan = [e for e in events if e.get("category") in RACES]
    plan += [e for e in events if e.get("category") == "WORKOUT"]
    rides = [a for a in activities if (a.get("type") or "").endswith("Ride") or a.get("type") == "Cyclocross"]

    form = {w["id"]: w for w in wellness if w.get("ctl") is not None and w.get("atl") is not None}
    if now not in form:
        sys.exit("CTL o ATL di oggi mancanti: oggi.json resta com'era.")

    planned = on(plan, now)
    rest = all(is_rest(e) for e in planned)
    active = [e for e in planned if not is_rest(e)]
    if rest:
        name, desc = (planned[0]["name"] if planned else "Riposo"), "Giorno di riposo."
    else:
        name, desc = active[0].get("name"), describe([s for e in active for s in steps_of(e)])

    done = [a for day in week if day <= now for a in on(activities, day)]
    return {
        "today": {
            "date": now,
            # Solo il clou: "Sprint D19 · 4x22' 80% FTP" diventa "4x22' 80% FTP".
            "name": name and short(name.split(" · ", 1)[-1], 40),
            "desc": desc,
            "min": minutes(total(map(planned_seconds, planned))),
            "tss": total(map(planned_load, planned)),
            "done": bool(on(rides, now)),
            "rest": rest,
        },
        "week": {
            "start": week[0],
            "tss": total(a.get("icu_training_load") for a in done),
            "tssPlan": total(planned_load(e) for day in week for e in on(plan, day)),
            "min": minutes(total(a.get("moving_time") for a in done)),
            "minPlan": minutes(total(planned_seconds(e) for day in week for e in on(plan, day))),
            "days": [
                {
                    "tss": loads(day) if day <= now else None,
                    "plan": total(map(planned_load, on(plan, day))),
                }
                for day in week
            ],
        },
        "form": {
            "ctl": round(form[now]["ctl"], 1),
            "atl": round(form[now]["atl"], 1),
            "days": [round(form[d]["ctl"] - form[d]["atl"], 1) if d in form else None for d in last7],
        },
        "zones": zone_percentages([a for a in rides if a["start_date_local"][:10] in last7]),
    }


def main():
    today = datetime.now(ZoneInfo("Europe/Rome")).date()
    monday = today - timedelta(days=today.weekday())
    week_ago = today - timedelta(days=6)
    try:
        data = build(
            today,
            fetch("events", monday, monday + timedelta(days=6)),
            fetch("activities", week_ago, today + timedelta(days=1)),
            fetch("wellness", week_ago, today),
        )
    except urllib.error.HTTPError as error:
        sys.exit(f"Intervals ha risposto {error.code}: oggi.json resta com'era.")
    except (urllib.error.URLError, TimeoutError):
        sys.exit("Intervals non raggiungibile: oggi.json resta com'era.")

    old = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    old.pop("at", None)
    if data == old:
        print("Nessuna modifica.")
        return
    data = {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), **data}
    FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("oggi.json aggiornato.")


if __name__ == "__main__":
    main()
