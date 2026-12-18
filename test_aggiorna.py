"""Dati inventati: il repo è pubblico. Si esegue con: python test_aggiorna.py"""
from datetime import date

from aggiorna import build

TODAY = date(2030, 1, 2)  # mercoledì


def step(mins, pct, **extra):
    return {"duration": mins * 60, "power": {"value": pct, "units": "%ftp"}, **extra}


def event(day, name, load=None, steps=None, category="WORKOUT", **extra):
    return {"start_date_local": f"{day}T00:00:00", "name": name, "category": category,
            "icu_training_load": load, "workout_doc": {"steps": steps or []}, **extra}


def ride(day, load, zones, **extra):
    return {"start_date_local": f"{day}T10:00:00", "type": "Ride", "moving_time": 3600,
            "icu_training_load": load, "icu_zone_times": zones, **extra}


def zones(*secs):
    return [{"id": f"Z{i}", "secs": s} for i, s in enumerate(secs, 1)] + [{"id": "SS", "secs": 999}]


INTERVALS = [step(10, 50, warmup=True), {"reps": 4, "steps": [step(8, 105), step(4, 50)]}, step(10, 50, cooldown=True)]
EVENTS = [
    event("2029-12-31", "Riposo"),
    event("2030-01-02", "HIT-8 · 4×8'", 80, INTERVALS),
    event("2030-01-02", "nota privata", category="NOTE"),
]
ACTIVITIES = [
    ride("2029-12-28", 50, zones(0, 1000, 0, 0, 0)),
    ride("2030-01-01", 40, None, icu_hr_zone_times=[0, 0, 500, 0, 500]),
]
WELLNESS = [{"id": "2030-01-01", "ctl": 50.0, "atl": 60.04}, {"id": "2030-01-02", "ctl": 51.26, "atl": 55}]

out = build(TODAY, EVENTS, ACTIVITIES, WELLNESS)
assert out["today"] == {"date": "2030-01-02", "name": "HIT-8 · 4×8'", "desc": "4×(8' 105% + 4' 50%)",
                        "min": 68, "tss": 80, "done": False, "rest": False}, out["today"]
assert out["week"]["tss"] == 40 and out["week"]["min"] == 60  # la domenica prima non conta
assert out["week"]["tssPlan"] == 80 and out["week"]["minPlan"] == 68
assert [d["tss"] for d in out["week"]["days"]] == [0, 40, 0, None, None, None, None]
assert out["form"] == {"ctl": 51.3, "atl": 55, "days": [None] * 5 + [-10.0, -3.7]}
assert out["zones"] == [50, 25, 25]  # SS esclusa, frequenza cardiaca se manca la potenza
assert "privata" not in str(out)

# Passo libero: carico sconosciuto, quindi null anche nel totale.
free = [event("2030-01-02", "Endurance", steps=[{"duration": 7200, "freeride": True}])]
out = build(TODAY, free, ACTIVITIES + [ride("2030-01-02", 60, None)], WELLNESS)
assert out["today"]["tss"] is None and out["week"]["tssPlan"] is None and out["week"]["minPlan"] == 120
assert out["today"]["desc"] == "120' liberi" and out["today"]["done"] is True
assert out["zones"] is None  # una sola uscita senza zone annulla il campo

# Giorno vuoto, gara e CTL/ATL mancanti.
assert build(TODAY, [], [], WELLNESS)["today"]["rest"] is True
race = [event("2030-01-02", "Sgambata", 20, [step(20, 60)]), event("2030-01-02", "Gara X", category="RACE_A")]
assert build(TODAY, race, [], WELLNESS)["today"]["name"] == "Gara X"
try:
    build(TODAY, [], [], WELLNESS[:1])
except SystemExit:
    pass
else:
    raise AssertionError("senza CTL/ATL di oggi non deve pubblicare")
print("ok")
