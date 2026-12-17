"""Safe, owner-invoked Discord channel layout management for Kiu Engine.

This module intentionally manages only the explicitly allow-listed Kiu Engine
categories and channels. It never deletes channels or changes permission overwrites.
"""

CATEGORY_LAYOUT = {
    "INFORMATION": {
        "text": ("announcements", "project-memory", "user-ideas"),
        "voice": (),
    },
    "GENERAL": {
        "text": ("kiu-solo-chat",),
        "voice": (),
    },
    "SOCIAL MEDIA": {
        "text": (
            "instagram-tiktok-analysis",
            "youtube-analysis",
            "x-analysis",
        ),
        "voice": (),
    },
    "AI WORKSPACE": {
        "text": (
            "gpt-analysis",
            "gemini-analysis",
            "claude-review",
            "final-report",
        ),
        "voice": (),
    },
    "VOICE": {
        "text": (),
        "voice": ("常规",),
    },
}


def build_layout_plan(categories, text_channels, voice_channels):
    """Return an idempotent, non-mutating plan from simple channel descriptors.

    categories: iterable of category names
    text_channels / voice_channels: iterable of (channel_name, category_name|None)
    """
    category_names = set(categories)
    text_map = {}
    voice_map = {}
    for name, category in text_channels:
        text_map.setdefault(name, []).append(category)
    for name, category in voice_channels:
        voice_map.setdefault(name, []).append(category)

    actions = []
    for category_name, channels in CATEGORY_LAYOUT.items():
        if category_name not in category_names:
            actions.append(("create_category", category_name))
        for channel_name in channels["text"]:
            existing = text_map.get(channel_name, [])
            if not existing:
                actions.append(("create_text", category_name, channel_name))
            elif existing[0] != category_name:
                actions.append(("move_text", category_name, channel_name))
        for channel_name in channels["voice"]:
            existing = voice_map.get(channel_name, [])
            if not existing:
                actions.append(("create_voice", category_name, channel_name))
            elif existing[0] != category_name:
                actions.append(("move_voice", category_name, channel_name))
    return actions


async def apply_channel_layout(guild):
    """Apply the allow-listed layout without deleting or renaming anything."""
    categories = {category.name: category for category in guild.categories}
    for category_name in CATEGORY_LAYOUT:
        if category_name not in categories:
            categories[category_name] = await guild.create_category(
                category_name,
                reason="Kiu Engine owner-approved channel layout",
            )

    existing_text = {}
    for channel in guild.text_channels:
        existing_text.setdefault(channel.name, channel)
    existing_voice = {}
    for channel in guild.voice_channels:
        existing_voice.setdefault(channel.name, channel)

    results = []
    for category_name, channels in CATEGORY_LAYOUT.items():
        category = categories[category_name]
        for channel_name in channels["text"]:
            channel = existing_text.get(channel_name)
            if channel is None:
                await guild.create_text_channel(
                    channel_name,
                    category=category,
                    reason="Kiu Engine owner-approved channel layout",
                )
                results.append("created text #" + channel_name)
            elif channel.category_id != category.id:
                await channel.edit(
                    category=category,
                    reason="Kiu Engine owner-approved channel layout",
                )
                results.append("moved #" + channel_name + " to " + category_name)
        for channel_name in channels["voice"]:
            channel = existing_voice.get(channel_name)
            if channel is None:
                await guild.create_voice_channel(
                    channel_name,
                    category=category,
                    reason="Kiu Engine owner-approved channel layout",
                )
                results.append("created voice " + channel_name)
            elif channel.category_id != category.id:
                await channel.edit(
                    category=category,
                    reason="Kiu Engine owner-approved channel layout",
                )
                results.append("moved voice " + channel_name + " to " + category_name)

    return results
