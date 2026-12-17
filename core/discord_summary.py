def report_status_lines(result):
    """Return safe Discord summary lines for report persistence and post-processing."""
    report = result.get("final_report") or {}
    report_saved = result.get("report_saved")
    report_saved_display = str(report_saved) if report_saved else "未保存（报告文件不可用）"
    post_processing_errors = report.get("post_processing_errors", [])
    error_count = len(post_processing_errors) if isinstance(post_processing_errors, list) else 0
    return (
        "后处理错误：" + str(error_count),
        "报告：" + report_saved_display,
    )
