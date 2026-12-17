"""Safe, owner-invoked Discord channel layout management for Kiu Engine.

This module manages only the explicitly allow-listed Kiu Engine categories and
channels. It never deletes channels or changes permission overwrites.
"""

CATEGORY_LAYOUT = {
    "📌 Information": {
        "text": ("📢-announcements", "🧠-project-memory", "💡-user-ideas"),
        "voice": (),
    },
    "💬 General": {
        "text": ("🗨️-kiu-solo-chat",),
        "voice": (),
    },
    "📱 Social Media": {
        "text": (
            "📸-instagram-tiktok-analysis",
            "▶️-youtube-analysis",
            "𝕏-x-analysis",
        ),
        "voice": (),
    },
    "🤖 AI Workspace": {
        "text": (
            "🟣-gpt-analysis",
            "💎-gemini-analysis",
            "🟠-claude-review",
            "final-report",
        ),
        "voice": (),
    },
    "🔊 Voice": {
        "text": (),
        "voice": ("🎧-常规",),
    },
}

# Previously deployed names are accepted so the layout can rename them safely.
LEGACY_CATEGORY_NAMES = {
    "INFORMATION": "📌 Information",
    "GENERAL": "💬 General",
    "SOCIAL MEDIA": "📱 Social Media",
    "AI WORKSPACE": "🤖 AI Workspace",
    "VOICE": "🔊 Voice",
}

LEGACY_NAMES = {
    "announcements": "📢-announcements",
    "project-memory": "🧠-project-memory",
    "user-ideas": "💡-user-ideas",
    "kiu-solo-chat": "🗨️-kiu-solo-chat",
    "instagram-tiktok-analysis": "📸-instagram-tiktok-analysis",
    "youtube-analysis": "▶️-youtube-analysis",
    "x-analysis": "𝕏-x-analysis",
    "gpt-analysis": "🟣-gpt-analysis",
    "gemini-analysis": "💎-gemini-analysis",
    "claude-review": "🟠-claude-review",
    "常规": "🎧-常规",
}


def _find_existing(channel_map, desired_name):
    if channel_map.get(desired_name):
        return desired_name
    for legacy_name, target_name in LEGACY_NAMES.items():
        if target_name == desired_name and channel_map.get(legacy_name):
            return legacy_name
    return None


def build_layout_plan(categories, text_channels, voice_channels):
    """Return an idempotent plan from simple channel descriptors."""
    category_names = set(categories)
    text_map = {}
    voice_map = {}
    for name, category in text_channels:
        text_map.setdefault(name, []).append(category)
    for name, category in voice_channels:
        voice_map.setdefault(name, []).append(category)

    actions = []
    for category_name, channels in CATEGORY_LAYOUT.items():
        legacy_category = next(
            (old for old, new in LEGACY_CATEGORY_NAMES.items()
             if new == category_name and old in category_names),
            None,
        )
        if category_name not in category_names and legacy_category is None:
            actions.append(("create_category", category_name))
        elif legacy_category is not None:
            actions.append(("rename_category", legacy_category, category_name))
        for channel_name in channels["text"]:
            existing_name = _find_existing(text_map, channel_name)
            if existing_name is None:
                actions.append(("create_text", category_name, channel_name))
                continue
            if existing_name != channel_name:
                actions.append(("rename_text", existing_name, channel_name))
            if text_map[existing_name][0] != category_name:
                actions.append(("move_text", category_name, channel_name))
        for channel_name in channels["voice"]:
            existing_name = _find_existing(voice_map, channel_name)
            if existing_name is None:
                actions.append(("create_voice", category_name, channel_name))
                continue
            if existing_name != channel_name:
                actions.append(("rename_voice", existing_name, channel_name))
            if voice_map[existing_name][0] != category_name:
                actions.append(("move_voice", category_name, channel_name))
    return actions


async def apply_channel_layout(guild):
    """Apply the allow-listed layout; never delete channels or change permissions."""
    categories = {category.name: category for category in guild.categories}
    for category_name in CATEGORY_LAYOUT:
        if category_name not in categories:
            legacy_name = next(
                (old for old, new in LEGACY_CATEGORY_NAMES.items()
                 if new == category_name and old in categories),
                None,
            )
            if legacy_name is not None:
                category = categories.pop(legacy_name)
                await category.edit(
                    name=category_name,
                    reason="Kiu Engine owner-approved category styling",
                )
                categories[category_name] = category
            else:
                categories[category_name] = await guild.create_category(
                    category_name, reason="Kiu Engine owner-approved channel layout"
                )

    text_channels = {channel.name: channel for channel in guild.text_channels}
    voice_channels = {channel.name: channel for channel in guild.voice_channels}
    results = []

    for category_name, channels in CATEGORY_LAYOUT.items():
        category = categories[category_name]
        for channel_name in channels["text"]:
            channel = text_channels.get(channel_name)
            if channel is None:
                legacy_name = next(
                    (old for old, new in LEGACY_NAMES.items()
                     if new == channel_name and old in text_channels),
                    None,
                )
                channel = text_channels.get(legacy_name) if legacy_name else None
                if channel is not None:
                    if channel_name in text_channels:
                        raise RuntimeError("Channel rename collision: " + channel_name)
                    old_name = channel.name
                    await channel.edit(
                        name=channel_name,
                        reason="Kiu Engine owner-approved channel styling",
                    )
                    text_channels.pop(old_name, None)
                    text_channels[channel_name] = channel
                    results.append("renamed #" + old_name + " to #" + channel_name)
            if channel is None:
                channel = await guild.create_text_channel(
                    channel_name, category=category,
                    reason="Kiu Engine owner-approved channel layout",
                )
                text_channels[channel_name] = channel
                results.append("created text #" + channel_name)
            elif channel.category_id != category.id:
                await channel.edit(
                    category=category,
                    reason="Kiu Engine owner-approved channel layout",
                )
                results.append("moved #" + channel_name + " to " + category_name)

        for channel_name in channels["voice"]:
            channel = voice_channels.get(channel_name)
            if channel is None:
                legacy_name = next(
                    (old for old, new in LEGACY_NAMES.items()
                     if new == channel_name and old in voice_channels),
                    None,
                )
                channel = voice_channels.get(legacy_name) if legacy_name else None
                if channel is not None:
                    if channel_name in voice_channels:
                        raise RuntimeError("Voice channel rename collision: " + channel_name)
                    old_name = channel.name
                    await channel.edit(
                        name=channel_name,
                        reason="Kiu Engine owner-approved channel styling",
                    )
                    voice_channels.pop(old_name, None)
                    voice_channels[channel_name] = channel
                    results.append("renamed voice " + old_name + " to " + channel_name)
            if channel is None:
                channel = await guild.create_voice_channel(
                    channel_name, category=category,
                    reason="Kiu Engine owner-approved channel layout",
                )
                voice_channels[channel_name] = channel
                results.append("created voice " + channel_name)
            elif channel.category_id != category.id:
                await channel.edit(
                    category=category,
                    reason="Kiu Engine owner-approved channel layout",
                )
                results.append("moved voice " + channel_name + " to " + category_name)

    return results
