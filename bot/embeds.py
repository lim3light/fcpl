"""
Embed design system — every user-facing embed goes through a builder here,
not built ad hoc in cogs. Keeps visual style consistent across the whole
bot. See ARCHITECTURE.md §Embed / UI design for the guidelines this follows
(field/char budgets, colour-as-signal, native timestamp markup, etc).
"""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional

import discord

from db.models import Match, Player, Prediction

# ─── Palette — small and consistent, colour is the primary at-a-glance signal ──

COLOUR_INFO = discord.Colour.blurple()
COLOUR_PENDING = discord.Colour.gold()
COLOUR_SUCCESS = discord.Colour.green()
COLOUR_ERROR = discord.Colour.red()
COLOUR_GAME1 = discord.Colour.blue()
COLOUR_GAME2 = discord.Colour.teal()

CLUB_CREST_URL = "https://media.api-sports.io/football/teams/541.png"


def error_embed(message: str) -> discord.Embed:
    embed = discord.Embed(title="⚠️ Something went wrong", description=message, colour=COLOUR_ERROR)
    return embed


def match_select_prompt_embed(matches: List[Match]) -> discord.Embed:
    embed = discord.Embed(
        title="⚽ Pick a match to predict",
        description="Predictions lock automatically at kickoff.",
        colour=COLOUR_INFO,
    )
    for match in matches[:25]:  # Select components cap at 25 options anyway
        side = "vs" if match.is_real_madrid_home else "@"
        embed.add_field(
            name=f"Real Madrid {side} {match.opponent}",
            value=f"{match.competition} · <t:{int(match.kickoff_at.timestamp())}:F> (<t:{int(match.kickoff_at.timestamp())}:R>)",
            inline=False,
        )
    return embed


def no_open_matches_embed() -> discord.Embed:
    return discord.Embed(
        title="No open matches",
        description="There's nothing to predict right now — check back once the next fixture is synced.",
        colour=COLOUR_PENDING,
    )


def prediction_confirmation_embed(
    match: Match, prediction: Prediction, scorer_names: List[str],
) -> discord.Embed:
    side = "vs" if match.is_real_madrid_home else "@"
    home_score, away_score = prediction.predicted_home_score, prediction.predicted_away_score
    predicted_line = f"{home_score} - {away_score}" if match.is_real_madrid_home else f"{away_score} - {home_score}"

    embed = discord.Embed(
        title="✅ Prediction saved",
        description=f"**Real Madrid {side} {match.opponent}**\n{match.competition}",
        colour=COLOUR_GAME1,
    )
    embed.add_field(name="Scoreline", value=predicted_line, inline=True)
    embed.add_field(name="Cards", value=str(prediction.predicted_cards), inline=True)
    if scorer_names:
        first, rest = scorer_names[0], scorer_names[1:]
        scorer_lines = [f"⚽ **{first}** *(first)*"] + [f"⚽ {name}" for name in rest]
        embed.add_field(name="Goalscorers", value="\n".join(scorer_lines), inline=False)
    embed.add_field(
        name="Locks at",
        value=f"<t:{int(match.kickoff_at.timestamp())}:F> (<t:{int(match.kickoff_at.timestamp())}:R>)",
        inline=False,
    )
    embed.set_footer(text="You can change this prediction any time before kickoff.")
    return embed


def prediction_locked_embed(match: Match) -> discord.Embed:
    return discord.Embed(
        title="🔒 Predictions closed",
        description=(
            f"Kickoff for **Real Madrid vs {match.opponent}** was "
            f"<t:{int(match.kickoff_at.timestamp())}:R> — no more changes."
        ),
        colour=COLOUR_ERROR,
    )


def squad_list_embed(guild_name: str, players_by_position: dict) -> discord.Embed:
    embed = discord.Embed(title=f"Squad — {guild_name}", colour=COLOUR_GAME2)
    for position_label, players in players_by_position.items():
        value = "\n".join(f"• {p.name}" for p in players) if players else "*(none)*"
        embed.add_field(name=f"{position_label} ({len(players)})", value=value, inline=True)
    embed.set_footer(text="Managed via /configure squad_add and /configure squad_remove")
    return embed


def match_added_embed(match: Match) -> discord.Embed:
    side = "vs" if match.is_real_madrid_home else "@"
    embed = discord.Embed(
        title="Match added",
        description=f"**Real Madrid {side} {match.opponent}**\n{match.competition}",
        colour=COLOUR_SUCCESS,
    )
    embed.add_field(
        name="Kickoff",
        value=f"<t:{int(match.kickoff_at.timestamp())}:F> (<t:{int(match.kickoff_at.timestamp())}:R>)",
        inline=False,
    )
    embed.set_footer(text=f"Match ID: {match.id}")
    return embed
