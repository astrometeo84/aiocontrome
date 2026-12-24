"""Tests for scripts/compare_live.py (exists only in aiocontrome).

Standard library and pytest only. All names, MACs and sensor IDs in this file are invented.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "compare_live.py"
_FIXTURES = Path(__file__).resolve().parent / "fixtures"
_API_SKILL = _SCRIPT.parents[1] / ".claude" / "skills" / "controme-api" / "SKILL.md"

# Invented identifiers. The first two consist of letters only and look like field names.
SECRETS = [
    "Wohnzimmer",
    "aabbccddeeff",
    "Bad Obergeschoss",
    "Küche",
    "Erika Beispiel",
    "02:00:00:aa:bb:cc",
    "28_00_00_0a_bc_de_f0",
    "RT-00c0ffee",
]


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("compare_live", _SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


compare = _load_script()


def _hash(key: str) -> str:
    return "<" + hashlib.sha256(key.encode()).hexdigest()[:6] + ">"


def _write(path: Path, data: Any) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _run(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], *files: Path
) -> list[str]:
    """Run main() on the files and return the lines of stdout; stderr must stay empty."""
    monkeypatch.setattr(sys, "argv", ["compare_live.py", *map(str, files)])
    compare.main()
    captured = capsys.readouterr()
    assert captured.err == ""
    return captured.out.splitlines()


def _compare(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    ref: Any,
    other: Any,
) -> list[str]:
    """Compare two JSON values; return the lines below the header of the second file."""
    lines = _run(
        monkeypatch, capsys, _write(tmp_path / "a.json", ref), _write(tmp_path / "b.json", other)
    )
    assert lines[0].startswith("Referenz a.json: ")
    assert lines[1] == ""
    assert lines[2].startswith("== b.json: ")
    return lines[3:]


# --- nothing private in the output ----------------------------------------------------------------


@pytest.mark.parametrize("secret", SECRETS)
@pytest.mark.parametrize(
    ("ref", "other", "expected"),
    [
        pytest.param({"name": "{s}"}, {"name": "x"}, "/name: Text unterschiedlich", id="text"),
        pytest.param({"name": "x"}, {"name": "{s}"}, "/name: Text unterschiedlich", id="text-new"),
        pytest.param(["{s}"], ["x"], "[0]: Text unterschiedlich", id="text-in-list"),
        pytest.param("{s}", "x", ": Text unterschiedlich", id="text-top-level"),
        pytest.param({"id": "{s}"}, {"id": 1}, "/id: Typ Text({n}) -> 1", id="type-from-text"),
        pytest.param({"id": None}, {"id": "{s}"}, "/id: Typ null -> Text({n})", id="type-to-text"),
        pytest.param({"name": "{s}"}, {}, "/name: nur in Referenz (Text({n}))", id="value-gone"),
        pytest.param({}, {"name": "{s}"}, "/name: nur in Vergleich (Text({n}))", id="value-added"),
        pytest.param({"{s}": 1}, {}, "/{h}: nur in Referenz (1)", id="key-gone"),
        pytest.param({}, {"{s}": 1}, "/{h}: nur in Vergleich (1)", id="key-added"),
        pytest.param({"{s}": 1}, {"{s}": 2}, "/{h}: 1 -> 2", id="key-number"),
        pytest.param({"{s}": 1}, {"{s}": []}, "/{h}: Typ 1 -> Liste(0)", id="key-type"),
        pytest.param({"{s}": [1]}, {"{s}": []}, "/{h}: Listenlänge 1 -> 0", id="key-list"),
        pytest.param(
            {"raeume": [{"{s}": {"id": 1}}]},
            {"raeume": [{"{s}": {"id": 2}}]},
            "/raeume[0]/{h}/id: 1 -> 2",
            id="key-nested",
        ),
    ],
)
def test_private_text_never_printed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    secret: str,
    ref: Any,
    other: Any,
    expected: str,
) -> None:
    def fill(value: Any) -> Any:
        if isinstance(value, dict):
            return {fill(k): fill(v) for k, v in value.items()}
        if isinstance(value, list):
            return [fill(v) for v in value]
        return value.replace("{s}", secret) if isinstance(value, str) else value

    lines = _run(
        monkeypatch,
        capsys,
        _write(tmp_path / "a.json", fill(ref)),
        _write(tmp_path / "b.json", fill(other)),
    )
    expected = expected.replace("{h}", _hash(secret)).replace("{n}", str(len(secret)))
    assert lines[3:] == ["   1 Unterschied(e):", f"   {expected}"]
    assert secret.lower() not in "\n".join(lines).lower()


def test_private_text_not_printed_from_non_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    text = tmp_path / "b.txt"
    text.write_text("<html>" + " ".join(SECRETS), encoding="utf-8")
    output = "\n".join(_run(monkeypatch, capsys, text, _write(tmp_path / "a.json", SECRETS)))
    assert "Nicht vergleichbar" in output
    for secret in SECRETS:
        assert secret.lower() not in output.lower()


def test_known_keys_are_exactly_the_documented_field_names() -> None:
    """Fixture keys made of letters, "_" and "-" stay readable; nothing undocumented is added."""
    field_name = re.compile(r"[A-Za-z][A-Za-z_\-]{0,40}")
    found: set[str] = set()

    def collect(value: Any) -> None:
        if isinstance(value, dict):
            found.update(k for k in value if field_name.fullmatch(k))
            for item in value.values():
                collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    for path in _FIXTURES.rglob("*.json"):
        collect(json.loads(path.read_text(encoding="utf-8-sig")))
    assert "raeume" in found
    assert found - compare.KNOWN_KEYS == set()
    skill = _API_SKILL.read_text(encoding="utf-8")
    assert {key for key in compare.KNOWN_KEYS - found if f'"{key}"' not in skill} == set()


def test_key_that_is_not_valid_unicode_is_hashed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lines = _compare(tmp_path, monkeypatch, capsys, {"\ud800": 1}, {})
    assert re.fullmatch(r"   /<[0-9a-f]{6}>: nur in Referenz \(1\)", lines[1])


# --- comparison -----------------------------------------------------------------------------------


def test_identical_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _compare(tmp_path, monkeypatch, capsys, [{"id": 1}], [{"id": 1}]) == [
        "   Bytes identisch."
    ]


def test_identical_json_with_other_formatting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    a = tmp_path / "a.json"
    b = tmp_path / "b.json"
    a.write_text('{"id": 1, "wert": 2}', encoding="utf-8")
    b.write_text('{ "wert": 2,\n "id": 1 }', encoding="utf-8-sig")
    assert _run(monkeypatch, capsys, a, b)[3:] == [
        "   JSON identisch (nur Formatierung unterschiedlich)."
    ]


@pytest.mark.parametrize(
    ("ref", "other", "expected"),
    [
        pytest.param({"soll": 20}, {"soll": 21.5}, ["/soll: 20 -> 21.5"], id="number"),
        pytest.param({"active": True}, {"active": False}, ["/active: true -> false"], id="bool"),
        pytest.param({"wert": 1}, {"wert": True}, ["/wert: Typ 1 -> true"], id="int-to-bool"),
        pytest.param({"wert": 1.5}, {"wert": None}, ["/wert: Typ 1.5 -> null"], id="to-null"),
        pytest.param({"wert": {}}, {"wert": [1]}, ["/wert: Typ Objekt(0) -> Liste(1)"], id="type"),
        pytest.param([], {}, ["/: Typ Liste(0) -> Objekt(0)"], id="type-top-level"),
        pytest.param([1, 2], [3], ["/: Listenlänge 2 -> 1", "[0]: 1 -> 3"], id="list-length"),
        pytest.param(
            {"soll": 1, "id": 5},
            {"haus": {"id": 1}, "id": 5},
            ["/haus: nur in Vergleich (Objekt(1))", "/soll: nur in Referenz (1)"],
            id="missing-keys",
        ),
    ],
)
def test_differences(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    ref: Any,
    other: Any,
    expected: list[str],
) -> None:
    assert _compare(tmp_path, monkeypatch, capsys, ref, other) == [
        f"   {len(expected)} Unterschied(e):",
        *(f"   {line}" for line in expected),
    ]


def test_equal_int_and_float_are_no_difference(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _compare(tmp_path, monkeypatch, capsys, {"soll": 20}, {"soll": 20.0}) == [
        "   JSON identisch (nur Formatierung unterschiedlich)."
    ]


@pytest.mark.parametrize(
    ("count", "tail"),
    [(60, "   [59]: 0 -> 1"), (61, "   ... und 1 weitere"), (75, "   ... und 15 weitere")],
)
def test_at_most_60_differences_listed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    count: int,
    tail: str,
) -> None:
    lines = _compare(tmp_path, monkeypatch, capsys, [0] * count, [1] * count)
    assert lines[0] == f"   {count} Unterschied(e):"
    assert [line for line in lines if " -> " in line] == [f"   [{i}]: 0 -> 1" for i in range(60)]
    assert lines[-1] == tail


@pytest.mark.parametrize(
    "content", [b"<html></html>", b"", b"\xff\xfe\x00", b"[" * 200_000, b"9" * 5000]
)
@pytest.mark.parametrize("broken_first", [True, False])
def test_not_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    content: bytes,
    broken_first: bool,
) -> None:
    broken = tmp_path / "broken.txt"
    broken.write_bytes(content)
    good = _write(tmp_path / "good.json", {"id": 1})
    files = (broken, good) if broken_first else (good, broken)
    lines = _run(monkeypatch, capsys, *files)
    assert f"broken.txt: {len(content)} Bytes, kein JSON; null" in "\n".join(lines)
    assert lines[3:] == ["   Nicht vergleichbar (mindestens eine Datei ist kein JSON)."]


def test_too_deeply_nested_json(tmp_path: Path) -> None:
    depth = 3000
    files = [tmp_path / "a.json", tmp_path / "b.json"]
    for i, path in enumerate(files):
        path.write_text("[" * depth + str(i) + "]" * depth, encoding="utf-8")
    result = _process(*files)
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.splitlines()[3:] == ["   Nicht vergleichbar (zu tief verschachtelt)."]


def test_header_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    a = tmp_path / "a.json"
    b = tmp_path / "b.json"
    a.write_bytes(b'[{"raeume": [{"id": 7}]}]')
    b.write_bytes(b'{"error": "x"}')
    assert _run(monkeypatch, capsys, a, b)[:3] == [
        "Referenz a.json: 25 Bytes, JSON; 1 Etage(n), 1 Räume, Raum-IDs [7]",
        "",
        "== b.json: 14 Bytes, JSON; Objekt(1)",
    ]


def test_every_file_is_compared_with_the_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    files = [_write(tmp_path / f"{i}.json", {"id": i}) for i in (1, 2, 3)]
    lines = _run(monkeypatch, capsys, *files)
    assert [line for line in lines if " -> " in line] == ["   /id: 1 -> 2", "   /id: 1 -> 3"]


# --- summary --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ([], "0 Etage(n), 0 Räume, Raum-IDs []"),
        (
            [{"raeume": [{"id": 3}, {"id": 1}]}, {"rooms": [{"id": 2}]}],
            "2 Etage(n), 3 Räume, Raum-IDs [1, 2, 3]",
        ),
        ([{"raeume": 5}], "1 Etage(n), 0 Räume, Raum-IDs []"),
        ([{"raeume": True, "rooms": 1.5}], "1 Etage(n), 0 Räume, Raum-IDs []"),
        ([{"raeume": "Wohnzimmer"}], "1 Etage(n), 0 Räume, Raum-IDs []"),
        ([{"raeume": {"id": 1}}, None, 7], "3 Etage(n), 0 Räume, Raum-IDs []"),
        (
            [{"raeume": [None, 4, {"id": "Bad"}, {}, {"id": 9}]}],
            "1 Etage(n), 1 Räume, Raum-IDs [9]",
        ),
        ({"error": "x"}, "Objekt(1)"),
        ("Wohnzimmer", "Text(10)"),
        (None, "null"),
    ],
)
def test_summary_survives_any_structure(data: Any, expected: str) -> None:
    assert compare.summary(data) == expected


# --- exit codes -----------------------------------------------------------------------------------


def _process(*args: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(_SCRIPT), *map(str, args)],
        capture_output=True,
        encoding="utf-8",
        check=False,
    )


def test_exit_0_with_and_without_differences(tmp_path: Path) -> None:
    a = _write(tmp_path / "a.json", {"id": 1})
    b = _write(tmp_path / "b.json", {"id": 2})
    for files in ((a, a), (a, b)):
        result = _process(*files)
        assert (result.returncode, result.stderr) == (0, "")


@pytest.mark.parametrize("count", [0, 1])
def test_exit_1_with_too_few_arguments(tmp_path: Path, count: int) -> None:
    result = _process(*[_write(tmp_path / "a.json", {})] * count)
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == "Aufruf: python compare_live.py REFERENZ DATEI [DATEI ...]\n"


@pytest.mark.parametrize("bad_first", [True, False])
@pytest.mark.parametrize("is_folder", [False, True], ids=["missing", "folder"])
def test_exit_2_if_a_file_cannot_be_read(tmp_path: Path, bad_first: bool, is_folder: bool) -> None:
    good = _write(tmp_path / "good.json", {})
    bad = tmp_path / "private-folder" / "bad.json"
    if is_folder:
        bad.mkdir(parents=True)
    result = _process(*((bad, good) if bad_first else (good, bad)))
    assert result.returncode == 2
    assert result.stderr == "Datei fehlt oder ist nicht lesbar: bad.json\n"
    assert "private-folder" not in result.stdout
    assert str(tmp_path) not in result.stdout
