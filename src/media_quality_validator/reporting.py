"""Render reports in text, Markdown, JSON and self-contained HTML."""

from html import escape

from .models import Report


def render(report: Report, output_format: str) -> str:
    """Render a report, escaping untrusted file names and metadata in HTML."""
    if output_format == "json":
        return report.model_dump_json(indent=2)
    if output_format == "html":
        rows = "".join(
            f"<tr><td>{escape(c.name)}</td><td>{escape(c.status)}</td><td>{escape(str(c.expected))}</td><td>{escape(str(c.actual))}</td><td>{escape(c.recommendation)}</td></tr>"
            for c in report.checks
        )
        return f'<!doctype html><html lang="en"><meta charset="utf-8"><title>Media quality report</title><style>body{{font:16px system-ui;margin:2rem;max-width:1100px}}table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #aaa;padding:.5rem;text-align:left}}th{{background:#def}}</style><h1>Media quality report</h1><p>{escape(report.file)} | {escape(report.profile)} | <strong>{escape(report.status.upper())}</strong> | {report.processing_seconds}s</p><table><tr><th>Check</th><th>Status</th><th>Expected</th><th>Actual</th><th>Recommendation</th></tr>{rows}</table></html>'
    if output_format not in ("markdown", "terminal"):
        raise ValueError(f"Unsupported report format: {output_format}")
    title = f"Media quality report: {report.file}\nProfile: {report.profile} | Status: {report.status.upper()} | Time: {report.processing_seconds}s"
    if output_format == "terminal":
        return (
            title
            + "\n"
            + "\n".join(
                f"[{c.status.upper()}] {c.name}: expected {c.expected}; actual {c.actual}. {c.recommendation}"
                for c in report.checks
            )
        )
    safe = lambda value: str(value).replace("|", "\\|").replace("\n", " ")
    lines = [
        "# " + title,
        "",
        "| Check | Status | Expected | Actual | Recommendation |",
        "| --- | --- | --- | --- | --- |",
    ]
    lines.extend(
        "| "
        + " | ".join(safe(v) for v in (c.name, c.status, c.expected, c.actual, c.recommendation))
        + " |"
        for c in report.checks
    )
    return "\n".join(lines)
