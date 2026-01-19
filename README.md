# Guardianes del Bosque MTB — Weekly Strava Report

Genera automáticamente un resumen semanal (en KM) del club de Strava y deja el copy listo para WhatsApp.

## Setup (GitHub Actions)

1. Crea estos **Repository Secrets** (Settings → Secrets and variables → Actions):
   - `STRAVA_CLIENT_ID` (ej: `196161`)
   - `STRAVA_CLIENT_SECRET`
   - `STRAVA_REFRESH_TOKEN`

2. Crea este **Repository Variable**:
   - `STRAVA_CLUB_ID` = `1782740`

3. Ejecuta manualmente:
   Actions → **Weekly Strava Club Report** → Run workflow

## Output

El workflow sube un artifact llamado `guardianes-weekly` con:
- `output/weekly_copy.txt`
- `output/weekly_report.json`
