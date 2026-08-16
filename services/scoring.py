"""
ScoringService — pure scoring functions for both games.

No I/O, no Discord, no DB session — takes plain dataclasses in, returns a
ScoreResult out. This is deliberate: it's the highest-value, easiest-to-test
piece of the whole project (see ARCHITECTURE.md §Testing strategy), and
callers (ResultService) are responsible for turning DB rows into these
inputs and the ScoreResult back into a ScoreLedger row.

Rules implemented here are the *resolved* rules from info.md §2-3 and
DECISIONS.md (2026-08-16 batch). The one still-open rule — season top
scorer/assist bonus tiering — is intentionally not implemented; calling
score_season_prediction() raises NotImplementedError until that's decided.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import List, Optional

from db.models import Position

# ─── Points tables — info.md §2.2 / §3.2-3.4, all resolved 2026-08-16 ────────

GAME1_SCORELINE = 3
GAME1_RESULT = 2
GAME1_CARDS = 1
GAME1_GOALSCORER = 1
GAME1_FIRST_GOALSCORER = 1
GAME1_PERFECT_TICKET = 5

GAME2_GOAL_BY_POSITION = {
    Position.GOALKEEPER: 6,
    Position.DEFENDER: 6,
    Position.MIDFIELDER: 5,
    Position.FORWARD: 4,
}
GAME2_GOAL_OUTSIDE_BOX_BONUS = 1
GAME2_ASSIST = 3
GAME2_RECOVERIES_PER_POINT = 3  # every 3 recoveries = 1 point
GAME2_POTM = 3
GAME2_CLEAN_SHEET_GK_DEF = 4
GAME2_CLEAN_SHEET_MID = 1
GAME2_CLEAN_SHEET_MIN_MINUTES = 60
GAME2_SAVES_PER_POINT = 3  # every 3 saves = 1 point
GAME2_PENALTY_SAVED = 5
GAME2_PENALTY_MISSED = -2
GAME2_YELLOW_CARD = -1
GAME2_RED_CARD = -3  # includes the yellow-card deduction if it was an upgrade — never stacked
GAME2_OWN_GOAL = -2


# ─── Inputs ────────────────────────────────────────────────────────────────────

@dataclass
class MatchResultInput:
    final_home_score: int
    final_away_score: int
    is_real_madrid_home: bool
    # Real Madrid goalscorer player ids, in chronological order (first = first scorer).
    rm_scorer_ids: List[int] = field(default_factory=list)
    total_cards: int = 0


@dataclass
class PredictionInput:
    predicted_home_score: int
    predicted_away_score: int
    predicted_scorer_ids: List[int] = field(default_factory=list)  # first entry = first-scorer pick
    predicted_cards: int = 0


@dataclass
class PlayerFantasyStatsInput:
    position: Position
    minutes: int = 0
    goals: int = 0
    goals_outside_box: int = 0
    assists: int = 0
    recoveries: int = 0
    saves: int = 0
    goals_conceded: int = 0
    penalty_missed: bool = False
    penalty_saved: bool = False
    player_of_the_match: bool = False
    yellow_cards: int = 0
    red_cards: int = 0
    own_goals: int = 0


@dataclass
class FantasySquadInput:
    """One entry per one of the 5 squad picks. No GK slot in v1 — see DECISIONS.md."""
    player_stats: List[PlayerFantasyStatsInput]


@dataclass
class ScoreResult:
    points: int
    breakdown: dict


# ─── Game 1 ────────────────────────────────────────────────────────────────────

def _result_sign(home: int, away: int) -> int:
    """-1 away win, 0 draw, 1 home win."""
    return (home > away) - (home < away)


def score_prediction(prediction: PredictionInput, result: MatchResultInput) -> ScoreResult:
    breakdown: dict = {}

    scoreline_correct = (
        prediction.predicted_home_score == result.final_home_score
        and prediction.predicted_away_score == result.final_away_score
    )
    if scoreline_correct:
        breakdown["scoreline"] = GAME1_SCORELINE

    result_correct = _result_sign(prediction.predicted_home_score, prediction.predicted_away_score) == _result_sign(
        result.final_home_score, result.final_away_score
    )
    if result_correct:
        breakdown["result"] = GAME1_RESULT

    cards_correct = prediction.predicted_cards == result.total_cards
    if cards_correct:
        breakdown["cards"] = GAME1_CARDS

    # Multiset intersection — a player predicted twice only scores twice if
    # they actually scored twice.
    predicted_counts = Counter(prediction.predicted_scorer_ids)
    actual_counts = Counter(result.rm_scorer_ids)
    correct_scorer_picks = sum((predicted_counts & actual_counts).values())
    if correct_scorer_picks:
        breakdown["goalscorer"] = correct_scorer_picks * GAME1_GOALSCORER

    actual_first_scorer = result.rm_scorer_ids[0] if result.rm_scorer_ids else None
    predicted_first_scorer = prediction.predicted_scorer_ids[0] if prediction.predicted_scorer_ids else None
    first_scorer_correct = (
        actual_first_scorer is not None and predicted_first_scorer == actual_first_scorer
    )
    if first_scorer_correct:
        breakdown["first_goalscorer"] = GAME1_FIRST_GOALSCORER

    # Perfect ticket (2026-08-16 resolution): result, scoreline, the FULL
    # scorer set (no missing/extra picks), first scorer, and cards all
    # exactly correct simultaneously.
    scorer_set_exact = predicted_counts == actual_counts
    perfect_ticket = (
        scoreline_correct
        and result_correct
        and cards_correct
        and scorer_set_exact
        and first_scorer_correct
    )
    if perfect_ticket:
        breakdown["perfect_ticket"] = GAME1_PERFECT_TICKET

    return ScoreResult(points=sum(breakdown.values()), breakdown=breakdown)


def score_season_prediction(*args, **kwargs) -> ScoreResult:
    """
    Top scorer / top assist season bonus (info.md §2.3, "up to 15 points").
    Tiering rule (exact match vs. proximity-based partial credit) is not yet
    decided — see info.md §8 and DECISIONS.md. Deliberately unimplemented
    rather than guessed at.
    """
    raise NotImplementedError(
        "Season prediction scoring is pending a product decision on the "
        "'up to 15 points' tiering rule — see info.md §8."
    )


# ─── Game 2 ────────────────────────────────────────────────────────────────────

def _score_player(stats: PlayerFantasyStatsInput) -> dict:
    breakdown: dict = {}

    if stats.goals:
        breakdown["goals"] = stats.goals * GAME2_GOAL_BY_POSITION[stats.position]
    if stats.goals_outside_box:
        breakdown["goals_outside_box_bonus"] = stats.goals_outside_box * GAME2_GOAL_OUTSIDE_BOX_BONUS
    if stats.assists:
        breakdown["assists"] = stats.assists * GAME2_ASSIST
    if stats.recoveries:
        recovery_points = stats.recoveries // GAME2_RECOVERIES_PER_POINT
        if recovery_points:
            breakdown["recoveries"] = recovery_points
    if stats.player_of_the_match:
        breakdown["player_of_the_match"] = GAME2_POTM

    clean_sheet = stats.goals_conceded == 0 and stats.minutes >= GAME2_CLEAN_SHEET_MIN_MINUTES
    if clean_sheet:
        if stats.position in (Position.GOALKEEPER, Position.DEFENDER):
            breakdown["clean_sheet"] = GAME2_CLEAN_SHEET_GK_DEF
        elif stats.position == Position.MIDFIELDER:
            breakdown["clean_sheet"] = GAME2_CLEAN_SHEET_MID

    if stats.saves:
        save_points = stats.saves // GAME2_SAVES_PER_POINT
        if save_points:
            breakdown["saves"] = save_points
    if stats.penalty_saved:
        breakdown["penalty_saved"] = GAME2_PENALTY_SAVED
    if stats.penalty_missed:
        breakdown["penalty_missed"] = GAME2_PENALTY_MISSED

    # A straight red already includes the yellow-card deduction if it was an
    # upgrade (info.md §3.4) — never stack a yellow deduction with a red one
    # for the same player in the same match.
    if stats.red_cards:
        breakdown["red_card"] = stats.red_cards * GAME2_RED_CARD
    elif stats.yellow_cards:
        breakdown["yellow_card"] = stats.yellow_cards * GAME2_YELLOW_CARD

    if stats.own_goals:
        breakdown["own_goal"] = stats.own_goals * GAME2_OWN_GOAL

    return breakdown


def score_fantasy_squad(squad: FantasySquadInput) -> ScoreResult:
    total_breakdown: dict = {}
    for i, player_stats in enumerate(squad.player_stats):
        player_breakdown = _score_player(player_stats)
        for category, points in player_breakdown.items():
            total_breakdown[f"player_{i}_{category}"] = points

    return ScoreResult(points=sum(total_breakdown.values()), breakdown=total_breakdown)
