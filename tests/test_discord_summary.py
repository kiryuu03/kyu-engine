import unittest

from core.discord_summary import report_status_lines


class DiscordSummaryTests(unittest.TestCase):
    def test_missing_report_path_is_rendered_without_raising(self):
        result = {
            "report_saved": None,
            "final_report": {"post_processing_errors": []},
        }
        self.assertEqual(
            report_status_lines(result),
            ("后处理错误：0", "报告：未保存（报告文件不可用）"),
        )

    def test_post_processing_error_count_is_included(self):
        result = {
            "report_saved": "reports/final_report_TASK-1.json",
            "final_report": {
                "post_processing_errors": [
                    {"stage": "save_initial_report", "error": "OSError"},
                    {"stage": "append_project_memory", "error": "ValueError"},
                ]
            },
        }
        self.assertEqual(
            report_status_lines(result),
            ("后处理错误：2", "报告：reports/final_report_TASK-1.json"),
        )

    def test_malformed_post_processing_errors_do_not_break_summary(self):
        result = {
            "report_saved": "reports/report.json",
            "final_report": {"post_processing_errors": "unexpected"},
        }
        self.assertEqual(
            report_status_lines(result),
            ("后处理错误：0", "报告：reports/report.json"),
        )


if __name__ == "__main__":
    unittest.main()
