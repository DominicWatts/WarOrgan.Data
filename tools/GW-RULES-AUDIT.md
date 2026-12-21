# Audit a GW rules update

Use `audit-gw-rules.py` to compare two GW dumps against the WarOrgan checkout. Use Python 3.10 or newer from the repository root. The report contains source text, so keep it outside Git.

```sh
python3 tools/audit-gw-rules.py GWSource/995/dump.json GWSource/1008/dump.json --summary > /tmp/gw-review.tsv
python3 tools/audit-gw-rules.py GWSource/995/dump.json GWSource/1008/dump.json > /tmp/gw-review.json
python3 tools/test_audit_gw_rules.py
```

For the next update, substitute the previous and new snapshots in that order. In a worktree, pass absolute paths to the cached dumps. Use `--assets PATH` to compare against another WH40K11e directory containing DataSetDefinition.json and Rosters.

## Review the results

1. Check the JSON `versions` and scan the TSV by category. Each row represents a changed GW record. Unchanged records are outside the comparison. The script joins English components to army, detachment and core rules, preserves component order and groups enhancement and bodyguard eligibility. It pairs regenerated datasheet rule IDs only when the same unit and rule name are unique in both snapshots.
2. Inspect `before`, `after`, `changed`, `candidates` and `review` in JSON. Candidate pairs give the roster or unit and its current record. Text checks ignore formatting and use substring matching. A blank review field cannot certify correctness. Check the faction, unit variants, aliases, split text and copied rules, especially when a title changed or several candidates appear.
3. Check stratagem CP, timing, targets, effects and restrictions. Compare enhancement cost, type and keyword groups with roster eligibility. Inspect changed ability assignments and both written and structured Leader or Support lists. Review universal updates against **all** relevant stratagems and abilities, even those with unchanged GW records.
4. Check newer faction packs, existing issues and owner decisions before filing a task. Combat Patrol, event material and general rules may have no dataset equivalent. Keep conflicting sources explicit.

This read-only report covers rules. It does not audit full unit points, weapon profiles, FAQs or model selection logic. It never edits rosters or files issues.
