import discord
from discord.ext import commands
import asyncio
import os
import json
import random
import time
import aiohttp
from dotenv import load_dotenv  # ✅ import this

# ✅ Load the .env file before using getenv
load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")  # now this will not be None

intents = discord.Intents.default()
intents.members = True
intents.message_content = True

bot = commands.Bot(command_prefix="?", intents=intents)

PROGRESS_FILE = "progress.json"
COOLDOWN_FILE = "cooldown.json"

# Bot settings
MIN_DELAY = 2.5
MAX_DELAY = 3.8
COOLDOWN_SECONDS = 300  # 5 minutes cooldown
MAX_BATCH = 1000        # max per run (auto-adjusted)


# ---------- Helper Functions ----------
def load_json(file):
    if os.path.exists(file):
        with open(file, "r") as f:
            return json.load(f)
    return {}

def save_json(file, data):
    with open(file, "w") as f:
        json.dump(data, f, indent=4)

def can_run(guild_id):
    cooldowns = load_json(COOLDOWN_FILE)
    last_time = cooldowns.get(str(guild_id), 0)
    return (time.time() - last_time) > COOLDOWN_SECONDS

def update_cooldown(guild_id):
    cooldowns = load_json(COOLDOWN_FILE)
    cooldowns[str(guild_id)] = time.time()
    save_json(COOLDOWN_FILE, cooldowns)


async def cooldown_reminder(user: discord.User, guild: discord.Guild, remaining: int):
    """Notify the command user when cooldown ends."""
    await asyncio.sleep(COOLDOWN_SECONDS)
    try:
        msg = (
            f"⏰ Hey {user.mention}!\n"
            f"The DM bot is ready for the **next batch** in `{guild.name}`.\n"
            f"📊 Members remaining to DM: **{remaining}**.\n"
            f"Run `?dmall <message>` again to continue."
        )
        await user.send(msg)
    except discord.Forbidden:
        channel = guild.system_channel or None
        if channel:
            await channel.send(f"🔔 <@{user.id}> your next DM batch is ready! {remaining} members still left.")
    except Exception as e:
        print(f"⚠️ Could not send cooldown reminder: {e}")


# ---------- Events ----------
@bot.event
async def on_ready():
    print(f"✅ Logged in as {bot.user}")
    print("Bot is adaptive, rate-limit safe, and Railway ready with reminders!")


# ---------- Commands ----------
@bot.command()
async def dmall(ctx, *, message: str):
    """Safely DM all members with adaptive rate-limiting and reminders."""
    guild = ctx.guild

    if not can_run(guild.id):
        await ctx.send("⏳ Please wait before starting another batch (cooldown active).")
        return

    progress = load_json(PROGRESS_FILE)
    sent_ids = progress.get(str(guild.id), [])
    all_members = [m for m in guild.members if not m.bot]
    unsent_members = [m for m in all_members if str(m.id) not in sent_ids]
    total_remaining = len(unsent_members)

    if total_remaining == 0:
        await ctx.send("✅ All members have already been messaged!")
        return

    batch_size = min(MAX_BATCH, total_remaining)
    batch = unsent_members[:batch_size]

    embed = discord.Embed(
        title="📤 Adaptive DM Batch Started",
        description=f"Sending `{batch_size}` DMs safely with adaptive delay...",
        color=discord.Color.blurple()
    )
    embed.add_field(name="Progress", value=f"0 / {batch_size}")
    embed.set_footer(text=f"Railway Safe | Delay: {MIN_DELAY}-{MAX_DELAY}s")
    status_msg = await ctx.send(embed=embed)

    success, failed = 0, 0

    for i, member in enumerate(batch, start=1):
        try:
            await member.send(message)
            success += 1
            sent_ids.append(str(member.id))
        except discord.Forbidden:
            failed += 1
        except discord.HTTPException as e:
            if e.status == 429:
                print("⏳ Rate limit hit! Pausing 20 seconds...")
                await asyncio.sleep(20)
                continue
            failed += 1
        except (aiohttp.ClientOSError, aiohttp.ServerDisconnectedError):
            print("⚠️ Network issue, retrying in 10 seconds...")
            await asyncio.sleep(10)
            continue
        except Exception as e:
            print(f"⚠️ Unexpected error: {e}")
            failed += 1

        await asyncio.sleep(random.uniform(MIN_DELAY, MAX_DELAY))

        # Update every 10 DMs or at the end
        if i % 10 == 0 or i == batch_size:
            embed.set_field_at(
                0,
                name="Progress",
                value=f"✅ Sent: {success} | ❌ Failed: {failed} | Total: {i}/{batch_size}",
            )
            await status_msg.edit(embed=embed)

    # Save progress
    progress[str(guild.id)] = sent_ids
    save_json(PROGRESS_FILE, progress)
    update_cooldown(guild.id)

    remaining_after = len(all_members) - len(sent_ids)
    embed.title = "✅ Batch Completed!"
    embed.description = (
        f"📨 Sent to **{success}** members, failed for **{failed}**.\n"
        f"⏰ Next batch available in {COOLDOWN_SECONDS // 60} minutes.\n"
        f"📊 **{remaining_after}** members still left to DM.\n"
        f"🔔 {ctx.author.mention} will be notified when ready!"
    )
    embed.color = discord.Color.green()
    await status_msg.edit(embed=embed)

    await ctx.send(f"✨ DM batch complete! I’ll remind you when cooldown ends, {ctx.author.mention}.")
    bot.loop.create_task(cooldown_reminder(ctx.author, guild, remaining_after))

@bot.command(name="resetprogress")
@commands.has_permissions(administrator=True)
async def reset_progress(ctx):
    """Clears the progress.json file so the bot can DM everyone again."""
    try:
        with open(PROGRESS_FILE, "w") as f:
            json.dump({}, f)
        await ctx.send("✅ Progress has been reset! You can now run the DM command again.")
    except Exception as e:
        await ctx.send(f"❌ Failed to reset progress: `{e}`")



if __name__ == "__main__":
    bot.run(TOKEN)
