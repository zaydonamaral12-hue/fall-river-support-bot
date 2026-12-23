import asyncio
import os
import time
from collections import defaultdict, deque

import discord
from discord.ext import commands
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import uvicorn

DISCORD_TOKEN = os.environ.get("DISCORD_TOKEN")
TICKET_CHANNEL_ID = os.environ.get("TICKET_CHANNEL_ID")
WEBSITE_ORIGIN = os.environ.get("WEBSITE_ORIGIN", "https://zaydonamaral12-hue.github.io")

if not DISCORD_TOKEN:
    raise RuntimeError("Missing DISCORD_TOKEN environment variable")
if not TICKET_CHANNEL_ID or not TICKET_CHANNEL_ID.isdigit():
    raise RuntimeError("Missing or invalid TICKET_CHANNEL_ID environment variable")

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)

app = FastAPI(title="Fall River RP Support API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[WEBSITE_ORIGIN],
    allow_credentials=False,
    allow_methods=["POST", "GET"],
    allow_headers=["Content-Type"],
)

class Ticket(BaseModel):
    roblox_username: str = Field(min_length=1, max_length=50)
    discord_username: str = Field(min_length=1, max_length=80)
    category: str = Field(min_length=1, max_length=60)
    subject: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=1800)

# Basic in-memory rate limit: max 5 submissions per IP per 10 minutes.
recent_submissions = defaultdict(deque)

@app.get("/health")
async def health():
    return {"status": "ok", "bot_ready": bot.is_ready()}

@app.post("/tickets")
async def submit_ticket(ticket: Ticket, request: Request):
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    submissions = recent_submissions[ip]
    while submissions and now - submissions[0] > 600:
        submissions.popleft()
    if len(submissions) >= 5:
        raise HTTPException(status_code=429, detail="Too many submissions. Please try again later.")
    submissions.append(now)

    if not bot.is_ready():
        raise HTTPException(status_code=503, detail="Support bot is starting. Please try again shortly.")

    channel = bot.get_channel(int(TICKET_CHANNEL_ID))
    if channel is None:
        try:
            channel = await bot.fetch_channel(int(TICKET_CHANNEL_ID))
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            raise HTTPException(status_code=500, detail="The support channel could not be found.")

    embed = discord.Embed(
        title="New Website Support Ticket",
        color=discord.Color.from_rgb(35, 160, 220),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Ticket Category", value=ticket.category, inline=True)
    embed.add_field(name="Roblox Username", value=ticket.roblox_username, inline=True)
    embed.add_field(name="Discord Username", value=ticket.discord_username, inline=True)
    embed.add_field(name="Subject", value=ticket.subject, inline=False)
    embed.add_field(name="Description", value=ticket.description, inline=False)
    embed.set_footer(text="Fall River MA | MID STRICT RP • Website Support")

    try:
        await channel.send(embed=embed)
    except discord.Forbidden:
        raise HTTPException(status_code=500, detail="The bot cannot send messages in the support channel.")
    except discord.HTTPException:
        raise HTTPException(status_code=502, detail="Discord could not accept the ticket right now.")

    return {"ok": True, "message": "Your ticket was sent to staff."}

@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")

async def main():
    port = int(os.environ.get("PORT", "10000"))
    config = uvicorn.Config(app, host="0.0.0.0", port=port, log_level="info")
    server = uvicorn.Server(config)
    await asyncio.gather(
        bot.start(DISCORD_TOKEN),
        server.serve(),
    )

if __name__ == "__main__":
    asyncio.run(main())
