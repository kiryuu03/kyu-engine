import os
import sys
import asyncio
from pathlib import Path

import discord

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "core"))

from coordinator import prepare_task

TOKEN = os.getenv("DISCORD_BOT_TOKEN", "").strip()
PREFIX = "!task"

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)


@client.event
async def on_ready():
    print("KIU ENGINE DISCORD BOT ONLINE")
    print("Bot:", client.user)
    print("Command:", PREFIX)


@client.event
async def on_message(message):
    if message.author.bot:
        return
    if not message.content.startswith(PREFIX):
        return

    task = message.content[len(PREFIX):].strip()
    if not task:
        await message.reply("请在 !task 后面输入任务内容。")
        return

    await message.reply("任务已接收，正在执行五阶段流程……")
    try:
        result = await asyncio.to_thread(prepare_task, task)
        report = result["final_report"]
        names = ", ".join(report["model_contributions"].keys())
        mode = str(report.get("mode", "unknown")).upper()

        if mode == "MOCK":
            mode_notice = "注意：目前为 MOCK 模式，不是真实 AI 分析。"
        elif mode == "LIVE":
            mode_notice = "注意：目前为 LIVE 模式，调用了真实 AI API。"
        else:
            mode_notice = "注意：执行模式为 " + mode + "，请检查报告确认。"

        summary = (
            "KIU ENGINE FINAL REPORT\n"
            "任务：" + task + "\n"
            "状态：" + result["status"] + "\n"
            "模式：" + mode + "\n"
            "完成阶段：" + str(result["stages_completed"]) + "/5\n"
            "模型记录：" + names + "\n"
            "最终批准：等待用户批准\n"
            "报告：" + result["report_saved"] + "\n\n"
            + mode_notice
        )

        target = None
        if message.guild:
            target = discord.utils.get(
                message.guild.text_channels,
                name="final-report"
            )
        if target is None:
            target = message.channel

        await target.send(summary[:1900])
        if target.id != message.channel.id:
            await message.reply("五阶段流程完成，报告已发送到 #final-report。")
    except Exception as error:
        print("TASK ERROR:", repr(error))
        await message.reply("任务执行失败，请检查 Codespaces 终端错误记录。")


if not TOKEN:
    raise RuntimeError("Missing DISCORD_BOT_TOKEN environment variable")

client.run(TOKEN)
