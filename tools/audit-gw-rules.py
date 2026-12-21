"""Compare English rules from two GW dumps alongside WarOrgan roster candidates."""

import argparse
from collections import defaultdict
import html
import json
from pathlib import Path
import re
import sys


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def english(row):
    return row.get("localisations", {}).get("en", {})


def name(row):
    return english(row).get("name") or english(row).get("title") or ""


def fields(row):
    ignored = {"id", "localisations", "displayOrder", "imageUrl"}
    return {k: v for k, v in row.items() if k not in ignored} | english(row)


def snapshot(data):
    tables = ("army_rule", "detachment_rule", "rule_container", "stratagem",
              "enhancement", "datasheet_ability", "datasheet_sub_ability",
              "datasheet_rule", "wargear_rule", "wargear_ability", "allegiance_ability")
    index = {t: {r["id"]: r for r in data[t]} for t in tables + (
        "publication", "detachment", "datasheet", "rule_section", "keyword",
        "faction_keyword", "wargear_item", "wargear_item_profile")}
    links = defaultdict(lambda: defaultdict(list))

    def resolve(row, parent):
        values = {}
        for k, v in fields(row).items():
            if k == parent:
                continue
            if k.endswith("Id") and v:
                table = re.sub(r"([A-Z])", r"_\1", k[:-2]).lower()
                target = index.get(table, {}).get(v)
                if target:
                    v = [v, name(target)]
            values[k] = v
        return values

    parents = {"armyRuleId": "army_rule", "detachmentRuleId": "detachment_rule",
               "ruleContainerId": "rule_container"}
    for row in sorted(data["rule_container_component"], key=lambda r: r["displayOrder"]):
        for parent, table in parents.items():
            if row[parent]:
                links[table, row[parent]]["components"].append(
                    {k: v for k, v in fields(row).items() if k not in parents and v is not None})
    for table, parent, kind, label in (
        ("stratagem_phase", "stratagemId", "stratagem", "phases"),
        ("datasheet_datasheet_ability", "datasheetAbilityId", "datasheet_ability", "units"),
        ("army_rule_faction_keyword", "armyRuleId", "army_rule", "factions"),
    ):
        for row in data[table]:
            links[kind, row[parent]][label].append(resolve(row, parent))

    # Retain each group as a unit so AND/OR eligibility changes remain visible.
    groups = {}
    for table, rows in data.items():
        if table == "datasheet_bodyguard_group":
            parent, kind = "datasheetId", "bodyguard"
        elif table.startswith("enhancement_"):
            parent, kind = "enhancementId", "enhancement"
        else:
            continue
        for row in rows:
            if parent in row:
                item = resolve(row, parent)
                links[kind, row[parent]][table].append(item)
                if "id" in row:
                    groups[row["id"]] = item
    for table, rows in data.items():
        if table.startswith(("enhancement_", "datasheet_bodyguard_group_")):
            for row in rows:
                for k, v in row.items():
                    if k.endswith("GroupId") and v in groups:
                        groups[v].setdefault(table, []).append(resolve(row, k))
    for group in groups.values():
        for attr, members in group.items():
            if attr.startswith(("enhancement_", "datasheet_bodyguard_group_")):
                members.sort(key=str)

    result = {}
    for table in (*tables, "bodyguard"):
        for uid, row in index["datasheet" if table == "bodyguard" else table].items():
            if table == "bodyguard" and (table, uid) not in links:
                continue
            det = index["detachment"].get(row.get("detachmentId"), {})
            section = index["rule_section"].get(row.get("ruleSectionId"), {})
            unit = index["datasheet"].get(row.get("datasheetId"), {})
            pub = index["publication"].get(row.get("publicationId") or det.get("publicationId")
                                           or section.get("publicationId") or unit.get("publicationId"), {})
            record = {"name": name(row)} if table == "bodyguard" else fields(row)
            for field, items in links[table, uid].items():
                record[field] = items if field == "components" else sorted(items, key=str)
            result[table, uid] = dict(publication=name(pub), detachment=name(det),
                                      unit=name(unit), section=name(section), data=record)
    return result


def align_rules(old, new):
    """Pair regenerated IDs only for a unique rule on the same datasheet."""
    def identities(snapshot):
        grouped = defaultdict(list)
        for ref, entry in snapshot.items():
            if ref[0] == "datasheet_rule":
                row = entry["data"]
                grouped[row["datasheetId"], row["name"]].append(ref)
        return grouped

    previous, current = identities(old), identities(new)
    for identity in previous.keys() & current.keys():
        if len(previous[identity]) == len(current[identity]) == 1:
            left, right = previous[identity][0], current[identity][0]
            if left not in new and right not in old:
                old[right] = old.pop(left)


def key(text):
    text = re.sub(r"(?i)\s*\((upgrade|one per army|aura|psychic|aura, psychic)\)", "", text)
    return re.sub(r"[^a-z0-9]", "", text.lower())


def candidates(root):
    records = defaultdict(list)

    def add(kind, scope, row, title, source):
        records[kind, key(scope), key(title)].append([source, row])

    core = read(root / "DataSetDefinition.json")
    for s in core["CoreStratagems"]:
        add("stratagem", "", s, s["Name"], "Core")
    for field in ("CoreAbilities", "WeaponAbilities"):
        for rule in core[field]:
            add("ability", "", rule, rule["Regex"], field)
    for path in sorted((root / "Rosters").glob("*.json")):
        roster = read(path)
        for rule in roster.get("ArmyRules") or []:
            add("army_rule", "", rule, rule["Title"], path.stem)
        for det in roster.get("Detachments") or []:
            if det.get("Rule"):
                add("detachment_rule", det["Name"], det["Rule"], det["Rule"]["Title"], path.stem)
            for kind, field in (("stratagem", "Stratagems"), ("enhancement", "Enhancements")):
                for row in det.get(field) or []:
                    add(kind, det["Name"], row, row["Name"], path.stem)
        for unit in roster["Units"]:
            source = path.stem + "/" + unit["DisplayName"]
            if unit.get("LeaderInfo"):
                add("bodyguard", "", unit["LeaderInfo"], unit["DisplayName"], source)
            for rule in unit.get("UnitAbilities") or []:
                add("ability", "", rule, rule["Title"], source)
    return records


def lookup(kind, context, before, title, records):
    category = kind if kind in ("army_rule", "detachment_rule", "stratagem",
                                "enhancement", "bodyguard") else "ability"
    if kind == "datasheet_rule" and title in ("Leader", "Support"):
        return records.get(("bodyguard", "", key(context["unit"])), [])
    matches = records.get((category, key(context["detachment"]), key(title)), []) if title else []
    prior = before.get("data", {}).get("name")
    if not matches and prior:
        matches = records.get((category, key(before["detachment"]), key(prior)), [])
    if kind == "army_rule":
        faction = key(context["publication"].split(": ")[-1])
        faction = {"imperialagents": "agentsoftheimperium"}.get(faction, faction)
        matches = [m for m in matches if key(m[0]) == faction]
        if not matches:
            matches = records.get(("ability", "", key(title)), [])
    if kind in ("datasheet_rule", "datasheet_ability"):
        units = {key(u["datasheetId"][1]) for u in context["data"].get("units", [])}
        if context["unit"]:
            units.add(key(context["unit"]))
        matches = [m for m in matches if "/" not in m[0] or
                   key(m[0].partition("/")[2]).removesuffix("s") in
                   {u.removesuffix("s") for u in units}]
    return matches


def normal(text):
    plain = html.unescape(re.sub(r"<[^>]*>", "", str(text if text is not None else "")))
    plain = re.sub(r"(?m)^\s*[-■▪] ", "", plain)
    return re.sub(r"[^\w+\-]", "", plain.replace("‑", "-").lower())


def checks(kind, changed, old, new, matches):
    if not new:
        return ["removed"]
    if not matches:
        return ["no name match"]
    flags = []
    mapping = {"cpCost": "CPCost", "basePointsCost": "Cost", "effectRules": "Effect",
               "targetRules": "Target", "whenRules": "When", "restrictionRules": "Restrictions",
               "secondaryEffect": "Effect", "rules": "Description" if kind == "enhancement" else "Text"}
    for source, candidate in matches:
        for field in changed:
            if field == "components":
                parts = [part for part in new.get(field, []) if part not in old.get(field, [])]
                text = normal(candidate.get("Text") or candidate.get("Description"))
                if not parts or any(normal(part.get(k)) not in text for part in parts
                                    for k in ("textContent", "trigger", "effect")):
                    flags.append(f"{source} / review components")
            elif field in mapping:
                actual = normal(candidate.get(mapping[field]))
                expected = normal(new.get(field))
                if field in ("cpCost", "basePointsCost"):
                    different = actual != expected
                else:
                    different = not expected or expected not in actual
                if different:
                    stale = normal(old.get(field))
                    state = "old value" if stale and stale in actual else "review"
                    flags.append(f"{source} / {field} / {state}")
    manual = [f for f in changed if f not in mapping and f not in ("components", "lore")]
    if manual:
        flags.append("review " + ", ".join(manual))
    return flags


def compare(old, new, records):
    align_rules(old, new)
    for kind, uid in sorted(old.keys() | new.keys()):
        before = old.get((kind, uid), {})
        after = new.get((kind, uid), {})
        if before == after:
            continue
        context = after or before
        a, b = before.get("data", {}), after.get("data", {})
        changed = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
        title = context["data"].get("name") or context["data"].get("title") or ""
        matches = lookup(kind, context, before, title, records)
        yield dict(kind=kind, id=uid, name=title, changed=changed,
                   review=checks(kind, changed, a, b, matches),
                   before=before, after=after, candidates=matches)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("current", type=Path)
    parser.add_argument("--assets", type=Path, default=Path(__file__).resolve().parents[1]
                        / "WarOrgan.Data.BuildDataset/Assets/WH40K11e")
    parser.add_argument("--summary", action="store_true", help="print a compact tab-separated review list")
    args = parser.parse_args()
    if not list((args.assets / "Rosters").glob("*.json")):
        parser.error("no roster JSON files under --assets/Rosters")
    dumps = [read(p) for p in (args.previous, args.current)]
    versions = [d["metadata"]["data_version"] for d in dumps]
    old, new = (snapshot(d["data"]) for d in dumps)
    changes = list(compare(old, new, candidates(args.assets)))
    if args.summary:
        print("kind", "context", "name", "changed", "review", sep="\t")
        for entry in changes:
            scope = entry["after"] or entry["before"]
            context = " / ".join(filter(None, (scope["publication"], scope["detachment"], scope["unit"])))
            print(entry["kind"], context, entry["name"], ", ".join(entry["changed"]),
                  " | ".join(entry["review"]), sep="\t")
        return
    json.dump(dict(versions=versions, changes=changes), sys.stdout, ensure_ascii=False, indent=2)
    print()


if __name__ == "__main__":
    main()
