import unittest
from app import Brief, audit_brief, campaign_plan


class BriefTests(unittest.TestCase):
    def test_empty_brief_is_not_ready(self):
        result = audit_brief(Brief())
        self.assertFalse(result["ready"])
        self.assertEqual(len(result["missing"]), 6)

    def test_complete_brief_is_ready(self):
        brief = Brief("стоматология", "https://example.test", "Новороссийск", "заявки", "100000 ₽", "форма")
        self.assertTrue(audit_brief(brief)["ready"])

    def test_plan_is_draft_only(self):
        self.assertEqual(campaign_plan(Brief())["mode"], "draft_only")


if __name__ == "__main__":
    unittest.main()
