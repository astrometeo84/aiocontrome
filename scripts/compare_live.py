#!/usr/bin/env python3
"""
compare_live.py - zwei Controme-Antworten vergleichen, ohne Inhalte preiszugeben.

Nur Python-Standardbibliothek. Läuft auf dem Maintainer-PC, nicht im Dev-Container oder in CI.

    python compare_live.py live_temps.json live_temps_haus99.txt
    python compare_live.py live_rd_ok.json live_rd_haus99.txt live_rd_ohne.txt

Die erste Datei ist die Referenz, jede weitere wird mit ihr verglichen.

Ausgegeben werden nur:
  * ob die Dateien identisch sind (Bytes und JSON),
  * Pfade der Unterschiede - Schlüssel nur, wenn sie bekannte Feldnamen sind (KNOWN_KEYS,
    z. B. "raeume", "sensoren", "id"); alle anderen Schlüssel als kurzer Hash,
  * bei Zahlen und true/false/null beide Werte,
  * bei Texten nur "Text unterschiedlich" - nie der Text selbst.
Namen, MACs, Fühler-IDs und andere Texte erscheinen also nicht in der Ausgabe.

Exit-Code: 0 = verglichen (auch bei Unterschieden), 1 = falscher Aufruf,
2 = Datei fehlt oder ist nicht lesbar.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

MAX_LINES = 60

# Bekannte Feldnamen aus tests/fixtures/ und dem Skill controme-api. Nur diese erscheinen im
# Klartext; Schlüssel mit Ziffern oder Leerzeichen bleiben wie bisher ein Hash.
# Nur echte Feldnamen aufnehmen, nie Namen oder Kennungen (Skill live-test-plan).
KNOWN_KEYS = frozenset(
    {
        "Backupcontrol",
        "Bewegung",
        "FPS",
        "Fenster-offen-Erkennung",
        "FloorCore",
        "Funksollregelung",
        "Geolocation",
        "Helligkeit",
        "Kalender",
        "Ki",
        "Quickui",
        "Status",
        "Temperatur",
        "Timer",
        "Wetter",
        "activated_mode_id",
        "activated_mode_text",
        "active",
        "activeMode",
        "afterTimerSceneName",
        "afterTimerTemperature",
        "allowed_modes",
        "api",
        "app-compatibility",
        "ausgang",
        "beschreibung",
        "betriebsart",
        "branch",
        "commit",
        "currentHumidity",
        "currentOffset",
        "currentSceneName",
        "currentTemperature",
        "current_temperaturszene_name",
        "detail",
        "differenzregelung",
        "dominantOffsetSource",
        "duration",
        "durationMinutes",
        "einheit_text",
        "elapsedShare",
        "end",
        "endLabel",
        "error",
        "etagenname",
        "evaluated",
        "explanation_formula_txt_select",
        "explanation_text",
        "explanation_user_txt",
        "explanation_user_txt_select",
        "fbi",
        "field",
        "floorId",
        "floorName",
        "floorcoreMode",
        "floorcoreZustand",
        "formula",
        "fps_visible",
        "fpsid",
        "full_expire_time",
        "gatewayOfflineMinutes",
        "haus",
        "hausname",
        "heatingLoops",
        "heizprogramm",
        "hide_settings_icon",
        "houses",
        "hw",
        "hysterese",
        "icon",
        "id",
        "isActive",
        "isTemporaryMode",
        "is_temporary_mode",
        "jahreskalender",
        "last_evaluated_at",
        "last_formatted",
        "last_value",
        "letzte_uebertragung",
        "luftfeuchte",
        "mod",
        "mode",
        "modeEndDatetime",
        "mode_end_datetime",
        "modules",
        "name",
        "nextDueLabel",
        "nextDueTime",
        "nextDueTimeRelative",
        "nextSceneName",
        "nextTemperature",
        "next_due_time",
        "next_due_time_rel",
        "next_temperature",
        "next_temperaturszene_name",
        "offset",
        "offsets",
        "operatingMode",
        "originalDuration",
        "os",
        "outs",
        "override_enabled",
        "override_mode",
        "override_off_value",
        "override_on_value",
        "override_until",
        "ownSchedule",
        "perm_solltemperatur",
        "permanentSetpoint",
        "planned",
        "plannedChange",
        "priority",
        "raeume",
        "raum",
        "raumtemperatursensor",
        "regelungs",
        "remainingSeconds",
        "remainingTime",
        "remaining_time",
        "repo",
        "result_text",
        "roomIcon",
        "roomId",
        "roomName",
        "rooms",
        "running",
        "sceneControl",
        "scenes",
        "schema_version",
        "secondsToStart",
        "sensoren",
        "sensors",
        "services-paket",
        "setpoint",
        "show_details",
        "show_formula_result_selection",
        "show_formula_selection",
        "show_in_menu",
        "show_result_selection",
        "show_sensors_result_selection",
        "smartTiming",
        "soll",
        "solltemperatur",
        "start",
        "startLabel",
        "sw-date",
        "targetTemperature",
        "temperatur",
        "temperature",
        "temperatureState",
        "text",
        "time",
        "timer",
        "totalOffset",
        "total_offset",
        "ui",
        "unassignedReturnSensors",
        "use_offsets",
        "user_variables",
        "value",
        "variables_details",
        "verbose_name",
        "vorlauftemperaturregelung",
        "wert",
        "zeit",
        "zustand",
    }
)


def load(path: Path) -> tuple[bytes, Any]:
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig", errors="replace")
    try:
        return raw, json.loads(text)
    except (ValueError, RecursionError):
        return raw, None


def key_label(key: str) -> str:
    if key in KNOWN_KEYS:
        return key
    return "<" + hashlib.sha256(key.encode("utf-8", "surrogatepass")).hexdigest()[:6] + ">"


def kind(value: Any) -> str:
    if isinstance(value, dict):
        return f"Objekt({len(value)})"
    if isinstance(value, list):
        return f"Liste({len(value)})"
    if isinstance(value, str):
        return f"Text({len(value)})"
    return json.dumps(value)


def diff(a: Any, b: Any, path: str, out: list[str]) -> None:
    if type(a) is not type(b) and not (
        isinstance(a, (int, float))
        and isinstance(b, (int, float))
        and not isinstance(a, bool)
        and not isinstance(b, bool)
    ):
        out.append(f"{path or '/'}: Typ {kind(a)} -> {kind(b)}")
        return
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b), key=str):
            p = f"{path}/{key_label(str(k))}"
            if k not in b:
                out.append(f"{p}: nur in Referenz ({kind(a[k])})")
            elif k not in a:
                out.append(f"{p}: nur in Vergleich ({kind(b[k])})")
            else:
                diff(a[k], b[k], p, out)
    elif isinstance(a, list):
        if len(a) != len(b):
            out.append(f"{path or '/'}: Listenlänge {len(a)} -> {len(b)}")
        for i, (x, y) in enumerate(zip(a, b, strict=False)):
            diff(x, y, f"{path}[{i}]", out)
    elif isinstance(a, str):
        if a != b:
            out.append(f"{path}: Text unterschiedlich")
    elif a != b:
        out.append(f"{path}: {json.dumps(a)} -> {json.dumps(b)}")


def summary(data: Any) -> str:
    """Grobe Struktur: Anzahl Etagen/Räume, Haus- und Raum-IDs (nur Zahlen)."""
    if not isinstance(data, list):
        return kind(data)
    floors = len(data)
    room_ids: list[int] = []
    for floor in data:
        if isinstance(floor, dict):
            for rooms_key in ("raeume", "rooms"):
                rooms = floor.get(rooms_key)
                if not isinstance(rooms, list):
                    continue
                for room in rooms:
                    if isinstance(room, dict) and isinstance(room.get("id"), int):
                        room_ids.append(room["id"])
    return f"{floors} Etage(n), {len(room_ids)} Räume, Raum-IDs {sorted(room_ids)}"


def load_or_exit(path: Path) -> tuple[bytes, Any]:
    """Datei laden; bei Lesefehlern nur den Dateinamen nennen und mit 2 beenden."""
    try:
        return load(path)
    except OSError:
        print(f"Datei fehlt oder ist nicht lesbar: {path.name}", file=sys.stderr)
        sys.exit(2)


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit("Aufruf: python compare_live.py REFERENZ DATEI [DATEI ...]")
    ref_path = Path(sys.argv[1])
    ref_raw, ref = load_or_exit(ref_path)
    print(
        f"Referenz {ref_path.name}: {len(ref_raw)} Bytes, "
        f"{'JSON' if ref is not None else 'kein JSON'}; {summary(ref)}"
    )
    for name in sys.argv[2:]:
        path = Path(name)
        raw, data = load_or_exit(path)
        print()
        print(
            f"== {path.name}: {len(raw)} Bytes, {'JSON' if data is not None else 'kein JSON'}; "
            f"{summary(data)}"
        )
        if raw == ref_raw:
            print("   Bytes identisch.")
            continue
        if data is None or ref is None:
            print("   Nicht vergleichbar (mindestens eine Datei ist kein JSON).")
            continue
        out: list[str] = []
        try:
            diff(ref, data, "", out)
        except RecursionError:
            print("   Nicht vergleichbar (zu tief verschachtelt).")
            continue
        if not out:
            print("   JSON identisch (nur Formatierung unterschiedlich).")
            continue
        print(f"   {len(out)} Unterschied(e):")
        for line in out[:MAX_LINES]:
            print("   " + line)
        if len(out) > MAX_LINES:
            print(f"   ... und {len(out) - MAX_LINES} weitere")


if __name__ == "__main__":
    main()
