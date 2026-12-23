#!/usr/bin/env python3
"""
compare_live.py - zwei Controme-Antworten vergleichen, ohne Inhalte preiszugeben.

Nur Python-Standardbibliothek. Läuft auf dem Maintainer-PC, nicht im Dev-Container oder in CI.

    python compare_live.py live_temps.json live_temps_haus99.txt
    python compare_live.py live_rd_ok.json live_rd_haus99.txt live_rd_ohne.txt

Die erste Datei ist die Referenz, jede weitere wird mit ihr verglichen.

Ausgegeben werden nur:
  * ob die Dateien identisch sind (Bytes und JSON),
  * Pfade der Unterschiede - Schlüssel nur, wenn sie wie neutrale Feldnamen aussehen
    (z. B. "raeume", "sensoren", "id"); alle anderen Schlüssel als kurzer Hash,
  * bei Zahlen und true/false/null beide Werte,
  * bei Texten nur "Text unterschiedlich" - nie der Text selbst.
Namen, MACs, Fühler-IDs und andere Texte erscheinen also nicht in der Ausgabe.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

SAFE_KEY = re.compile(r"^[A-Za-z][A-Za-z_\-]{0,40}$")
MAX_LINES = 60


def load(path: Path):
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig", errors="replace")
    try:
        return raw, json.loads(text)
    except json.JSONDecodeError:
        return raw, None


def key_label(key: str) -> str:
    if SAFE_KEY.match(key):
        return key
    return "<" + hashlib.sha256(key.encode()).hexdigest()[:6] + ">"


def kind(value) -> str:
    if isinstance(value, dict):
        return f"Objekt({len(value)})"
    if isinstance(value, list):
        return f"Liste({len(value)})"
    if isinstance(value, str):
        return f"Text({len(value)})"
    return json.dumps(value)


def diff(a, b, path: str, out: list[str]) -> None:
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


def summary(data) -> str:
    """Grobe Struktur: Anzahl Etagen/Räume, Haus- und Raum-IDs (nur Zahlen)."""
    if not isinstance(data, list):
        return kind(data)
    floors = len(data)
    room_ids: list = []
    for floor in data:
        if isinstance(floor, dict):
            for rooms_key in ("raeume", "rooms"):
                for room in floor.get(rooms_key) or []:
                    if isinstance(room, dict) and isinstance(room.get("id"), int):
                        room_ids.append(room["id"])
    return f"{floors} Etage(n), {len(room_ids)} Räume, Raum-IDs {sorted(room_ids)}"


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit("Aufruf: python compare_live.py REFERENZ DATEI [DATEI ...]")
    ref_path = Path(sys.argv[1])
    ref_raw, ref = load(ref_path)
    print(
        f"Referenz {ref_path.name}: {len(ref_raw)} Bytes, "
        f"{'JSON' if ref is not None else 'kein JSON'}; {summary(ref)}"
    )
    for name in sys.argv[2:]:
        path = Path(name)
        raw, data = load(path)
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
        diff(ref, data, "", out)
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
