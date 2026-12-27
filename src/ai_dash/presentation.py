from __future__ import annotations

from zoneinfo import ZoneInfo

from ai_dash.models import Artifact
from ai_dash.openrouter_rankings import format_change, format_tokens


def render(artifact: Artifact, timezone: str) -> list[str]:
    """Plain text avoids markup injection. Split only at complete story boundaries."""
    if artifact.report_kind == "openrouter_rankings":
        return _render_openrouter_rankings(artifact, timezone)
    if not artifact.stories and not (artifact.send_empty or artifact.example):
        return []
    header = (
        "AI Dash · "
        + artifact.report_title
        + (" · Example" if artifact.example else "")
        + " · "
        + artifact.created_at.astimezone(ZoneInfo(timezone)).strftime("%d %b %Y · %H:%M %Z")
    )
    if not artifact.stories:
        hours = int((artifact.window_end - artifact.window_start).total_seconds() // 3600)
        return [header + f"\n\nNo new qualifying stories in the last {hours} hours."]
    messages = []
    current = header
    for number, story in enumerate(artifact.stories, 1):
        item = story.item
        date_label = {
            "publication": "Published",
            "submission": "Submitted",
            "curation": "Curated",
            "repository_update": "Repository updated",
            "data_snapshot": "Data snapshot",
        }[item.date_basis]
        dated = item.published_at.astimezone(ZoneInfo(timezone)).strftime("%d %b · %H:%M %Z")
        if artifact.no_llm:
            block = f"{number}. {item.title}\n{item.source}\n{date_label} {dated}\n{item.url}"
        else:
            block = (
                f"{number}. {item.title}\n\nAI summary: {story.summary}\n\n"
                f"{item.source} · {item.category}\n"
                f"{date_label} {dated}\n{item.url}"
            )
        if len(block.encode("utf-16-le")) // 2 > 3500:
            raise ValueError("story exceeds Telegram message budget")
        proposed = current + "\n\n" + block
        if len(proposed.encode("utf-16-le")) // 2 > 3900:
            messages.append(current)
            current = header + " (continued)\n\n" + block
        else:
            current = proposed
    messages.append(current)
    return messages


def _render_openrouter_rankings(artifact: Artifact, timezone: str) -> list[str]:
    data = artifact.report_data
    if not isinstance(data, dict):
        raise ValueError("OpenRouter rankings artifact has no report data")
    day, week = data.get("day"), data.get("week")
    if not isinstance(day, list) or not isinstance(week, list):
        raise ValueError("OpenRouter rankings artifact has invalid report data")
    header = (
        "AI Dash · "
        + artifact.report_title
        + (" · Example" if artifact.example else "")
        + " · "
        + artifact.created_at.astimezone(ZoneInfo(timezone)).strftime("%d %b %Y · %H:%M %Z")
    )
    lines = [
        header,
        f"API snapshots — day: {data['day_snapshot']} · week: {data['week_snapshot']}",
        "",
        "Top models — today",
    ]
    lines.extend(
        f"{index}. {entry['name']} — {format_tokens(entry['tokens'])} tokens"
        for index, entry in enumerate(day, 1)
    )
    lines.extend(("", "Top models — this week"))
    lines.extend(
        f"{index}. {entry['name']} — {format_tokens(entry['tokens'])} tokens · "
        f"{format_change(entry['change'])}"
        for index, entry in enumerate(week, 1)
    )
    message = "\n".join(lines)
    if len(message.encode("utf-16-le")) // 2 > 3900:
        raise ValueError("OpenRouter rankings report exceeds Telegram message budget")
    return [message]
