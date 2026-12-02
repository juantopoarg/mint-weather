#!/usr/bin/env python3
"""SMN weather by coordinates; locality lookup using Argentina's Georef."""
import json
import math
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urlencode

BASE = "https://www.argentina.gob.ar/meteorologico"
ENDPOINTS = {"current": "temperatura", "forecast": "pronostico", "sun": "puesta-del-sol"}
STALE_SECONDS = 6 * 3600
FALLBACKS = [("Posadas", -27.3671, -55.8969), ("Corrientes", -27.4692, -58.8306), ("Resistencia", -27.4511, -58.9867),
             ("Formosa", -26.1775, -58.1781), ("Paso de los Libres", -29.7126, -57.0877), ("Concordia", -31.3929, -58.0209)]
MAX_FALLBACK_KM = 400


def fetch(url):
    try:
        response = subprocess.run(
            ["curl", "--disable", "--silent", "--fail", "--proto", "=https", "--max-time", "14",
             "--max-filesize", "524288", "--header", "Accept: application/json", url],
            capture_output=True, check=True, timeout=16)
        data = json.loads(response.stdout)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def search(query):
    parts = query.strip().split(",", 1)
    params = {"nombre": parts[0].strip()[:100], "max": 10}
    if len(parts) > 1 and parts[1].strip():
        params["provincia"] = parts[1].strip()[:100]
    data = fetch("https://apis.datos.gob.ar/georef/api/localidades?" + urlencode(params))
    if data is None or not isinstance(data.get("localidades"), list):
        return {"results": [], "error": "No se pudo consultar el buscador. Probá nuevamente en unos minutos."}
    results, seen = [], set()
    for item in data["localidades"]:
        coord = item.get("centroide") or {}
        lat, lon = coord.get("lat"), coord.get("lon")
        if not all(isinstance(v, (float, int)) and math.isfinite(v) for v in (lat, lon)):
            continue
        name = item.get("nombre", "")
        province = (item.get("provincia") or {}).get("nombre", "")
        department = (item.get("departamento") or {}).get("nombre", "")
        key = (name.casefold(), province, department)
        identifier = str(item.get("id", ""))
        if key in seen or not identifier.isdigit():
            continue
        seen.add(key)
        results.append(dict(id=identifier, name=name, province=province, department=department, lat=lat, lon=lon))
    return {"results": results}


def age_seconds(date):
    try:
        moment = datetime.fromisoformat(str(date))
    except ValueError:
        return None
    if moment.tzinfo is None:
        return None
    return (datetime.now(timezone.utc) - moment).total_seconds()


def distance_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 12742 * math.asin(math.sqrt(a))


def with_fallback(current, lat, lon):
    age = age_seconds(current.get("date")) if isinstance(current, dict) else None
    if age is not None and age <= STALE_SECONDS:
        return current
    near = sorted((distance_km(lat, lon, la, lo), name, la, lo) for name, la, lo in FALLBACKS)
    for km, name, la, lo in near[:2]:
        if km < 20 or km > MAX_FALLBACK_KM:
            continue
        candidate = (fetch(f"{BASE}/temperatura/{la}/{lo}") or {})
        cand_age = age_seconds(candidate.get("date"))
        if cand_age is not None and cand_age <= STALE_SECONDS and isinstance(candidate.get("temperature"), (int, float)):
            candidate["via"] = name
            return candidate
    return current


def weather(lat, lon, selection):
    lat, lon = float(lat), float(lon)
    if not math.isfinite(lat) or not math.isfinite(lon) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Invalid coordinates")
    def product(item):
        key, endpoint = item
        return key, fetch(f"{BASE}/{endpoint}/{lat}/{lon}")
    with ThreadPoolExecutor(max_workers=3) as executor:
        data = dict(executor.map(product, ENDPOINTS.items()))
    fallback = with_fallback(data.get("current"), lat, lon)
    if fallback is not None:
        data["current"] = fallback
    data["selection"] = selection
    return data


if __name__ == "__main__":
    try:
        if len(sys.argv) == 3 and sys.argv[1] == "search":
            result = search(sys.argv[2])
        elif len(sys.argv) == 5 and sys.argv[1] == "weather":
            result = weather(*sys.argv[2:])
        else:
            raise ValueError("Invalid arguments")
        print(json.dumps(result, ensure_ascii=True))
    except (ValueError, TypeError):
        sys.exit(2)
