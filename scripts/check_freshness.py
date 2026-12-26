"""
Freshness check — is the latest expected IFS / FFN report in the inventory?

IFS publishes the report of month M from the ~15th of M+1;
FFN publishes month M during M+1. A month is "expected" once the 20th of
M+1 has passed.

Usage:
    python scripts/check_freshness.py [--markdown out.md]

Exit code 0 = up to date, 3 = at least one source late (markdown body written
for a GitHub issue).
"""
import json, sys, argparse
from pathlib import Path
from datetime import date

ROOT = Path(__file__).resolve().parent.parent


def expected_month(today: date) -> str:
    """Latest month M whose 20th of M+1 is <= today."""
    y, m = today.year, today.month  # candidate M+1
    if today.day < 20:
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    # (y, m) is now M+1 → M is the month before
    m -= 1
    if m == 0:
        y, m = y - 1, 12
    return f"{y}-{m:02d}"


def latest(inventory_path: Path) -> str | None:
    if not inventory_path.exists():
        return None
    reps = json.loads(inventory_path.read_text(encoding="utf-8")).get("reports", [])
    if not reps:
        return None
    r = max(reps, key=lambda x: (x["year"], x["month_num"]))
    return f"{r['year']}-{r['month_num']:02d}"


def latest_jrc(inventory_path: Path) -> str | None:
    if not inventory_path.exists():
        return None
    reps = json.loads(inventory_path.read_text(encoding="utf-8")).get("reports", [])
    return max((r["months"][-1] for r in reps if r.get("pdf_url")), default=None)


def dataset_end(path: Path) -> str | None:
    """Last month actually present in a built dataset (YYYY-MM), or None."""
    if not path.exists():
        return None
    try:
        dr = json.loads(path.read_text(encoding="utf-8")).get("date_range") or {}
        return dr.get("end")
    except Exception:
        return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--markdown", help="Write a GitHub issue body here when late")
    parser.add_argument("--today", help="Override today's date (YYYY-MM-DD), for tests")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    today = date.fromisoformat(args.today) if args.today else date.today()
    exp = expected_month(today)
    ifs = latest(ROOT / "data" / "inventory.json")
    ffn = latest(ROOT / "data" / "inventory_ffn.json")
    inv = {"IFS": ifs, "FFN": ffn}
    late = {name: got for name, got in inv.items() if got is None or got < exp}
    # JRC publishes later and sometimes covers two months: 2 extra months of tolerance
    jrc = latest_jrc(ROOT / "data" / "inventory_jrc.json")
    inv["JRC"] = jrc
    y, m = map(int, exp.split("-"))
    m -= 2
    if m <= 0:
        y, m = y - 1, m + 12
    if jrc is None or jrc < f"{y}-{m:02d}":
        late["JRC"] = jrc

    # A month discovered but not extracted is as missing as a month not
    # published: compare the inventories with the datasets actually served.
    # (A failed download used to pass this check while the site lagged behind.)
    built = {
        "IFS": dataset_end(ROOT / "data" / "dataset.json"),
        "FFN": dataset_end(ROOT / "data" / "dataset_ffn.json"),
        "JRC": dataset_end(ROOT / "data" / "dataset_jrc.json"),
    }
    stale = {k: (inv[k], built[k]) for k in inv if inv[k] and built[k] and built[k] < inv[k]}

    print(f"Expected latest month: {exp} | IFS: {ifs} | FFN: {ffn} | JRC: {jrc}")
    print(f"Built datasets:        IFS {built['IFS']} | FFN {built['FFN']} | JRC {built['JRC']}")
    if not late and not stale:
        print("Up to date.")
        return 0

    rows = dict(late)
    for k, (discovered, _built) in stale.items():
        rows.setdefault(k, discovered)
    lines = [
        f"Le dernier rapport attendu est **{exp}** (vérification du {today.isoformat()}).",
        "",
        "| Source | Dernier mois disponible |",
        "|---|---|",
    ] + [f"| {k} | {v or 'aucun'} |" for k, v in rows.items()]
    if stale:
        lines += [
            "",
            "### Rapport découvert mais non extrait",
            "Le rapport est bien listé par la source mais il est absent du dataset publié : le téléchargement ou l'extraction a échoué (rate-limiting EC, mise en page du PDF modifiée…).",
            "",
            "| Source | Dernier mois extrait | Dernier mois découvert |",
            "|---|---|---|",
        ] + [f"| {k} | {v[1]} | {v[0]} |" for k, v in stale.items()]
    if "IFS" in late:
        lines += [
            "",
            "### Rapport IFS Trend Risk introuvable automatiquement",
            "IFS diffuse le rapport par newsletter aux membres de son réseau ; l'URL publique ne suit pas toujours le même nom de fichier.",
            "",
            "**Pour l'ajouter à la main (2 clics) :**",
            "1. Onglet **Actions** → *Monthly Food Risk Intelligence Update* → **Run workflow**",
            f"2. Renseigner `ifs_month` = `{exp}` et `ifs_url` = lien du PDF (reçu par newsletter ou trouvé sur le site IFS), puis **Run**.",
            "",
            "Le lien est mémorisé dans `data/manual_sources.json` ; les données et le site sont régénérés automatiquement.",
        ]
    if "FFN" in late:
        lines += [
            "",
            "### Rapport FFN non publié",
            "Vérifier https://food.ec.europa.eu/food-safety/acn/ffn-monthly_en — le format des liens a peut-être changé.",
        ]
    if "JRC" in late:
        lines += [
            "",
            "### Rapport JRC Food Fraud Monthly en retard",
            "Vérifier https://knowledge-for-policy.ec.europa.eu/jrc-food-fraud-monthly-report_en — la page de liste ou le nom des PDF a peut-être changé.",
        ]
    lines += ["", "_Issue ouverte automatiquement ; elle sera fermée dès que les données seront à jour._"]
    if args.markdown:
        Path(args.markdown).write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
