#!/usr/bin/env python3
"""The member's own settings and owner list for the owner-statements skill.

    <python> scripts/settings.py                      print the settings in use (read-only)
    <python> scripts/settings.py --save '{...}'       save one or more settings (a JSON object)
    <python> scripts/settings.py --save-property '{...}'    add or change one property
    <python> scripts/settings.py --remove-property "<name>" take one property off the list
    <python> scripts/settings.py --logo <image file>  copy the member's logo in (png or jpg)

Everything lives OUTSIDE the skill folder, in ~/.solnest/owner-statements/, so no update,
repair or reinstall can touch it:

    settings.json          the company on the statements, tax and fee defaults, output folder
    owners.json            the properties and who owns each one
    logo.png / logo.jpg    the member's logo (optional; the company name prints without one)
    invoice_counter.json   every invoice number given out (written by make_statement.py)
    carryforwards.json     negative months carried to the next one (make_statement.py)
    statements/            each month's input and built data (make_statement.py)
    my-instructions.md     the member's own changes to how the skill behaves

A missing or damaged file is never an error here: the defaults are used and a warning is
printed, so a typo in a file can never look like a broken release.
Standard library only, Python 3.9+. SOLNEST_HOME=<folder> moves ~/.solnest (tests only).
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import sys
from pathlib import Path

NAME = "owner-statements"

DEFAULTS = {
    "company": {
        "name": "",               # the company name printed on every statement
        "address": "",            # one line
        "email": "",
        "phone": "",
        "website": "",
        "tax_number_label": "",   # for example "GST No." or "EIN"
        "tax_number": "",
    },
    "currency_prefix": "",        # letters before the dollar sign: "CA" prints CA$1,234.00
    "fee_tax_name": "Tax",        # the tax charged on the manager's own fees: "GST", "HST", "VAT"
    "fee_tax_rate": 0.0,          # 0.05 = 5 percent. 0 = no tax on fees, and no tax row is printed
    "default_mgmt_rate": 0.20,    # share of net rental revenue kept as the management fee
    "monthly_fee": 0.0,           # a flat monthly fee per property (0 = none)
    "monthly_fee_label": "Technical & Reporting Fee",
    "guest_tax_treatment": "withheld",   # "withheld" (the manager remits it) or "paid_to_owner"
    "ltr_mgmt_rate": 0.10,        # long-term rentals: share of base rent
    "output_dir": "",             # where PDFs are saved ("" = Documents/Owner Statements)
    "next_invoice_no": 1001,      # only used for the very first invoice
    "colors": {},                 # optional: paper, ink, accent, accent_deep, muted, faint, highlight (#RRGGBB)
}
PROPERTY_KEYS = ("name", "kind", "location", "address", "owner_name", "owner_address", "owner_email",
                 "mgmt_rate", "monthly_fee", "tenant_name", "monthly_rent", "notes")
COLOR_KEYS = ("paper", "ink", "accent", "accent_deep", "muted", "faint", "highlight")


def folder() -> Path:
    home = Path(os.environ.get("SOLNEST_HOME") or (Path.home() / ".solnest")).expanduser()
    return home / NAME


def _read(path: Path, warn: list[str]):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        warn.append(f"{path.name} could not be read ({type(e).__name__}); defaults are used and the file is left as it is")
        return None


def _num(value, low, high):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if low <= v <= high else None


def _clean(key: str, value):
    """The value if it has the right shape for this setting, else None."""
    if key == "company":
        if not isinstance(value, dict):
            return None
        return {k: str(value[k]).strip() for k in DEFAULTS["company"] if value.get(k) is not None}
    if key == "colors":
        if not isinstance(value, dict):
            return None
        return {k: v for k, v in value.items() if k in COLOR_KEYS and re.fullmatch(r"#[0-9A-Fa-f]{6}", str(v))}
    if key in ("fee_tax_rate", "default_mgmt_rate", "ltr_mgmt_rate"):
        return _num(value, 0, 1)
    if key == "monthly_fee":
        return _num(value, 0, 1e6)
    if key == "next_invoice_no":
        v = _num(value, 1, 1e9)
        return int(v) if v is not None else None
    if key == "guest_tax_treatment":
        return value if value in ("withheld", "paid_to_owner") else None
    return value.strip() if isinstance(value, str) else None


def load(warn: list[str] | None = None) -> dict:
    warn = warn if warn is not None else []
    out = json.loads(json.dumps(DEFAULTS))
    saved = _read(folder() / "settings.json", warn)
    if isinstance(saved, dict):
        for key in DEFAULTS:
            if key in saved:
                v = _clean(key, saved[key])
                if v is None:
                    warn.append(f'settings.json: "{key}" has the wrong shape; the default is used')
                elif key == "company":
                    out["company"].update(v)
                else:
                    out[key] = v
    elif saved is not None:
        warn.append("settings.json is not a JSON object; defaults are used")
    return out


def load_properties(warn: list[str] | None = None) -> list[dict]:
    warn = warn if warn is not None else []
    saved = _read(folder() / "owners.json", warn)
    rows = saved.get("properties") if isinstance(saved, dict) else None
    if saved is not None and not isinstance(rows, list):
        warn.append('owners.json has no "properties" list; it is treated as empty')
    out = []
    for row in rows or []:
        if isinstance(row, dict) and str(row.get("name") or "").strip():
            out.append(row)
    return out


def logo() -> str:
    for name in ("logo.png", "logo.jpg", "logo.jpeg"):
        p = folder() / name
        if p.is_file():
            return str(p)
    return ""


def output_dir(settings: dict) -> Path:
    if settings.get("output_dir"):
        return Path(settings["output_dir"]).expanduser()
    return Path.home() / "Documents" / "Owner Statements"


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def find_property(rows: list[dict], name: str) -> dict | None:
    want = re.sub(r"[^a-z0-9]", "", str(name).lower())
    for row in rows:
        if re.sub(r"[^a-z0-9]", "", str(row.get("name", "")).lower()) == want:
            return row
    return None


def save(changes: dict) -> list[str]:
    if not isinstance(changes, dict):
        raise SystemExit("[settings] --save needs a JSON object")
    warn: list[str] = []
    path = folder() / "settings.json"
    current = _read(path, warn)
    if path.exists() and not isinstance(current, dict):
        raise SystemExit(f"[settings] {path} is damaged. Fix or move it first; nothing was changed.")
    current = current or {}
    saved = []
    for key, value in changes.items():
        if key not in DEFAULTS:
            raise SystemExit(f'[settings] "{key}" is not a setting. Settings: {", ".join(DEFAULTS)}')
        v = _clean(key, value)
        if v is None:
            raise SystemExit(f'[settings] "{key}" has the wrong shape; nothing was changed')
        if key == "company":
            v = {**(current.get("company") if isinstance(current.get("company"), dict) else {}), **v}
        current[key] = v
        saved.append(key)
    _write(path, current)
    return saved


def save_property(row: dict) -> str:
    if not isinstance(row, dict) or not str(row.get("name") or "").strip():
        raise SystemExit('[settings] --save-property needs a JSON object with a "name"')
    unknown = [k for k in row if k not in PROPERTY_KEYS]
    if unknown:
        raise SystemExit(f'[settings] not a property field: {", ".join(unknown)}. Fields: {", ".join(PROPERTY_KEYS)}')
    if row.get("kind", "str") not in ("str", "ltr"):
        raise SystemExit('[settings] "kind" is "str" (short-term rental) or "ltr" (long-term rental)')
    for key in ("mgmt_rate",):
        if key in row and _num(row[key], 0, 1) is None:
            raise SystemExit(f'[settings] "{key}" is a share between 0 and 1, for example 0.2 for 20 percent')
    path = folder() / "owners.json"
    warn: list[str] = []
    current = _read(path, warn)
    if path.exists() and not (isinstance(current, dict) and isinstance(current.get("properties"), list)):
        raise SystemExit(f"[settings] {path} is damaged. Fix or move it first; nothing was changed.")
    rows = (current or {}).get("properties", [])
    old = find_property(rows, row["name"])
    if old is not None:
        old.update(row)
        verb = "changed"
    else:
        rows.append(row)
        verb = "added"
    _write(path, {"properties": rows})
    return verb


def remove_property(name: str) -> bool:
    path = folder() / "owners.json"
    warn: list[str] = []
    current = _read(path, warn)
    if not (isinstance(current, dict) and isinstance(current.get("properties"), list)):
        return False
    rows = current["properties"]
    hit = find_property(rows, name)
    if hit is None:
        return False
    rows.remove(hit)
    _write(path, {"properties": rows})
    return True


def set_logo(src: str) -> Path:
    p = Path(src).expanduser()
    ext = p.suffix.lower()
    if not p.is_file() or ext not in (".png", ".jpg", ".jpeg"):
        raise SystemExit("[settings] the logo must be a .png or .jpg file that exists")
    folder().mkdir(parents=True, exist_ok=True)
    for old in ("logo.png", "logo.jpg", "logo.jpeg"):
        (folder() / old).unlink(missing_ok=True)
    dest = folder() / ("logo" + ext)
    shutil.copyfile(p, dest)
    return dest


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Show or save the owner-statements settings.")
    ap.add_argument("--save", metavar="JSON")
    ap.add_argument("--save-property", metavar="JSON")
    ap.add_argument("--remove-property", metavar="NAME")
    ap.add_argument("--logo", metavar="FILE")
    args = ap.parse_args()
    try:
        if args.save:
            print(f"[settings] saved: {', '.join(sorted(save(json.loads(args.save))))}")
        if args.save_property:
            row = json.loads(args.save_property)
            print(f"[settings] property {save_property(row)}: {row.get('name')}")
    except ValueError as e:
        print(f"[settings] that was not valid JSON ({e}); nothing was changed", file=sys.stderr)
        return 2
    if args.remove_property:
        done = remove_property(args.remove_property)
        print(f"[settings] property {'removed' if done else 'not found'}: {args.remove_property}")
    if args.logo:
        print(f"[settings] logo saved: {set_logo(args.logo)}")

    warn: list[str] = []
    settings = load(warn)
    rows = load_properties(warn)
    for w in warn:
        print(f"[settings] warning: {w}", file=sys.stderr)
    print(json.dumps({
        "folder": str(folder()),
        "first_run": not settings["company"]["name"],
        "settings": settings,
        "logo": logo() or None,
        "properties": rows,
        "output_dir": str(output_dir(settings)),
        "my_instructions": str(folder() / "my-instructions.md"),
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
