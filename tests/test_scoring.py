"""
Exhaustive tests for ScoringService against the resolved rules in info.md
§2-3 / DECISIONS.md (2026-08-16). Pure functions, no fixtures/mocking needed.
"""
import pytest

from db.models import Position
from services.scoring import (
    FantasySquadInput,
    MatchResultInput,
    PlayerFantasyStatsInput,
    PredictionInput,
    score_fantasy_squad,
    score_prediction,
    score_season_prediction,
)

# ─── Game 1: per-match predictions ─────────────────────────────────────────────

def test_perfect_ticket_awards_all_categories_plus_bonus():
    result = MatchResultInput(
        final_home_score=3, final_away_score=1, is_real_madrid_home=True,
        rm_scorer_ids=[10, 20, 10], total_cards=4,
    )
    prediction = PredictionInput(
        predicted_home_score=3, predicted_away_score=1,
        predicted_scorer_ids=[10, 20, 10], predicted_cards=4,
    )
    r = score_prediction(prediction, result)
    assert r.breakdown == {
        "scoreline": 3, "result": 2, "cards": 1,
        "goalscorer": 3, "first_goalscorer": 1, "perfect_ticket": 5,
    }
    assert r.points == 15


def test_correct_result_wrong_scoreline_only_scores_result():
    result = MatchResultInput(final_home_score=3, final_away_score=1, is_real_madrid_home=True, total_cards=5)
    prediction = PredictionInput(predicted_home_score=2, predicted_away_score=1, predicted_cards=1)
    r = score_prediction(prediction, result)
    assert r.breakdown == {"result": 2}
    assert r.points == 2


def test_wrong_result_scores_nothing_from_scoreline_or_result():
    result = MatchResultInput(final_home_score=1, final_away_score=2, is_real_madrid_home=True)
    prediction = PredictionInput(predicted_home_score=2, predicted_away_score=1)
    r = score_prediction(prediction, result)
    assert "scoreline" not in r.breakdown
    assert "result" not in r.breakdown


def test_draw_predicted_correctly_scores_result_even_with_wrong_scoreline():
    result = MatchResultInput(final_home_score=2, final_away_score=2, is_real_madrid_home=True, total_cards=5)
    prediction = PredictionInput(predicted_home_score=1, predicted_away_score=1, predicted_cards=1)
    r = score_prediction(prediction, result)
    assert r.breakdown == {"result": 2}


def test_cards_exact_match_scores_one_point():
    result = MatchResultInput(final_home_score=0, final_away_score=0, is_real_madrid_home=True, total_cards=3)
    prediction = PredictionInput(predicted_home_score=0, predicted_away_score=0, predicted_cards=3)
    r = score_prediction(prediction, result)
    assert r.breakdown["cards"] == 1


def test_cards_wrong_scores_nothing_for_cards():
    result = MatchResultInput(final_home_score=0, final_away_score=0, is_real_madrid_home=True, total_cards=3)
    prediction = PredictionInput(predicted_home_score=0, predicted_away_score=0, predicted_cards=2)
    r = score_prediction(prediction, result)
    assert "cards" not in r.breakdown


def test_partial_goalscorer_match_scores_only_correct_picks():
    result = MatchResultInput(
        final_home_score=2, final_away_score=0, is_real_madrid_home=True, rm_scorer_ids=[10, 20],
    )
    prediction = PredictionInput(
        predicted_home_score=2, predicted_away_score=0, predicted_scorer_ids=[10, 99],
    )
    r = score_prediction(prediction, result)
    assert r.breakdown["goalscorer"] == 1
    assert "perfect_ticket" not in r.breakdown


def test_duplicate_scorer_prediction_only_credited_up_to_actual_occurrences():
    # Predicted player 10 twice, but they only actually scored once.
    result = MatchResultInput(final_home_score=1, final_away_score=0, is_real_madrid_home=True, rm_scorer_ids=[10])
    prediction = PredictionInput(predicted_home_score=1, predicted_away_score=0, predicted_scorer_ids=[10, 10])
    r = score_prediction(prediction, result)
    assert r.breakdown["goalscorer"] == 1  # not 2


def test_duplicate_scorer_prediction_credited_twice_if_actually_scored_twice():
    result = MatchResultInput(final_home_score=2, final_away_score=0, is_real_madrid_home=True, rm_scorer_ids=[10, 10])
    prediction = PredictionInput(predicted_home_score=2, predicted_away_score=0, predicted_scorer_ids=[10, 10])
    r = score_prediction(prediction, result)
    assert r.breakdown["goalscorer"] == 2


def test_first_goalscorer_correct_awards_bonus():
    result = MatchResultInput(final_home_score=2, final_away_score=0, is_real_madrid_home=True, rm_scorer_ids=[10, 20])
    prediction = PredictionInput(predicted_home_score=2, predicted_away_score=0, predicted_scorer_ids=[10, 20])
    r = score_prediction(prediction, result)
    assert r.breakdown["first_goalscorer"] == 1


def test_first_goalscorer_wrong_blocks_bonus_and_perfect_ticket_even_if_set_matches():
    # Same two scorers, wrong order — full set match but first-scorer wrong.
    result = MatchResultInput(final_home_score=2, final_away_score=0, is_real_madrid_home=True, rm_scorer_ids=[10, 20])
    prediction = PredictionInput(predicted_home_score=2, predicted_away_score=0, predicted_scorer_ids=[20, 10])
    r = score_prediction(prediction, result)
    assert "first_goalscorer" not in r.breakdown
    assert "perfect_ticket" not in r.breakdown
    assert r.breakdown["goalscorer"] == 2  # set-match points still apply


def test_no_goals_no_first_scorer_point_even_with_matching_empty_picks():
    result = MatchResultInput(final_home_score=0, final_away_score=0, is_real_madrid_home=True, rm_scorer_ids=[])
    prediction = PredictionInput(predicted_home_score=0, predicted_away_score=0, predicted_scorer_ids=[])
    r = score_prediction(prediction, result)
    assert "first_goalscorer" not in r.breakdown
    # Everything else about a correctly-predicted 0-0 should still score.
    assert r.breakdown["scoreline"] == 3
    assert r.breakdown["result"] == 2


def test_extra_predicted_scorer_beyond_actual_blocks_perfect_ticket():
    result = MatchResultInput(
        final_home_score=1, final_away_score=0, is_real_madrid_home=True, rm_scorer_ids=[10], total_cards=2,
    )
    prediction = PredictionInput(
        predicted_home_score=1, predicted_away_score=0, predicted_scorer_ids=[10, 20], predicted_cards=2,
    )
    r = score_prediction(prediction, result)
    assert r.breakdown["goalscorer"] == 1  # the correct one still counts
    assert "perfect_ticket" not in r.breakdown  # but the set wasn't exact


def test_season_prediction_scoring_is_not_yet_implemented():
    with pytest.raises(NotImplementedError):
        score_season_prediction()


# ─── Game 2: fantasy squad ─────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "position,expected",
    [
        (Position.GOALKEEPER, 6),
        (Position.DEFENDER, 6),
        (Position.MIDFIELDER, 5),
        (Position.FORWARD, 4),
    ],
)
def test_goal_points_by_position(position, expected):
    stats = PlayerFantasyStatsInput(position=position, goals=1)
    r = score_fantasy_squad(FantasySquadInput(player_stats=[stats]))
    assert r.breakdown["player_0_goals"] == expected


def test_goal_from_outside_box_adds_bonus_point():
    stats = PlayerFantasyStatsInput(position=Position.FORWARD, goals=1, goals_outside_box=1)
    r = score_fantasy_squad(FantasySquadInput(player_stats=[stats]))
    assert r.breakdown["player_0_goals"] == 4
    assert r.breakdown["player_0_goals_outside_box_bonus"] == 1


def test_assist_scores_three_points():
    stats = PlayerFantasyStatsInput(position=Position.MIDFIELDER, assists=2)
    r = score_fantasy_squad(FantasySquadInput(player_stats=[stats]))
    assert r.breakdown["player_0_assists"] == 6


def test_no_playing_time_points_exist_at_all():
    # 2026-08-16 resolution: playing-time points removed entirely.
    # goals_conceded=1 so this doesn't incidentally trigger a clean sheet.
    stats = PlayerFantasyStatsInput(position=Position.MIDFIELDER, minutes=90, goals_conceded=1)
    r = score_fantasy_squad(FantasySquadInput(player_stats=[stats]))
    assert r.points == 0
    assert not any("minute" in k for k in r.breakdown)


@pytest.mark.parametrize("recoveries,expected_points", [(2, None), (3, 1), (5, 1), (6, 2)])
def test_recoveries_every_three_equals_one_point(recoveries, expected_points):
    stats = PlayerFantasyStatsInput(position=Position.MIDFIELDER, recoveries=recoveries)
    r = score_fantasy_squad(FantasySquadInput(player_stats=[stats]))
    if expected_points is None:
        assert "player_0_recoveries" not in r.breakdown
    else:
        assert r.breakdown["player_0_recoveries"] == expected_points


def test_player_of_the_match_scores_three():
    stats = PlayerFantasyStatsInput(position=Position.FORWARD, player_of_the_match=True)
    r = score_fantasy_squad(FantasySquadInput(player_stats=[stats]))
    assert r.breakdown["player_0_player_of_the_match"] == 3


@pytest.mark.parametrize(
    "position,expected",
    [(Position.GOALKEEPER, 4), (Position.DEFENDER, 4), (Position.MIDFIELDER, 1)],
)
def test_clean_sheet_points_by_position(position, expected):
    stats = PlayerFantasyStatsInput(position=position, minutes=90, goals_conceded=0)
    r = score_fantasy_squad(FantasySquadInput(player_stats=[stats]))
    assert r.breakdown["player_0_clean_sheet"] == expected


def test_clean_sheet_not_awarded_to_forward():
    stats = PlayerFantasyStatsInput(position=Position.FORWARD, minutes=90, goals_conceded=0)
    r = score_fantasy_squad(FantasySquadInput(player_stats=[stats]))
    assert "player_0_clean_sheet" not in r.breakdown


def test_clean_sheet_requires_at_least_sixty_minutes():
    stats = PlayerFantasyStatsInput(position=Position.DEFENDER, minutes=59, goals_conceded=0)
    r = score_fantasy_squad(FantasySquadInput(player_stats=[stats]))
    assert "player_0_clean_sheet" not in r.breakdown


def test_clean_sheet_requires_zero_conceded():
    stats = PlayerFantasyStatsInput(position=Position.DEFENDER, minutes=90, goals_conceded=1)
    r = score_fantasy_squad(FantasySquadInput(player_stats=[stats]))
    assert "player_0_clean_sheet" not in r.breakdown


@pytest.mark.parametrize("saves,expected_points", [(2, None), (3, 1), (7, 2)])
def test_saves_every_three_equals_one_point(saves, expected_points):
    stats = PlayerFantasyStatsInput(position=Position.GOALKEEPER, saves=saves)
    r = score_fantasy_squad(FantasySquadInput(player_stats=[stats]))
    if expected_points is None:
        assert "player_0_saves" not in r.breakdown
    else:
        assert r.breakdown["player_0_saves"] == expected_points


def test_penalty_saved_scores_five():
    stats = PlayerFantasyStatsInput(position=Position.GOALKEEPER, penalty_saved=True)
    r = score_fantasy_squad(FantasySquadInput(player_stats=[stats]))
    assert r.breakdown["player_0_penalty_saved"] == 5


def test_penalty_missed_scores_minus_two():
    stats = PlayerFantasyStatsInput(position=Position.FORWARD, penalty_missed=True)
    r = score_fantasy_squad(FantasySquadInput(player_stats=[stats]))
    assert r.breakdown["player_0_penalty_missed"] == -2


def test_yellow_card_scores_minus_one():
    stats = PlayerFantasyStatsInput(position=Position.DEFENDER, yellow_cards=1)
    r = score_fantasy_squad(FantasySquadInput(player_stats=[stats]))
    assert r.breakdown["player_0_yellow_card"] == -1


def test_red_card_scores_minus_three():
    stats = PlayerFantasyStatsInput(position=Position.DEFENDER, red_cards=1)
    r = score_fantasy_squad(FantasySquadInput(player_stats=[stats]))
    assert r.breakdown["player_0_red_card"] == -3


def test_red_card_does_not_stack_with_yellow_deduction():
    # A straight red already includes the yellow-card deduction if upgraded —
    # info.md §3.4. Never -1 and -3 both for the same player/match.
    stats = PlayerFantasyStatsInput(position=Position.DEFENDER, yellow_cards=1, red_cards=1)
    r = score_fantasy_squad(FantasySquadInput(player_stats=[stats]))
    assert r.breakdown["player_0_red_card"] == -3
    assert "player_0_yellow_card" not in r.breakdown


def test_own_goal_scores_minus_two():
    stats = PlayerFantasyStatsInput(position=Position.DEFENDER, own_goals=1)
    r = score_fantasy_squad(FantasySquadInput(player_stats=[stats]))
    assert r.breakdown["player_0_own_goal"] == -2


def test_full_squad_of_five_sums_all_players_independently():
    squad = FantasySquadInput(player_stats=[
        PlayerFantasyStatsInput(position=Position.DEFENDER, goals=1, minutes=90, goals_conceded=0),  # 6 + 4
        PlayerFantasyStatsInput(position=Position.DEFENDER, yellow_cards=1),                          # -1
        PlayerFantasyStatsInput(position=Position.MIDFIELDER, assists=1),                             # 3
        PlayerFantasyStatsInput(position=Position.MIDFIELDER, recoveries=6),                          # 2
        PlayerFantasyStatsInput(position=Position.FORWARD, goals=2, player_of_the_match=True),        # 8 + 3
    ])
    r = score_fantasy_squad(squad)
    assert r.points == (6 + 4) + (-1) + 3 + 2 + (8 + 3)


def test_squad_with_no_stats_scores_zero():
    squad = FantasySquadInput(player_stats=[PlayerFantasyStatsInput(position=Position.MIDFIELDER)])
    r = score_fantasy_squad(squad)
    assert r.points == 0
    assert r.breakdown == {}
