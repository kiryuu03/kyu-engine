import os
import sys
import asyncio
from pathlib import Path

import discord

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "core"))

from coordinator import prepare_task
from discord_channel_manager import apply_channel_layout, build_layout_plan
from project_memory import load_project_memory
from decision_memory import list_decisions, list_decision_events, propose_decision, resolve_decision

TOKEN = os.getenv("DISCORD_BOT_TOKEN", "").strip()
OWNER_ID = os.getenv("KIU_OWNER_DISCORD_ID", "").strip()
PREFIX = "!task"
_IN_FLIGHT = set()
_IN_FLIGHT_LOCK = asyncio.Lock()

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)


def _is_owner(user_id):
    return bool(OWNER_ID) and str(user_id) == OWNER_ID


def _memory_summary():
    memory = load_project_memory()
    decisions = list_decisions()
    history = memory.get("history", [])
    pending = sum(1 for item in decisions if item.get("status") == "pending")
    confirmed = sum(1 for item in decisions if item.get("status") == "confirmed")
    rejected = sum(1 for item in decisions if item.get("status") == "rejected")
    latest = history[-3:]
    lines = [
        "KIU PROJECT MEMORY",
        "Memory available: " + str(memory.get("memory_available", False)),
        "Execution records loaded: " + str(len(history)),
        "Decisions: " + str(len(decisions)),
        "Pending: " + str(pending) + " | Confirmed: " + str(confirmed) + " | Rejected: " + str(rejected),
    ]
    for item in latest:
        lines.append("- " + str(item.get("completed_at", "time unknown")) + ": " + str(item.get("task", ""))[:120])
    if memory.get("warning"):
        lines.append("WARNING: " + str(memory["warning"]))
    return "\n".join(lines)


def _decision_list():
    decisions = list_decisions()
    if not decisions:
        return "目前没有已记录的决定。使用 !decision propose <内容> 新增待决定事项。"
    lines = ["KIU DECISION MEMORY"]
    for item in decisions[-15:]:
        lines.append(
            str(item.get("decision_id")) + " | " + str(item.get("status")) +
            " | " + str(item.get("title"))
        )
    return "\n".join(lines)


def _decision_audit():
    events = list_decision_events(limit=15)
    if not events:
        return "目前没有决定审计记录。"
    lines = ["KIU DECISION AUDIT LOG"]
    for event in reversed(events):
        lines.append(
            str(event.get("occurred_at", "")) + " | " +
            str(event.get("event_type", "")) + " | " +
            str(event.get("decision_id", "")) + " | " +
            str(event.get("actor") or "unknown actor")
        )
    return "\n".join(lines)


@client.event
async def on_ready():
    print("KIU ENGINE DISCORD BOT ONLINE")
    print("Bot:", client.user)
    print("Command:", PREFIX)
    print("Owner decision controls:", "enabled" if OWNER_ID else "disabled (KIU_OWNER_DISCORD_ID not set)")


@client.event
async def on_message(message):
    if message.author.bot:
        return
    content = message.content.strip()

    if content in ("!channels", "!channels help"):
        await message.reply(
            "频道管理指令（仅项目所有者）：\n"
            "!channels plan - 预览预定的频道调整\n"
            "!channels apply - 创建缺少的分类/频道并移动指定频道。不会删除或重命名频道。"
        )
        return

    if content in ("!channels plan", "!channels apply"):
        if not _is_owner(message.author.id):
            await message.reply("只有已配置的项目所有者可以管理服务器频道。")
            return
        if message.guild is None:
            await message.reply("频道管理指令只能在服务器内使用。")
            return
        if content == "!channels apply":
            bot_member = message.guild.me
            if bot_member is None or not bot_member.guild_permissions.manage_channels:
                await message.reply(
                    "Bot 缺少 Manage Channels（管理频道）权限。请在 Discord 为 Kiu Engine Coordinator 身份组开启该权限后重试。"
                )
                return
        try:
            plan = build_layout_plan(
                [category.name for category in message.guild.categories],
                [(channel.name, channel.category.name if channel.category else None)
                 for channel in message.guild.text_channels],
                [(channel.name, channel.category.name if channel.category else None)
                 for channel in message.guild.voice_channels],
            )
            if content == "!channels plan":
                if not plan:
                    await message.reply("频道布局已符合预定方案，没有需要调整的项目。")
                else:
                    lines = ["KIU ENGINE CHANNEL PLAN"]
                    for action in plan:
                        kind = action[0]
                        if kind == "create_category":
                            lines.append("+ 创建分类：" + action[1])
                        elif kind == "rename_category":
                            lines.append("✏️ 重命名分类：" + action[1] + " → " + action[2])
                        elif kind == "create_text":
                            lines.append("+ 创建文字频道：#" + action[2] + " → " + action[1])
                        elif kind == "create_voice":
                            lines.append("+ 创建语音频道：" + action[2] + " → " + action[1])
                        elif kind == "rename_text":
                            lines.append("✏️ 重命名文字频道：#" + action[1] + " → #" + action[2])
                        elif kind == "rename_voice":
                            lines.append("✏️ 重命名语音频道：" + action[1] + " → " + action[2])
                        elif kind == "move_text":
                            lines.append("→ 移动文字频道：#" + action[2] + " → " + action[1])
                        elif kind == "move_voice":
                            lines.append("→ 移动语音频道：" + action[2] + " → " + action[1])
                    lines.append("不会删除或重命名任何频道。")
                    await message.reply("\n".join(lines)[:1900])
                return

            results = await apply_channel_layout(message.guild)
            if results:
                await message.reply(
                    "频道布局已执行。\n" + "\n".join("- " + item for item in results)[:1800]
                )
            else:
                await message.reply("频道布局已符合预定方案，没有需要调整的项目。")
        except discord.Forbidden:
            await message.reply("Discord 拒绝了操作。请确认 Bot 的 Manage Channels 权限及频道层级限制。")
        except discord.HTTPException as error:
            print("CHANNEL MANAGEMENT HTTP ERROR:", repr(error))
            await message.reply("Discord API 操作失败：" + type(error).__name__)
        except Exception as error:
            print("CHANNEL MANAGEMENT ERROR:", repr(error))
            await message.reply("频道管理失败：" + type(error).__name__)
        return

    if content == "!memory":
        try:
            await message.reply(_memory_summary()[:1900])
        except Exception as error:
            print("MEMORY COMMAND ERROR:", repr(error))
            await message.reply("无法读取项目记忆，请检查 Codespaces 终端错误记录。")
        return

    if content == "!decisions":
        try:
            await message.reply(_decision_list()[:1900])
        except Exception as error:
            print("DECISIONS COMMAND ERROR:", repr(error))
            await message.reply("无法读取决定记录，请检查项目记忆文件。")
        return

    if content == "!decision-log":
        if not _is_owner(message.author.id):
            await message.reply("只有项目所有者可以查看决定审计记录。")
            return
        try:
            await message.reply(_decision_audit()[:1900])
        except Exception as error:
            print("DECISION AUDIT ERROR:", repr(error))
            await message.reply("无法读取审计记录，请检查项目记忆文件。")
        return

    if content.startswith("!decision"):
        if not _is_owner(message.author.id):
            await message.reply("只有已配置的项目所有者可以新增或确认决定。")
            return
        parts = content.split(maxsplit=2)
        if len(parts) < 2:
            await message.reply("用法：!decision propose <内容> / confirm <ID> / reject <ID> <原因>")
            return
        action = parts[1].lower()
        actor = "discord:" + str(message.author.id)
        try:
            if action == "propose" and len(parts) == 3:
                item = await asyncio.to_thread(propose_decision, parts[2], actor=actor)
                await message.reply("已新增待决定事项：" + item["decision_id"] + "\n" + item["title"])
            elif action == "confirm" and len(parts) == 3:
                item = await asyncio.to_thread(resolve_decision, parts[2], "confirmed", actor)
                await message.reply("已记录用户明确确认：" + item["decision_id"])
            elif action == "reject" and len(parts) == 3:
                values = parts[2].split(maxsplit=1)
                note = values[1] if len(values) > 1 else ""
                item = await asyncio.to_thread(resolve_decision, values[0], "rejected", actor, note)
                await message.reply("已记录用户否决：" + item["decision_id"])
            else:
                await message.reply("用法：!decision propose <内容> / confirm <ID> / reject <ID> <原因>")
        except Exception as error:
            print("DECISION COMMAND ERROR:", repr(error))
            await message.reply("决定操作失败：" + type(error).__name__)
        return

    if not content.startswith(PREFIX):
        return

    task = content[len(PREFIX):].strip()
    if not task:
        await message.reply("请在 !task 后面输入任务内容。")
        return

    # Prevent the same task from being launched twice in the same Discord channel
    # while its first execution is still running. Different tasks remain parallel.
    task_key = (message.guild.id if message.guild else 0, message.channel.id, " ".join(task.casefold().split()))
    async with _IN_FLIGHT_LOCK:
        if task_key in _IN_FLIGHT:
            await message.reply("相同任务正在执行中，已拦截重复提交。请等待原任务完成。")
            return
        _IN_FLIGHT.add(task_key)

    try:
        await message.reply("任务已接收，正在执行分析与报告流程……")
        result = await asyncio.to_thread(prepare_task, task)
        report = result["final_report"]
        names = ", ".join(report["model_contributions"].keys())
        mode = str(report.get("mode", "unknown")).upper()
        mode_notice = (
            "注意：目前为 MOCK 模式，不是真实 AI 分析。"
            if mode == "MOCK" else
            "注意：目前为 LIVE 模式，调用了真实 AI API。"
            if mode == "LIVE" else
            "注意：执行模式为 " + mode + "，请检查报告确认。"
        )
        synthesis_status = str(result.get("semantic_synthesis_status", report.get("semantic_synthesis_status", "unknown")))
        synthesis_labels = {
            "not_run_mock": "未运行（MOCK）",
            "disabled": "已停用",
            "validated": "结构验证通过（不代表事实已验证）",
            "invalid_structure": "结构无效",
            "invalid_json": "JSON 无效",
            "missing": "未提供",
            "not_run": "未运行",
        }
        synthesis_display = synthesis_labels.get(synthesis_status, synthesis_status)
        model_done = result.get("model_stages_completed", result["stages_completed"])
        model_total = result.get("model_stages_total", 0)
        summary = (
            "KIU ENGINE FINAL REPORT\n"
            "任务：" + task + "\n"
            "状态：" + result["status"] + "\n"
            "模式：" + mode + "\n"
            "模型阶段完成：" + str(model_done) + "/" + str(model_total) + "\n"
            "MOCK 模拟阶段：" + str(result.get("model_stages_simulated", 0)) + "\n"
            "报告生成：是\n"
            "语义综合：" + synthesis_display + "\n"
            "模型记录：" + names + "\n"
            "最终批准：等待用户批准\n"
            "报告：" + result["report_saved"] + "\n\n" + mode_notice
        )
        target = discord.utils.get(message.guild.text_channels, name="final-report") if message.guild else None
        if target is None:
            target = message.channel
        await target.send(summary[:1900])
        if target.id != message.channel.id:
            await message.reply("流程执行结束，报告已发送到 #final-report。")
    except Exception as error:
        print("TASK ERROR:", repr(error))
        await message.reply("任务执行失败，未将失败任务标记为成功。请检查 Codespaces 终端错误记录。")
    finally:
        async with _IN_FLIGHT_LOCK:
            _IN_FLIGHT.discard(task_key)


if not TOKEN:
    raise RuntimeError("Missing DISCORD_BOT_TOKEN environment variable")

client.run(TOKEN)
