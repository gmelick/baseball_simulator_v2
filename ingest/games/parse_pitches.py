"""Parse step: one game's feed into one row per pitch."""

from __future__ import annotations

import math
from typing import Any

from ingest.games import fetch_game
from ingest.games.check_pitch_rows import (
    _MAX_ASSIST_SLOTS,
    _MAX_PUTOUT_SLOTS,
    _MAX_THROWING_ERROR_SLOTS,
)
from ingest.games.parse_game_details import (
    _manager_from_coaches,
    _resolve_venue,
)
from ingest.games.parse_play_events import extract_play_events
from ingest.mlb import client as mlb_client

# ---------------------------------------------------------------------------
# The feed parser
# ---------------------------------------------------------------------------


def _fetch_game_pitches(
    game_pk: int,
    batter_hand_cache: dict[int, str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch one game's live feed and parse it into pitch rows.

    Returns ``(pitch_rows, game_dict)``:
      - ``pitch_rows``: one dict per pitch, ready for ``_build_row_dict``.
      - ``game_dict``: the feed/live response. It also carries the managers under
        ``_managers`` (for ``_ensure_prerequisites``) and the non-pitch events
        under ``_play_events``.

    ``batter_hand_cache`` is shared across games, so each batter's hand is
    fetched once.
    """
    game_dict = fetch_game._connect(
        mlb_client.GAME_FEED_URL.format(game_pk=game_pk) + "?hydrate=alignment"
    )

    game_date = game_dict["gameData"]["datetime"]["officialDate"]
    home_team_id = game_dict["gameData"]["teams"]["home"]["id"]
    home_team = game_dict["gameData"]["teams"]["home"]["abbreviation"]
    away_team_id = game_dict["gameData"]["teams"]["away"]["id"]
    away_team = game_dict["gameData"]["teams"]["away"]["abbreviation"]
    # A neutral-site game can ship with no gameData.venue at all.
    venue_id, venue_name = _resolve_venue(game_pk, game_dict["gameData"])

    home_coaches = fetch_game._connect(
        mlb_client.COACHES_URL.format(team_id=home_team_id) + f"?date={game_date}"
    ).get("roster", [])
    home_manager_id, home_manager_name = _manager_from_coaches(game_pk, "home", home_coaches)

    away_coaches = fetch_game._connect(
        mlb_client.COACHES_URL.format(team_id=away_team_id) + f"?date={game_date}"
    ).get("roster", [])
    away_manager_id, away_manager_name = _manager_from_coaches(game_pk, "away", away_coaches)

    home_score_before, away_score_before = 0, 0
    outs = 0
    prev_half = "bottom"
    pitch_rows: list[dict[str, Any]] = []
    # The non-pitch events (pickoff, stepoff, balk, intentional walk) go to
    # raw.play_events. A pitch row cannot hold them: an intentional walk is
    # signalled, not thrown, so its play has NO pitch events.
    play_event_rows: list[dict[str, Any]] = []
    # The base state ENTERING the current play, tracked per play. The per-pitch
    # `offense` block cannot supply it for a play with no pitch, the case
    # raw.play_events exists for. It carries the previous play's post-play state
    # and resets at each half-inning.
    runners_state_before = 0

    for play in game_dict["liveData"]["plays"]["allPlays"]:
        at_bat_number = play["atBatIndex"] + 1
        inning = play["about"]["inning"]
        top_bot = play["about"]["halfInning"]
        if top_bot != prev_half:
            outs = 0
            runners_state_before = 0
        # Move the half-inning marker per play, not per pitch. Per pitch, a play
        # with no pitch (an intentional walk) skips it, and the next play resets
        # the base state a second time.
        prev_half = top_bot
        # An extra-inning half starts with the automatic runner on second, and
        # the reset above just erased him. The feed announces him with an
        # `action` playEvent of eventType `runner_placed` that carries the base
        # (`base: 2`). The event can sit at any index of the half's first play,
        # so every playEvent is scanned; the runner is aboard from the first pitch.
        for _ev in play.get("playEvents") or []:
            if str(((_ev.get("details") or {}).get("eventType")) or "") == "runner_placed":
                _placed_base = _ev.get("base")
                if _placed_base in (1, 2, 3):
                    runners_state_before |= 1 << (int(_placed_base) - 1)
        # The out count ENTERING the play, read from the payload, not accumulated.
        # `playEvents[0].count.outs` is the state entering the play;
        # `play.count.outs` is the state after it. A play with no events (an
        # intentional walk) keeps the value carried from the previous play.
        _first_events = play.get("playEvents") or []
        if _first_events:
            outs = int((_first_events[0].get("count") or {}).get("outs") or 0)
        play_event_rows.extend(
            extract_play_events(
                play,
                game_pk=game_pk,
                game_date=game_date,
                # The caller holds the season and stamps the pitch rows later. An
                # MLB season never spans two calendar years, so the official
                # date's year is the season.
                season=int(str(game_date)[:4]),
                outs_before_play=outs,
                runners_state_before=runners_state_before,
                # The PRE-play score, as the pitch rows record it. The play's own
                # `result` scores are post-play.
                home_score_before=home_score_before,
                away_score_before=away_score_before,
            )
        )
        # Carry the post-play base state to the next play. This runs after the
        # extract call has used the pre-play value.
        _matchup = play.get("matchup") or {}
        runners_state_before = (
            (1 if _matchup.get("postOnFirst") else 0)
            + (2 if _matchup.get("postOnSecond") else 0)
            + (4 if _matchup.get("postOnThird") else 0)
        )
        balls, strikes = 0, 0
        # Bind the post-play score per play. The pitch loop assigns it, but the
        # score sync after the loop reads it: Python evaluates a `.get(key,
        # default)` default eagerly. Without this line, a first play with no
        # pitch raises NameError.
        home_score_after, away_score_after = home_score_before, away_score_before
        play_description = play["result"].get("description", "")
        event = ""
        pinch_hitter = pinch_runner = pitcher_sub = defensive_sub = False

        for i in range(len(play["playEvents"])):
            # --- Substitutions ---
            # A flag latches on the non-pitch event where the substitution
            # happens, and the reset after the append below clears it. So the
            # flag lands on the first pitch AFTER the substitution, not on every
            # pitch of the plate appearance.
            sub_event = play["playEvents"][i]
            if not sub_event["isPitch"]:
                evt_type = sub_event.get("details", {}).get("eventType", "")
                if evt_type == "defensive_substitution":
                    defensive_sub = True
                if evt_type == "pitching_substitution":
                    pitcher_sub = True
                if evt_type == "offensive_substitution":
                    pos_code = sub_event.get("position", {}).get("code", "")
                    if pos_code == "11":
                        pinch_hitter = True
                    if pos_code == "12":
                        pinch_runner = True
                continue

            # --- Pre-pitch runner state ---
            offense = play["playEvents"][i]["offense"]
            pre_runner_1b = offense.get("first", {}).get("id", "")
            pre_runner_2b = offense.get("second", {}).get("id", "")
            pre_runner_3b = offense.get("third", {}).get("id", "")

            # --- The non-pitch events after this pitch (steals, wild pitches) ---
            sb_attempt_2b = sb_attempt_3b = sb_attempt_home = False
            sb_success_2b = sb_success_3b = sb_success_home = False
            wild_pitch_passed_ball = False
            a = 1
            while True:
                if i + a < len(play["playEvents"]) and not play["playEvents"][i + a]["isPitch"]:
                    et = play["playEvents"][i + a].get("details", {}).get("eventType", "")
                    if et in ("stolen_base_2b", "caught_stealing_2b"):
                        sb_attempt_2b = True
                        if et == "stolen_base_2b":
                            sb_success_2b = True
                    if et in ("stolen_base_3b", "caught_stealing_3b"):
                        sb_attempt_3b = True
                        if et == "stolen_base_3b":
                            sb_success_3b = True
                    if et in ("stolen_base_home", "caught_stealing_home"):
                        sb_attempt_home = True
                        if et == "stolen_base_home":
                            sb_success_home = True
                    if et in ("wild_pitch", "passed_ball"):
                        wild_pitch_passed_ball = True
                else:
                    max_play_index = i + a - 1
                    break
                a += 1

            play_event = play["playEvents"][i]

            bat_score = away_score_before if top_bot == "top" else home_score_before
            field_score = home_score_before if top_bot == "top" else away_score_before

            pitch_number = play_event["pitchNumber"]
            pitcher = play_event["defense"]["pitcher"]["id"]
            pitcher_hand = play_event["defense"]["pitcher"]["pitchHand"]["code"]
            batter = play_event["offense"]["batter"]["id"]
            bat_side = play_event["offense"]["batter"]["batSide"]["code"]

            if batter in batter_hand_cache:
                bat_hand = batter_hand_cache[batter]
            else:
                bat_hand = fetch_game._connect(
                    f"{mlb_client.MLB_BASE}{play_event['offense']['batter']['link']}"
                )["people"][0]["batSide"]["code"]
                batter_hand_cache[batter] = bat_hand

            defense = play_event["defense"]
            catcher = defense["catcher"]["id"]
            first_base = defense["first"]["id"]
            second_base = defense["second"]["id"]
            third_base = defense["third"]["id"]
            shortstop = defense["shortstop"]["id"]
            left_field = defense["left"]["id"]
            center_field = defense["center"]["id"]
            right_field = defense["right"]["id"]

            if play_event["index"] == play["pitchIndex"][-1]:
                event = play["result"]["eventType"]

            pd_data = play_event["pitchData"]
            pitch_code = play_event["details"]["code"]
            pitch_code_description = play_event["details"]["description"]
            pitch_type = play_event["details"].get("type", {"code": ""}).get("code", "")
            pitch_type_description = play_event["details"].get("type", {"description": ""})[
                "description"
            ]
            strike_zone_top = pd_data["strikeZoneTop"]
            strike_zone_bottom = pd_data["strikeZoneBottom"]
            start_speed = pd_data.get("startSpeed", "")
            end_speed = pd_data.get("endSpeed", "")
            coords = pd_data["coordinates"]
            release_x = coords.get("x0", "")
            release_y = coords.get("y0", "")
            release_z = coords.get("z0", "")
            velocity_x = coords.get("vX0", "")
            velocity_y = coords.get("vY0", "")
            velocity_z = coords.get("vZ0", "")
            acceleration_x = coords.get("aX", "")
            acceleration_y = coords.get("aY", "")
            acceleration_z = coords.get("aZ", "")
            pfx_x = coords.get("pfxX", "")
            pfx_z = coords.get("pfxZ", "")
            p_x = coords.get("pX", "")
            p_z = coords.get("pZ", "")
            x = coords.get("x", "")
            y = coords.get("y", "")
            breaks = pd_data["breaks"]
            spin_rate = breaks.get("spinRate", "")
            spin_direction = breaks.get("spinDirection", "")
            break_angle = breaks.get("breakAngle", "")
            break_length = breaks.get("breakLength", "")
            break_y = breaks.get("breakY", "")
            break_vertical = breaks.get("breakVertical", "")
            break_vertical_induced = breaks.get("breakVerticalInduced", "")
            break_horizontal = breaks.get("breakHorizontal", "")
            zone = pd_data.get("zone", "")
            extension = pd_data.get("extension", "")

            launch_speed = launch_angle = total_distance = ""
            coord_x = coord_y = spray_angle = batted_ball_type = hit_location = ""
            if "hitData" in play_event:
                hd = play_event["hitData"]
                launch_speed = hd.get("launchSpeed", "")
                launch_angle = hd.get("launchAngle", "")
                total_distance = hd.get("totalDistance", "")
                coord_x = hd["coordinates"].get("coordX", "")
                coord_y = hd["coordinates"].get("coordY", "")
                if coord_x != "" and coord_y != "":
                    # A coord_y above 198.27 is BEHIND home plate (a foul pop into
                    # the backstop). `atan` mirrors it into fair ground, and its
                    # true angle lies outside +/-90 degrees, which the pull and
                    # opposite-field thresholds cannot represent. So spray_angle
                    # stays NULL rather than record a false direction.
                    if coord_y > 198.27:
                        spray_angle = ""
                    elif coord_y == 198.27:
                        spray_angle = 90 if coord_x > 125.42 else -90
                    else:
                        # `math.atan`, not `np.arctan`: numpy would load OpenBLAS
                        # and its libraries into every ETL process.
                        spray_angle = math.atan((coord_x - 125.42) / (198.27 - coord_y)) * (
                            180 / math.pi
                        )
                batted_ball_type = hd["trajectory"]
                hit_location = hd.get("location", "")

            # COUNT the outs this pitch caused; do not derive them. `count.outs`
            # is the play's entering total, the same on every pitch of the play,
            # so no subtraction gives one pitch's outs. The runner loop below
            # counts them, baserunning outs included.
            outs_on_pitch = 0
            runner_on_first_score = runner_on_second_score = runner_on_third_score = False
            home_score_after = home_score_before
            away_score_after = away_score_before
            runs = earned_runs = rbis = 0
            fielded_by = of_assist = fielding_error = dropped_ball = ""
            assist_dict: dict[str, Any] = {}
            putout_dict: dict[str, Any] = {}
            throwing_error_dict: dict[str, Any] = {}
            assist_tracker = putout_tracker = throwing_error_tracker = 1
            # raw.pitches has field_assist_1..5, field_putout_1..3 and
            # throwing_error_1..2. A credit past the last slot (a rundown with
            # many runners) sets this flag, so a reader can exclude or measure
            # those plays instead of under-counting the credits.
            field_assist_6_plus = False
            post_runner_1b = pre_runner_1b
            post_runner_2b = pre_runner_2b
            post_runner_3b = pre_runner_3b
            runner_1b_out_advancing = runner_2b_out_advancing = runner_3b_out_advancing = False

            for runner in play["runners"]:
                if i <= runner["details"]["playIndex"] <= max_play_index:
                    for credit in runner.get("credits", []):
                        c = credit["credit"]
                        pid = credit["player"]["id"]
                        if fielded_by == "":
                            fielded_by = pid
                        if c == "f_putout":
                            if putout_tracker <= _MAX_PUTOUT_SLOTS:
                                putout_dict[f"field_putout_{putout_tracker}"] = pid
                            else:
                                field_assist_6_plus = True
                            putout_tracker += 1
                        elif c == "f_assist":
                            if assist_tracker <= _MAX_ASSIST_SLOTS:
                                assist_dict[f"field_assist_{assist_tracker}"] = pid
                            else:
                                field_assist_6_plus = True
                            assist_tracker += 1
                        elif c == "f_throwing_error":
                            if throwing_error_tracker <= _MAX_THROWING_ERROR_SLOTS:
                                throwing_error_dict[f"throwing_error_{throwing_error_tracker}"] = (
                                    pid
                                )
                            else:
                                field_assist_6_plus = True
                            throwing_error_tracker += 1
                        elif c == "f_assist_of":
                            of_assist = pid
                        elif c == "f_fielded_ball":
                            fielded_by = pid
                        elif c == "f_fielding_error":
                            fielding_error = pid
                        elif c == "f_error_dropped_ball":
                            dropped_ball = pid
                    # A runner thrown out advancing on a batted ball (not on a
                    # steal, and not the batter). The feed sets isOut=True and an
                    # empty movement.end on these plays.
                    if runner["movement"].get("isOut", False):
                        rid = runner["details"]["runner"]["id"]
                        is_sb_play = sb_attempt_2b or sb_attempt_3b or sb_attempt_home
                        is_batter = rid == batter
                        if not is_sb_play and not is_batter:
                            if rid == pre_runner_1b:
                                runner_1b_out_advancing = True
                            elif rid == pre_runner_2b:
                                runner_2b_out_advancing = True
                            elif rid == pre_runner_3b:
                                runner_3b_out_advancing = True
                        if rid == post_runner_1b:
                            post_runner_1b = ""
                        if rid == post_runner_2b:
                            post_runner_2b = ""
                        if rid == post_runner_3b:
                            post_runner_3b = ""
                        # The pitch that CAUSED the out owns it. The runner sits in
                        # the `[i .. max_play_index]` window, so an index other
                        # than `i` is a non-pitch event after this pitch. Such an
                        # out lands elsewhere:
                        #   * a pickoff-family out -> `raw.play_events`
                        #   * a caught stealing during the plate appearance -> the
                        #     `sb_attempt_*` / `sb_success_*` columns of this row,
                        #     which the innings-pitched formula counts
                        #   * a strikeout the feed anchors to a trailing `no_pitch`
                        #     event -> the plate appearance's `events` column
                        #   * a runner out on an `other_out` / `wild_pitch` action
                        #     that does not end the plate appearance reaches NO
                        #     table: a small loss, accepted and documented in
                        #     db/statcast_codes.py.
                        if runner["details"].get("playIndex") == i:
                            outs_on_pitch += 1
                        # A retired runner cannot also score or reach a base. The
                        # feed normally leaves `end` null on an out (the base is
                        # in `outBase`), but not for every event type. Without
                        # this `continue`, an `end` would re-seat the runner on the
                        # base just cleared.
                        continue
                    if runner["movement"]["end"] == "score":
                        rid = runner["details"]["runner"]["id"]
                        runs += 1
                        if runner["details"].get("earned", False):
                            earned_runs += 1
                        if runner["details"].get("rbi", False):
                            rbis += 1
                        if top_bot == "top":
                            away_score_after += 1
                        else:
                            home_score_after += 1
                        if rid == pre_runner_1b:
                            runner_on_first_score = True
                            if rid == post_runner_1b:
                                post_runner_1b = ""
                        if rid == pre_runner_2b:
                            runner_on_second_score = True
                            if rid == post_runner_2b:
                                post_runner_2b = ""
                        if rid == pre_runner_3b:
                            runner_on_third_score = True
                            if rid == post_runner_3b:
                                post_runner_3b = ""
                    if runner["movement"]["end"] == "3B":
                        post_runner_3b = runner["details"]["runner"]["id"]
                        if post_runner_3b == post_runner_2b:
                            post_runner_2b = ""
                        if post_runner_3b == post_runner_1b:
                            post_runner_1b = ""
                    if runner["movement"]["end"] == "2B":
                        post_runner_2b = runner["details"]["runner"]["id"]
                        if post_runner_2b == post_runner_1b:
                            post_runner_1b = ""
                    if runner["movement"]["end"] == "1B":
                        post_runner_1b = runner["details"]["runner"]["id"]

            # The parser's names; COLUMN_RENAME maps them to the column names in
            # _build_row_dict().
            raw_row = {
                "game_pk": game_pk,
                "game_date": game_date,
                "venue_id": venue_id,
                "venue": venue_name,
                "home_id": home_team_id,
                "home_team": home_team,
                "away_id": away_team_id,
                "away_team": away_team,
                "home_manager_id": home_manager_id,
                "home_manager_name": home_manager_name,
                "away_manager_id": away_manager_id,
                "away_manager_name": away_manager_name,
                "inning": inning,
                "top_bot": top_bot,  # → inning_topbot via rename
                "at_bat_number": at_bat_number,
                "pitch_number": pitch_number,
                "pitcher": pitcher,
                "p_throws": pitcher_hand,
                "batter": batter,
                "stand": bat_side,
                "bat_hand": bat_hand,
                "home_score": home_score_before,
                "away_score": away_score_before,
                "bat_score": bat_score,
                "fld_score": field_score,
                "balls": balls,
                "strikes": strikes,
                # The out count entering the play, read from the pitch itself.
                "outs": int((play_event.get("count") or {}).get("outs") or 0),
                "pitch_code": pitch_code,  # → type
                "pitch_code_description": pitch_code_description,  # → description
                "pitch_type": pitch_type,
                "pitch_type_description": pitch_type_description,  # → pitch_name
                "event": event,
                "strike_zone_top": strike_zone_top,  # → sz_top
                "strike_zone_bottom": strike_zone_bottom,  # → sz_bot
                "start_speed": start_speed,  # → release_speed
                "end_speed": end_speed,
                "release_x": release_x,  # → release_pos_x
                "release_y": release_y,
                "release_z": release_z,
                "velocity_x": velocity_x,  # → vx0
                "velocity_y": velocity_y,
                "velocity_z": velocity_z,
                "acceleration_x": acceleration_x,  # → ax
                "acceleration_y": acceleration_y,
                "acceleration_z": acceleration_z,
                "pfx_x": pfx_x,
                "pfx_z": pfx_z,
                "p_x": p_x,  # → plate_x
                "p_z": p_z,
                "x": x,
                "y": y,
                "spin_rate": spin_rate,  # → release_spin_rate
                "spin_direction": spin_direction,  # → spin_axis
                "break_angle": break_angle,
                "break_length": break_length,
                "break_y": break_y,
                "break_vertical": break_vertical,
                "break_vertical_induced": break_vertical_induced,
                "break_horizontal": break_horizontal,
                "zone": zone,
                "extension": extension,  # → release_extension
                "launch_speed": launch_speed,
                "launch_angle": launch_angle,
                "total_distance": total_distance,  # → hit_distance_sc
                "coord_x": coord_x,  # → hc_x
                "coord_y": coord_y,  # → hc_y
                "spray_angle": spray_angle,
                "batted_ball_type": batted_ball_type,  # → bb_type
                "hit_location": hit_location,
                "play_description": play_description,  # → des
                "pre_play_runner_on_first": pre_runner_1b,  # → on_1b
                "pre_play_runner_on_second": pre_runner_2b,
                "pre_play_runner_on_third": pre_runner_3b,
                "post_play_runner_on_first": post_runner_1b,  # → post_on_1b
                "post_play_runner_on_second": post_runner_2b,
                "post_play_runner_on_third": post_runner_3b,
                "catcher": catcher,  # → fielder_2
                "first_base": first_base,  # → fielder_3
                "second_base": second_base,  # → fielder_4
                "third_base": third_base,  # → fielder_5
                "shortstop": shortstop,  # → fielder_6
                "left_field": left_field,  # → fielder_7
                "center_field": center_field,  # → fielder_8
                "right_field": right_field,  # → fielder_9
                "runs": runs,  # → runs_on_pitch
                "outs_on_pitch": outs_on_pitch,
                "rbis": rbis,  # → rbis_on_pitch
                "earned_runs": earned_runs,  # → earned_runs_on_pitch
                "runner_on_first_score": runner_on_first_score,  # → runner_1b_scored
                "runner_on_second_score": runner_on_second_score,
                "runner_on_third_score": runner_on_third_score,
                "runner_1b_out_advancing": runner_1b_out_advancing,
                "runner_2b_out_advancing": runner_2b_out_advancing,
                "runner_3b_out_advancing": runner_3b_out_advancing,
                "sb_attempt_2b": sb_attempt_2b,
                "sb_attempt_3b": sb_attempt_3b,
                "sb_attempt_home": sb_attempt_home,
                "sb_success_2b": sb_success_2b,
                "sb_success_3b": sb_success_3b,
                "sb_success_home": sb_success_home,
                "wild_pitch_passed_ball": wild_pitch_passed_ball,  # → passed_ball_wild_pitch
                "pinch_hitter": pinch_hitter,
                "pinch_runner": pinch_runner,
                "pitcher_sub": pitcher_sub,
                "defensive_sub": defensive_sub,
                "fielded_by": fielded_by,
                "fielding_error": fielding_error,
                "dropped_ball": dropped_ball,
                "of_assist": of_assist,
                **assist_dict,
                **putout_dict,
                **throwing_error_dict,
                "field_assist_6_plus": field_assist_6_plus,
            }

            pitch_rows.append(raw_row)

            # Clear the substitution flags: this pitch used them. Without the
            # reset, a flag spreads to the rest of the plate appearance.
            pinch_hitter = pinch_runner = pitcher_sub = defensive_sub = False
            balls = play_event["count"]["balls"]
            strikes = play_event["count"]["strikes"]
            home_score_before = home_score_after
            away_score_before = away_score_after
        # Carry the post-play out count, so a following play with no pitch knows
        # its entering state. The half-inning check above resets it, because a
        # half-inning's last play posts 3.
        outs = int((play.get("count") or {}).get("outs") or outs)
        home_score_before = play["result"].get("homeScore", home_score_after)
        away_score_before = play["result"].get("awayScore", away_score_after)

    # Attach the managers, so _ensure_prerequisites() need not fetch them again.
    # The key is private, so it cannot collide with a real feed field.
    game_dict["_managers"] = {
        "home_manager_id": home_manager_id,
        "home_manager_name": home_manager_name,
        "away_manager_id": away_manager_id,
        "away_manager_name": away_manager_name,
    }
    # The play events ride on game_dict too, not in a wider return: the tests
    # mock this function as a 2-tuple.
    game_dict["_play_events"] = play_event_rows
    return pitch_rows, game_dict
