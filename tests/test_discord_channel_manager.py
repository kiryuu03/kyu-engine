import unittest

from core.discord_channel_manager import CATEGORY_LAYOUT, build_layout_plan


class DiscordChannelLayoutPlanTests(unittest.TestCase):
    def test_empty_server_plan_contains_all_categories_and_channels(self):
        plan = build_layout_plan([], [], [])
        self.assertEqual(
            sum(action[0] == "create_category" for action in plan),
            len(CATEGORY_LAYOUT),
        )
        self.assertEqual(
            sum(action[0] == "create_text" for action in plan),
            sum(len(item["text"]) for item in CATEGORY_LAYOUT.values()),
        )
        self.assertEqual(
            sum(action[0] == "create_voice" for action in plan),
            sum(len(item["voice"]) for item in CATEGORY_LAYOUT.values()),
        )

    def test_existing_layout_is_idempotent(self):
        categories = list(CATEGORY_LAYOUT)
        text_channels = [
            (name, category)
            for category, layout in CATEGORY_LAYOUT.items()
            for name in layout["text"]
        ]
        voice_channels = [
            (name, category)
            for category, layout in CATEGORY_LAYOUT.items()
            for name in layout["voice"]
        ]
        self.assertEqual(
            build_layout_plan(categories, text_channels, voice_channels),
            [],
        )

    def test_existing_channels_are_moved_but_not_recreated(self):
        plan = build_layout_plan(
            list(CATEGORY_LAYOUT),
            [("announcements", "OLD"), ("gpt-analysis", None)],
            [("常规", "OLD")],
        )
        actions = [action[0] for action in plan]
        self.assertIn("move_text", actions)
        self.assertIn("move_voice", actions)
        existing_text_names = {"announcements", "gpt-analysis"}
        existing_voice_names = {"常规"}
        self.assertFalse(
            any(action[0] == "create_text" and action[2] in existing_text_names for action in plan)
        )
        self.assertFalse(
            any(action[0] == "create_voice" and action[2] in existing_voice_names for action in plan)
        )

    def test_plan_never_contains_delete_actions_and_supports_approved_styling(self):
        plan = build_layout_plan(
            list(CATEGORY_LAYOUT) + ["INFORMATION", "VOICE"],
            [("announcements", "📌 Information")],
            [("常规", "🔊 Voice")],
        )
        self.assertFalse(any(action[0].startswith("delete") for action in plan))
        self.assertIn(("rename_category", "INFORMATION", "📌 Information"), plan)
        self.assertIn(("rename_category", "VOICE", "🔊 Voice"), plan)
        self.assertIn(
            ("rename_text", "announcements", "📢-announcements"),
            plan,
        )
        self.assertIn(
            ("rename_voice", "常规", "🎧-常规"),
            plan,
        )


if __name__ == "__main__":
    unittest.main()
