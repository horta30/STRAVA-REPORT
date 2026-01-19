import os
import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

STRAVA_TOKEN_URL = "https://www.strava.com/oauth/token"
STRAVA_API_BASE = "https://www.strava.com/api/v3"


def env(name: str, required: bool = True, default: str | None = None) -> str:
    v = os.getenv(name, default)
    if required and not v:
        raise RuntimeError(f"Missing env var: {name}")
    return v


def refresh_access_token(client_id: str, client_secret: str, refresh_token: str) -> str:
    resp = requests.post(
        STRAVA_TOKEN_URL,
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    return data["access_token"]


def get_club(club_id: str, access_token: str) -> dict:
    resp = requests.get(
        f"{STRAVA_API_BASE}/clubs/{club_id}",
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def get_club_activities(club_id: str, access_token: str, per_page: int = 200, max_pages: int = 10) -> list[dict]:
    # Returns recent club activities. For weekly stats, this is typically sufficient.
    activities: list[dict] = []
    for page in range(1, max_pages + 1):
        resp = requests.get(
            f"{STRAVA_API_BASE}/clubs/{club_id}/activities",
            params={"page": page, "per_page": per_page},
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=30,
        )
        resp.raise_for_status()
        batch = resp.json()
        if not batch:
            break
        activities.extend(batch)
        if len(batch) < per_page:
            break
    return activities


def start_of_week_local(now_local: datetime) -> datetime:
    # Monday 00:00 local time (Strava "This Week" convention in most locales)
    dow = now_local.weekday()  # Monday=0
    monday = (now_local - timedelta(days=dow)).replace(hour=0, minute=0, second=0, microsecond=0)
    return monday


def km(meters: float) -> float:
    return meters / 1000.0


def kmh(meters: float, seconds: float) -> float:
    if seconds <= 0:
        return 0.0
    return (meters / 1000.0) / (seconds / 3600.0)


def round1(x: float) -> float:
    return round(x, 1)


def main():
    tz_name = os.getenv("REPORT_TIMEZONE", "America/Santiago")
    tz = ZoneInfo(tz_name)

    club_id = env("STRAVA_CLUB_ID")
    client_id = env("STRAVA_CLIENT_ID")
    client_secret = env("STRAVA_CLIENT_SECRET")
    refresh_token = env("STRAVA_REFRESH_TOKEN")

    access_token = refresh_access_token(client_id, client_secret, refresh_token)

    club = get_club(club_id, access_token)
    total_members = club.get("member_count", None)

    activities = get_club_activities(club_id, access_token)

    now_local = datetime.now(tz)
    week_start_local = start_of_week_local(now_local)
    week_start_utc = week_start_local.astimezone(timezone.utc)

    # Filter: activities starting after the local week start
    week_acts = []
    for a in activities:
        start_date = a.get("start_date")  # UTC ISO string
        if not start_date:
            continue
        dt_utc = datetime.fromisoformat(start_date.replace("Z", "+00:00"))
        if dt_utc >= week_start_utc:
            week_acts.append(a)

    # Aggregate totals
    total_distance_m = 0.0
    total_elev_m = 0.0
    total_moving_s = 0.0
    longest_ride_m = 0.0

    # Aggregate per athlete
    athlete_stats: dict[int, dict] = {}

    for a in week_acts:
        dist = float(a.get("distance", 0.0) or 0.0)
        elev = float(a.get("total_elevation_gain", 0.0) or 0.0)
        moving = float(a.get("moving_time", 0.0) or 0.0)

        total_distance_m += dist
        total_elev_m += elev
        total_moving_s += moving
        longest_ride_m = max(longest_ride_m, dist)

        athlete = a.get("athlete") or {}
        athlete_id = athlete.get("id")
        if athlete_id is None:
            continue

        # Some payloads include firstname/lastname; otherwise fallback to Athlete <id>
        first = athlete.get("firstname")
        last = athlete.get("lastname")
        display_name = (f"{first} {last}".strip() if (first or last) else f"Athlete {athlete_id}")

        s = athlete_stats.setdefault(
            int(athlete_id),
            {"name": display_name, "distance_m": 0.0, "rides": 0, "longest_m": 0.0},
        )
        s["name"] = display_name
        s["distance_m"] += dist
        s["rides"] += 1
        s["longest_m"] = max(s["longest_m"], dist)

    active_members = len(athlete_stats)
    total_rides = len(week_acts)

    # Top 3 by distance
    top = sorted(athlete_stats.values(), key=lambda x: x["distance_m"], reverse=True)[:3]
    while len(top) < 3:
        top.append({"name": "-", "distance_m": 0.0, "rides": 0, "longest_m": 0.0})

    avg_speed_kmh = kmh(total_distance_m, total_moving_s)

    report = {
        "timezone": tz_name,
        "week_start_local": week_start_local.isoformat(),
        "generated_at_local": now_local.isoformat(),
        "club_id": club_id,
        "club_name": club.get("name"),
        "total_members": total_members,
        "active_members": active_members,
        "total_rides": total_rides,
        "total_km": round1(km(total_distance_m)),
        "total_elevation_m": int(round(total_elev_m)),
        "longest_ride_km": round1(km(longest_ride_m)),
        "avg_speed_kmh": round1(avg_speed_kmh),
        "top3": [
            {"name": top[0]["name"], "km": round1(km(top[0]["distance_m"])), "rides": top[0]["rides"]},
            {"name": top[1]["name"], "km": round1(km(top[1]["distance_m"])), "rides": top[1]["rides"]},
            {"name": top[2]["name"], "km": round1(km(top[2]["distance_m"])), "rides": top[2]["rides"]},
        ],
    }

    total_members_txt = str(total_members) if total_members is not None else "los"
    copy = f"""🚴‍♂️ Resumen semanal – Guardianes del Bosque MTB 🌲

¡Hola, Guardianes! 👋

Esta semana {report['active_members']} de los {total_members_txt} miembros del club registraron actividades.
En conjunto sumamos {report['total_km']} km en {report['total_rides']} salidas, acumulando {report['total_elevation_m']} m de desnivel.

🥇 {report['top3'][0]['name']} lideró la semana con {report['top3'][0]['km']} km en {report['top3'][0]['rides']} salidas.
🥈 {report['top3'][1]['name']} alcanzó {report['top3'][1]['km']} km.
🥉 {report['top3'][2]['name']} completó el podio con {report['top3'][2]['km']} km.

🚴‍♀️ La salida más larga de la semana fue de {report['longest_ride_km']} km
⚡ Velocidad media general: {report['avg_speed_kmh']} km/h

¡Excelente esfuerzo! Sigamos pedaleando y motivándonos para que más Guardianes se sumen la próxima semana 💪🌲
"""

    os.makedirs("output", exist_ok=True)
    with open("output/weekly_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    with open("output/weekly_copy.txt", "w", encoding="utf-8") as f:
        f.write(copy)

    print(copy)


if __name__ == "__main__":
    main()
