"""Regression checks using small synthetic GW records."""

from pathlib import Path
import runpy
import unittest

audit = runpy.run_path(str(Path(__file__).with_name("audit-gw-rules.py")))


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.data = {key: [] for key in """
            army_rule detachment_rule rule_container stratagem enhancement
            datasheet_ability datasheet_sub_ability datasheet_rule wargear_rule
            wargear_ability allegiance_ability publication detachment datasheet
            rule_section keyword faction_keyword wargear_item wargear_item_profile
            rule_container_component stratagem_phase datasheet_datasheet_ability
            army_rule_faction_keyword
        """.split()}

    def changes(self, old):
        return list(audit["compare"](old, audit["snapshot"](self.data), {}))

    def test_component_change_without_parent_change(self):
        self.data["army_rule"] = [{"id": "a", "localisations": {"en": {"name": "Walker"}}}]
        self.data["datasheet_ability"] = [{"id": "a"}]
        row = dict(id="x", armyRuleId="a", detachmentRuleId=None, ruleContainerId=None,
                   displayOrder=1, localisations={"en": {"textContent": "old"}})
        self.data["rule_container_component"] = [row]
        old = audit["snapshot"](self.data)
        row["id"] = "y"
        self.assertEqual(self.changes(old), [])
        row["localisations"]["en"]["textContent"] = "new"
        change, = self.changes(old)
        self.assertEqual((change["kind"], change["changed"]), ("army_rule", ["components"]))

    def test_regenerated_datasheet_rules(self):
        row = dict(id="x", datasheetId="u", localisations={"en": {"name": "Leader", "rules": "A"}})
        self.data["datasheet_rule"] = [row]
        old = audit["snapshot"](self.data)
        row["id"] = "y"
        self.assertEqual(self.changes(old), [])
        row["localisations"]["en"]["rules"] = "B"
        change, = self.changes(old)
        self.assertEqual(change["changed"], ["rules"])

    def test_eligibility_group_membership(self):
        self.data["enhancement"] = [{"id": "e"}]
        self.data["enhancement_required_keyword_group"] = [dict(id="g", enhancementId="e")]
        member = dict(enhancementRequiredKeywordGroupId="g", keywordId="a")
        self.data["enhancement_required_keyword_group_keyword"] = [member]
        old = audit["snapshot"](self.data)
        member["keywordId"] = "b"
        change, = self.changes(old)
        self.assertEqual(change["changed"], ["enhancement_required_keyword_group"])

    def test_cost_and_timing(self):
        flags = audit["checks"]("stratagem", ["cpCost", "key"], {"cpCost": "1"},
                                {"cpCost": "2", "key": "eitherPlayer"}, [["Roster", {"CPCost": 1}]])
        self.assertEqual(flags, ["Roster / cpCost / old value", "review key"])


if __name__ == "__main__":
    unittest.main()
