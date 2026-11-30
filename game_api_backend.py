import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import os
import random
import re
import threading
import time
import uuid
import urllib.error
import urllib.parse
import urllib.request


def redact(value):
    if isinstance(value, dict):
        return {
            key: ("<redacted>" if any(word in key.lower() for word in ("token", "secret", "password")) else redact(item))
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


def varint(value):
    out = bytearray()
    value = int(value)
    while value > 0x7F:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def pb_int(field, value):
    return varint(field << 3) + varint(value)


def pb_bytes(field, value):
    return varint((field << 3) | 2) + varint(len(value)) + value


STATE_PATH = Path(__file__).with_name("local_mock_account.json")
STATE_LOCK = threading.RLock()
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_SECRET_KEY = os.environ.get("SUPABASE_SECRET_KEY", os.environ.get("SUPABASE_SERVICE_ROLE_KEY", ""))
SUPABASE_ACCOUNT_ID = os.environ.get("SUPABASE_ACCOUNT_ID", "初代ピカソ")
INITIAL_GOLD = 123922
INITIAL_DIAMOND = 2300
BALANCE_MIGRATION_KEY = "balance_seed_2026_11_v1"
GACHA_PROGRESS_SEED_KEY = "gacha_progress_seed_2026_11_v1"
BATTLE_PROGRESS_SEED_KEY = "battle_progress_seed_2026_11_v1"
BATTLE_STAGE_CHECKPOINT_KEY = "battle_stage_checkpoint_2026_11_v2"
BATTLE_DIAMOND_ADJUSTMENT_KEY = "diamond_adjustment_2026_11_2450_v1"
BATTLE_NORMAL_STAGE_5_10_ID = 58
BATTLE_DIAMOND_BALANCE = 2830
REQUESTED_DIAMOND_BALANCE = 2450

# These IDs are present in the locally cached SD_CharacterInfo table. The
# server rotates through them so a mock response does not repeat the same
# tutorial/guarantee result forever.
LOCAL_CHARACTER_IDS = [
    "Alice", "Amelia", "Ashur", "Beni", "Belita", "Canna", "Daya",
    "Diana", "Duedue", "Elena", "Erpin", "Espi", "Festa", "Fricle",
    "Jade", "Kidian", "Kommy", "Levi", "Mago", "Marie", "Mayo",
    "Meluna", "Ner", "Ricarong", "Rim", "Rohne", "Rufo", "Shady",
    "Silphir", "Speaki", "Sylla", "Velvet",
]

STAGE_CLEAR_EXP = 10
STAGE_CLEAR_DIAMOND = 10
STAGE_CLEAR_GOLD_MIN = 50
STAGE_CLEAR_GOLD_MAX = 70
USER_LEVEL_EXP_STEP = max(1, int(os.environ.get("USER_LEVEL_EXP_STEP", "100")))
MAX_MOCK_GACHA_DRAWS = 10


def ensure_state_shape(state):
    """Migrate older local saves without discarding existing progress."""
    defaults = {
        "nickname": "ピカソ3号",
        "user_level": 6,
        "user_exp": 30,
        "represent_character": "Alice",
        "profile_picture": "",
        "background": "",
        "character_state": {},
        "owned_costumes": [],
        "attendance_timestamp": 0,
        "attendance_day": "",
        "attendance_reward_day": "",
        "attendance_id": 1,
        "attendance_step": 0,
        "last_started_stage": None,
        "active_stage_tokens": {},
        "completed_stages": [],
        "completed_battle_stages": [],
        "completed_battle_stage_ids": [],
        "last_cleared_battle_stage": None,
        "adventure_normal_stage_id": 0,
    }
    for key, value in defaults.items():
        state.setdefault(key, value)
    # Preserve the explicitly requested story checkpoint across upgrades of
    # an older saved account. The available story-table ceiling is not in the
    # APK's local bundle, so do not fabricate a higher chapter/episode value.
    current_story = (int(state.get("main_chapter", 1)), int(state.get("main_episode", 1)))
    if current_story < (2, 8):
        state["main_chapter"], state["main_episode"] = 2, 8
    if not state.get("represent_character") and state.get("characters"):
        state["represent_character"] = state["characters"][0]
    for character_id in state.get("characters", []):
        state["character_state"].setdefault(character_id, {
            "affinity": 0,
            "skill_level": 1,
            "piece_level": 0,
            "artifacts": [0, 0, 0],
            "worn_costume": "",
        })
    return state


def load_state():
    # Render Free's filesystem is ephemeral. When Supabase credentials are
    # present, load the single mock account from PostgREST first.
    if SUPABASE_URL and SUPABASE_SECRET_KEY:
        try:
            query = urllib.parse.urlencode({
                "account_id": f"eq.{SUPABASE_ACCOUNT_ID}",
                "select": "state",
                "limit": "1",
            })
            req = urllib.request.Request(
                f"{SUPABASE_URL}/rest/v1/game_state?{query}",
                headers={
                    "apikey": SUPABASE_SECRET_KEY,
                },
            )
            with urllib.request.urlopen(req, timeout=15) as response:
                rows = json.loads(response.read().decode("utf-8"))
            if rows and isinstance(rows[0].get("state"), dict):
                print(json.dumps({"state_source": "supabase", "account_id": SUPABASE_ACCOUNT_ID}), flush=True)
                return ensure_state_shape(rows[0]["state"])
        except Exception as exc:
            raise RuntimeError(f"Supabase state load failed: {exc}") from exc

    if STATE_PATH.exists():
        try:
            state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
            if isinstance(state, dict):
                return ensure_state_shape(state)
        except Exception as exc:
            print(json.dumps({"state_load_error": str(exc)}), flush=True)
    # Baseline matches the already-used local mock account: the earlier Alice
    # result and displayed 300 star-candy reward are retained across restarts.
    return {
        "user_id": 1,
        "nickname": "初代ピカソ",
        "gold": INITIAL_GOLD,
        "diamond": INITIAL_DIAMOND,
        "star_candy": 300,
        "stamina": 100,
        "characters": ["Alice"],
        "gacha_count": 1,
        "tutorial_done": True,
        "main_chapter": 2,
        "main_episode": 8,
        "gacha_result_index": 1,
        "user_level": 6,
        "user_exp": 30,
        "represent_character": "Alice",
        "profile_picture": "",
        "background": "",
        "character_state": {"Alice": {
            "affinity": 0, "skill_level": 1, "piece_level": 0,
            "artifacts": [0, 0, 0], "worn_costume": "",
        }},
        "owned_costumes": [],
        "attendance_timestamp": 0,
        "attendance_day": "",
        "attendance_reward_day": "",
        "attendance_id": 1,
        "attendance_step": 0,
    }


STATE = load_state()


def apply_initial_balance_once():
    """Set the requested starting balances once without resetting future play."""
    if STATE.get(BALANCE_MIGRATION_KEY):
        return
    with STATE_LOCK:
        if STATE.get(BALANCE_MIGRATION_KEY):
            return
        STATE["gold"] = INITIAL_GOLD
        STATE["diamond"] = INITIAL_DIAMOND
        STATE[BALANCE_MIGRATION_KEY] = True
        save_state()


def apply_gacha_progress_seed_once():
    """Prepare the requested local test account once; preserve later play."""
    if STATE.get(GACHA_PROGRESS_SEED_KEY):
        return
    with STATE_LOCK:
        if STATE.get(GACHA_PROGRESS_SEED_KEY):
            return
        STATE["diamond"] = 1650
        current_story = (int(STATE.get("main_chapter", 1)), int(STATE.get("main_episode", 1)))
        STATE["main_chapter"], STATE["main_episode"] = max(current_story, (5, 10))
        completed = STATE.setdefault("completed_stages", [])
        existing = {item.get("key") for item in completed if isinstance(item, dict)}
        for episode in range(1, 11):
            key = f"11:5:{episode}"
            if key not in existing:
                completed.append({
                    "stage_type": 11,
                    "id": 5,
                    "episode": episode,
                    "key": key,
                    "completed_at": int(time.time()),
                    "seeded_for_test": True,
                })
        STATE[GACHA_PROGRESS_SEED_KEY] = True
        save_state()


def apply_battle_progress_seed_once():
    """Correct the earlier story-stage seed and set normal battle progress to 5-10 once."""
    if STATE.get(BATTLE_PROGRESS_SEED_KEY):
        # Re-assert the combat checkpoint once in case the earlier progress
        # watermark was not picked up by the client after its first migration.
        if not STATE.get(BATTLE_STAGE_CHECKPOINT_KEY):
            with STATE_LOCK:
                STATE["adventure_normal_stage_id"] = max(
                    int(STATE.get("adventure_normal_stage_id", 0)),
                    BATTLE_NORMAL_STAGE_5_10_ID,
                )
                battle_ids = set(int(value) for value in STATE.get("completed_battle_stage_ids", []))
                battle_ids.add(BATTLE_NORMAL_STAGE_5_10_ID)
                STATE["completed_battle_stage_ids"] = sorted(battle_ids)
                stage_key = f"1:{BATTLE_NORMAL_STAGE_5_10_ID}:0"
                completed = STATE.setdefault("completed_stages", [])
                if stage_key not in {item.get("key") for item in completed if isinstance(item, dict)}:
                    completed.append({
                        "stage_type": 1,
                        "id": BATTLE_NORMAL_STAGE_5_10_ID,
                        "episode": 0,
                        "key": stage_key,
                        "completed_at": int(time.time()),
                        "seeded_for_test": True,
                    })
                STATE[BATTLE_STAGE_CHECKPOINT_KEY] = True
                save_state()
        return
    with STATE_LOCK:
        if STATE.get(BATTLE_PROGRESS_SEED_KEY):
            return

        # The prior test seed accidentally changed story episode progress and
        # inserted synthetic story-clear records. Undo only those test records.
        if STATE.get(GACHA_PROGRESS_SEED_KEY):
            if (int(STATE.get("main_chapter", 1)), int(STATE.get("main_episode", 1))) == (5, 10):
                STATE["main_chapter"], STATE["main_episode"] = 2, 8
            STATE["completed_stages"] = [
                item for item in STATE.setdefault("completed_stages", [])
                if not (isinstance(item, dict) and item.get("seeded_for_test"))
            ]

        STATE["diamond"] = BATTLE_DIAMOND_BALANCE
        STATE["adventure_normal_stage_id"] = max(
            int(STATE.get("adventure_normal_stage_id", 0)),
            BATTLE_NORMAL_STAGE_5_10_ID,
        )
        STATE["completed_battle_stage_ids"] = sorted(set(
            int(value) for value in STATE.get("completed_battle_stage_ids", [])
        ) | {BATTLE_NORMAL_STAGE_5_10_ID})
        stage_key = f"1:{BATTLE_NORMAL_STAGE_5_10_ID}:0"
        completed = STATE.setdefault("completed_stages", [])
        if stage_key not in {item.get("key") for item in completed if isinstance(item, dict)}:
            completed.append({
                "stage_type": 1,
                "id": BATTLE_NORMAL_STAGE_5_10_ID,
                "episode": 0,
                "key": stage_key,
                "completed_at": int(time.time()),
                "seeded_for_test": True,
            })
        STATE[BATTLE_PROGRESS_SEED_KEY] = True
        STATE[BATTLE_STAGE_CHECKPOINT_KEY] = True
        save_state()


def apply_requested_diamond_balance_once():
    """Set the requested balance once without affecting later gameplay changes."""
    if STATE.get(BATTLE_DIAMOND_ADJUSTMENT_KEY):
        return
    with STATE_LOCK:
        if STATE.get(BATTLE_DIAMOND_ADJUSTMENT_KEY):
            return
        STATE["diamond"] = REQUESTED_DIAMOND_BALANCE
        STATE[BATTLE_DIAMOND_ADJUSTMENT_KEY] = True
        save_state()


def save_state():
    temp_path = STATE_PATH.with_suffix(".json.tmp")
    temp_path.write_text(json.dumps(STATE, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp_path, STATE_PATH)
    if SUPABASE_URL and SUPABASE_SECRET_KEY:
        query = urllib.parse.urlencode({"on_conflict": "account_id"})
        body = json.dumps({"account_id": SUPABASE_ACCOUNT_ID, "state": STATE}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            f"{SUPABASE_URL}/rest/v1/game_state?{query}",
            data=body,
            method="POST",
            headers={
                "apikey": SUPABASE_SECRET_KEY,
                "Content-Type": "application/json",
                "Prefer": "resolution=merge-duplicates,return=minimal",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as response:
                if response.status not in (200, 201, 204):
                    raise RuntimeError(f"Supabase state save returned HTTP {response.status}")
        except Exception as exc:
            raise RuntimeError(f"Supabase state save failed: {exc}") from exc
        print(json.dumps({"state_saved": "supabase", "account_id": SUPABASE_ACCOUNT_ID}), flush=True)


apply_initial_balance_once()
apply_gacha_progress_seed_once()
apply_battle_progress_seed_once()
apply_requested_diamond_balance_once()


if not STATE_PATH.exists():
    save_state()


def read_proto_fields(raw):
    """Small protobuf wire reader for the scalar/string request fields."""
    fields = []
    pos = 0

    def take_varint():
        nonlocal pos
        value = shift = 0
        while pos < len(raw):
            byte = raw[pos]
            pos += 1
            value |= (byte & 0x7f) << shift
            if byte < 0x80:
                return value
            shift += 7
            if shift > 63:
                break
        raise ValueError("invalid protobuf varint")

    try:
        while pos < len(raw):
            key = take_varint()
            number, wire = key >> 3, key & 7
            if wire == 0:
                fields.append((number, wire, take_varint()))
            elif wire == 2:
                size = take_varint()
                value = raw[pos:pos + size]
                if len(value) != size:
                    raise ValueError("truncated protobuf field")
                pos += size
                fields.append((number, wire, value))
            elif wire == 1:
                pos += 8
            elif wire == 5:
                pos += 4
            else:
                raise ValueError("unsupported protobuf wire type")
        return fields
    except (ValueError, IndexError):
        return []


def character_record(character_id, character=None):
    # PtUserCharacter: the client copies Artifacts into CharacterSettingData
    # and CharacterSettingData.Get_Stats reads entry 0 unconditionally. An
    # empty repeated field therefore throws ArgumentOutOfRangeException before
    # Resp_UserInfo can finish. Three zero values encode the three empty
    # artifact slots; the client converts these wire values to its -1 sentinel.
    character = character or {}
    artifacts = bytes(character.get("artifacts", [0, 0, 0]))
    record = (
        pb_bytes(1, character_id.encode("utf-8"))
        + pb_int(2, character.get("affinity", 0))
        + pb_bytes(3, artifacts)  # packed repeated int32: empty artifact slots
        + pb_int(4, character.get("skill_level", 1))
        + pb_int(5, character.get("piece_level", 0))
    )
    if character.get("worn_costume"):
        record += pb_bytes(10, character["worn_costume"].encode("utf-8"))
    return record


def build_user_info():
    with STATE_LOCK:
        info = (pb_int(1, STATE["user_level"])
                + pb_int(2, STATE["user_exp"])
                + pb_bytes(3, STATE["nickname"].encode("utf-8")))
        if STATE.get("represent_character"):
            info += pb_bytes(5, STATE["represent_character"].encode("utf-8"))
        if STATE.get("profile_picture"):
            info += pb_bytes(4, STATE["profile_picture"].encode("utf-8"))
        if STATE.get("background"):
            info += pb_bytes(6, STATE["background"].encode("utf-8"))
        wealth = (
            pb_int(1, STATE["gold"])
            + pb_int(2, STATE["diamond"])
            + pb_int(8, STATE["star_candy"])
        )
        stamina = pb_int(1, STATE["stamina"]) + pb_int(2, int(time.time()))
        achievements = pb_bytes(3, b"")  # PtDailyAchievement
        maze = pb_bytes(4, b"")  # PtMazeStage
        main_episode = pb_int(1, STATE["main_chapter"]) + pb_int(2, STATE["main_episode"])
        # PtUserGameMeta.Adv map: key 1 = normal adventure, value = its
        # normalStageId. In SD_VillageInfo, Adv village 5 has normal stage
        # IDs 49..60, so 5-10 corresponds to ID 58.
        # Each MapField entry is itself the key/value message. Do not wrap the
        # entry in an extra field 1; that makes the client ignore the map item.
        adv = pb_int(1, 1) + pb_int(2, int(STATE["adventure_normal_stage_id"]))
        game_meta = (
            pb_int(1, 1 if STATE["tutorial_done"] else 0)
            + pb_bytes(2, achievements)
            + pb_bytes(3, adv)
            + pb_bytes(5, main_episode)
            + pb_bytes(6, b"")
            + pb_bytes(7, maze)
        )
        characters = b"".join(
            pb_bytes(1, character_record(cid, STATE["character_state"].get(cid, {})))
            for cid in STATE["characters"]
        )
        attendance = (pb_int(1, STATE["attendance_timestamp"])
                      + pb_int(2, STATE["attendance_id"])
                      + pb_int(3, STATE["attendance_step"]))
        check_meta = pb_bytes(1, attendance) + pb_bytes(2, b"") + pb_bytes(3, b"")
        biz_meta = pb_bytes(1, b"") + pb_bytes(2, b"") + pb_bytes(3, b"")
        inventory = b"".join(
            pb_bytes(10, costume.encode("utf-8"))
            for costume in sorted(set(STATE["owned_costumes"]))
        )
        return (
            pb_int(2, 511) + pb_int(3, STATE["user_id"])
            + pb_bytes(4, info)
            + pb_bytes(5, wealth)
            + pb_bytes(6, stamina)
            + pb_bytes(7, characters)
            + pb_bytes(8, inventory)
            + pb_bytes(10, game_meta)
            + pb_bytes(11, check_meta)
            + pb_bytes(12, biz_meta)
        )


class Handler(BaseHTTPRequestHandler):
    def _handle(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b""
        try:
            parsed = json.loads(raw) if raw else None
        except Exception:
            parsed = {"protobuf_hex": raw.hex()}
        print(json.dumps({
            "method": self.command,
            "path": self.path,
            "headers": {key: ("<redacted>" if key.lower() in ("authorization", "cookie") else val)
                        for key, val in self.headers.items()},
            "body": redact(parsed),
        }, ensure_ascii=False), flush=True)
        # The game's custom REST API uses Protocol Buffers, not JSON.
        # PtStringResp has enum code in field 1 (Succeed = 0) and string
        # value in field 2. Field 1's zero value is omitted by protobuf.
        if self.path.rstrip("/") == "/api/auth":
            value = b"local-session-token"
            payload = bytes((0x12, len(value))) + value
        elif self.path.rstrip("/") == "/api/game/stage/start":
            # PtStage fields: 1=stage type, 2=id, 3=episode. Return a unique
            # opaque token and persist its stage association so a later clear
            # can still be matched after a Render process restart.
            fields = read_proto_fields(raw)
            stage = {
                "stage_type": next((int(v) for n, w, v in fields if n == 1 and w == 0), 0),
                "id": next((int(v) for n, w, v in fields if n == 2 and w == 0), 0),
                "episode": next((int(v) for n, w, v in fields if n == 3 and w == 0), 0),
                "started_at": int(time.time()),
            }
            stage_token = "local-stage-" + uuid.uuid4().hex
            with STATE_LOCK:
                STATE["last_started_stage"] = stage
                STATE.setdefault("active_stage_tokens", {})[stage_token] = stage
                save_state()
            print(json.dumps({"stage_started": stage}, ensure_ascii=False), flush=True)
            value = stage_token.encode("ascii")
            payload = bytes((0x12, len(value))) + value
        elif self.path.rstrip("/") == "/api/game/stage/complete":
            # Local-only clear rewards. The response's known EXP field is
            # returned to the game; balances are persisted and included in
            # the next /user/info response. Do not invent protobuf fields for
            # currency without the game's response schema.
            gold_reward = random.randint(STAGE_CLEAR_GOLD_MIN, STAGE_CLEAR_GOLD_MAX)
            fields = read_proto_fields(raw)
            stage_token = next((value.decode("utf-8", "replace")
                                for number, wire, value in fields
                                if number == 2 and wire == 2), "")
            with STATE_LOCK:
                active_tokens = STATE.setdefault("active_stage_tokens", {})
                stage = active_tokens.pop(stage_token, None) if stage_token else None
                if stage is None:
                    # Backward compatibility for sessions started before this
                    # token-correlation update was deployed.
                    stage = STATE.get("last_started_stage")
                if stage:
                    completed = STATE.setdefault("completed_stages", [])
                    stage_key = f"{stage.get('stage_type', 0)}:{stage.get('id', 0)}:{stage.get('episode', 0)}"
                    if stage_key not in {item.get("key") for item in completed if isinstance(item, dict)}:
                        completed.append({**stage, "key": stage_key, "completed_at": int(time.time())})
                    if stage.get("stage_type") == 11:  # PtStageType.MainEpisode
                        chapter = int(stage.get("id", 0) or 0)
                        episode = int(stage.get("episode", 0) or 0)
                        if 1 <= chapter <= 99 and 1 <= episode <= 999:
                            current = (int(STATE.get("main_chapter", 1)), int(STATE.get("main_episode", 1)))
                            STATE["main_chapter"], STATE["main_episode"] = max(current, (chapter, episode))
                    elif stage.get("stage_type") == 1:  # PtStageType.Adv (normal battle)
                        stage_id = int(stage.get("id", 0) or 0)
                        if stage_id > 0:
                            battle_stage = {
                                **stage,
                                "completed_at": int(time.time()),
                                "token": stage_token or None,
                            }
                            battle_stages = STATE.setdefault("completed_battle_stages", [])
                            battle_stages.append(battle_stage)
                            # Persist a compact unique-ID index as well as the
                            # timestamped clear records for progress inspection.
                            unique_ids = {int(item.get("id", 0)) for item in battle_stages
                                          if isinstance(item, dict)}
                            STATE["completed_battle_stage_ids"] = sorted(unique_ids)
                            STATE["adventure_normal_stage_id"] = max(
                                int(STATE.get("adventure_normal_stage_id", 0)), stage_id
                            )
                            STATE["last_cleared_battle_stage"] = battle_stage
                if not active_tokens:
                    STATE["last_started_stage"] = None
                STATE["user_exp"] += STAGE_CLEAR_EXP
                leveled_up = 0
                while STATE["user_exp"] >= USER_LEVEL_EXP_STEP:
                    STATE["user_exp"] -= USER_LEVEL_EXP_STEP
                    STATE["user_level"] += 1
                    leveled_up += 1
                STATE["diamond"] += STAGE_CLEAR_DIAMOND
                STATE["gold"] += gold_reward
                current_exp = STATE["user_exp"]
                current_diamond = STATE["diamond"]
                current_gold = STATE["gold"]
                save_state()
            payload = (pb_bytes(2, b"") + pb_bytes(3, b"")
                       + pb_int(4, STAGE_CLEAR_EXP))
            print(json.dumps({
                "stage_clear": "saved",
                "stage_recorded": bool(stage),
                "stage_type": stage.get("stage_type") if stage else None,
                "stage_id": stage.get("id") if stage else None,
                "completed_battle_stage_ids": STATE.get("completed_battle_stage_ids", []),
                "exp_awarded": STAGE_CLEAR_EXP,
                "diamond_awarded": STAGE_CLEAR_DIAMOND,
                "gold_awarded": gold_reward,
                "user_exp": current_exp,
                "user_level": STATE["user_level"],
                "levels_gained": leveled_up,
                "level_exp_step": USER_LEVEL_EXP_STEP,
                "diamond": current_diamond,
                "gold": current_gold,
            }, ensure_ascii=False), flush=True)
        elif self.path.rstrip("/") == "/api/game/user/tutorial/complete":
            # Local tutorial-only gacha result. SD_CharacterInfo in the cached
            # game-data bundle contains Alice, so this avoids an empty/default
            # result that previously resolved to the nonexistent Grade0 skin.
            with STATE_LOCK:
                if "Alice" not in STATE["characters"]:
                    STATE["characters"].append("Alice")
                    STATE["character_state"]["Alice"] = {
                        "affinity": 0, "skill_level": 1, "piece_level": 0,
                        "artifacts": [0, 0, 0], "worn_costume": "",
                    }
                STATE["tutorial_done"] = True
                save_state()
            payload = pb_bytes(2, b"Alice")
        elif self.path.rstrip("/") == "/api/game/character/gacha":
            # The local SD_GachaItem table defines Gacha_Character_Single as
            # a 200-diamond draw. Treat the first mock draw as the already-used
            # tutorial/free draw; subsequent draws persist their balance and
            # roster. A repeated character converts to 300 star candy.
            request_fields = read_proto_fields(raw)
            request_id = next((value.decode("utf-8", "replace")
                               for number, wire, value in request_fields
                               if number == 2 and wire == 2), "")
            with STATE_LOCK:
                is_multi = request_id.endswith("Multi")
                draw_count = MAX_MOCK_GACHA_DRAWS if is_multi else 1
                draw_cost = 200 * draw_count if request_id.endswith(("Single", "Multi")) else 0
                is_tutorial_free = STATE["gacha_count"] == 0
                if draw_cost and not is_tutorial_free:
                    STATE["diamond"] = max(0, STATE["diamond"] - draw_cost)
                results = []
                duplicate_count = 0
                for _ in range(draw_count):
                    start = int(STATE.get("gacha_result_index", 0)) % len(LOCAL_CHARACTER_IDS)
                    candidates = LOCAL_CHARACTER_IDS[start:] + LOCAL_CHARACTER_IDS[:start]
                    character_id = next((cid for cid in candidates if cid not in STATE["characters"]), "Alice")
                    duplicate = character_id in STATE["characters"]
                    if not duplicate:
                        STATE["characters"].append(character_id)
                        STATE["character_state"][character_id] = {
                            "affinity": 0, "skill_level": 1, "piece_level": 0,
                            "artifacts": [0, 0, 0], "worn_costume": "",
                        }
                    else:
                        duplicate_count += 1
                    results.append(character_id)
                    STATE["gacha_result_index"] = (LOCAL_CHARACTER_IDS.index(character_id) + 1) % len(LOCAL_CHARACTER_IDS)
                star_candy_reward = 300 * duplicate_count
                if star_candy_reward:
                    STATE["star_candy"] += star_candy_reward
                STATE["gacha_count"] += draw_count
                save_state()
            payload = b"".join(pb_bytes(2, character_id.encode("utf-8")) for character_id in results)
            if star_candy_reward:
                payload += pb_int(3, star_candy_reward)
            print(json.dumps({"gacha_id": request_id, "results": results,
                              "draw_count": draw_count, "duplicates": duplicate_count,
                              "star_candy_awarded": star_candy_reward, "diamond": STATE["diamond"],
                              "roster_size": len(STATE["characters"])}, ensure_ascii=False), flush=True)
        elif self.path.rstrip("/") == "/api/game/attend":
            # PtAttendResult: code=1, id=2, count=3, goods=4. The popup request
            # also acts as the local claim operation, so persist the claim and
            # balance together and never grant twice on retries/reopens.
            from datetime import datetime
            from zoneinfo import ZoneInfo
            today = datetime.now(ZoneInfo(os.environ.get("GAME_TIMEZONE", "Asia/Tokyo"))).date().isoformat()
            now = int(time.time())
            with STATE_LOCK:
                old_values = {
                    key: STATE.get(key)
                    for key in ("attendance_day", "attendance_reward_day",
                                "attendance_timestamp", "attendance_step", "star_candy")
                }
                newly_claimed = STATE["attendance_day"] != today
                if newly_claimed:
                    STATE["attendance_day"] = today
                    STATE["attendance_timestamp"] = now
                    STATE["attendance_step"] = min(15, STATE["attendance_step"] + 1)
                reward_awarded = STATE["attendance_reward_day"] != today
                if reward_awarded:
                    # The visible first-day attendance tile is 1,000 StarCandy.
                    # The game schema defines this as PtGoodsPackage field 9.
                    STATE["star_candy"] += 1000
                    STATE["attendance_reward_day"] = today
                if newly_claimed or reward_awarded:
                    try:
                        save_state()
                    except Exception:
                        for key, value in old_values.items():
                            if value is None:
                                STATE.pop(key, None)
                            else:
                                STATE[key] = value
                        raise
                attendance_id = STATE["attendance_id"]
                attendance_step = max(1, STATE["attendance_step"])
                star_candy = STATE["star_candy"]
            goods = pb_int(9, 1000) if reward_awarded else b""
            payload = (pb_int(2, attendance_id) + pb_int(3, attendance_step)
                       + pb_bytes(4, goods))
            print(json.dumps({"attendance": "claimed" if newly_claimed else "already_claimed",
                              "day": today, "step": attendance_step,
                              "goods_awarded": reward_awarded,
                              "star_candy_awarded": 1000 if reward_awarded else 0,
                              "star_candy": star_candy}, ensure_ascii=False), flush=True)
        elif self.path.rstrip("/") == "/api/game/maze/start":
            # PtMazeStartResp.stage is field 2. The client callback reads the
            # nested stage object and generates the maze lineup from cached
            # SD_MazeLineUpInfo; an empty top-level response leaves Stage null.
            maze_stage = pb_int(1, 1) + pb_bytes(3, b"")
            payload = pb_bytes(2, maze_stage)
        elif self.path.rstrip("/") == "/api/game/user/info":
            # PtUserResp: code=0 (Succeed), contain=511, local user id=1.
            # Include the nested metadata messages too: Set_UserData directly
            # dereferences several of these when Contain requests all fields.
            payload = build_user_info()
            with STATE_LOCK:
                print(json.dumps({"user_info": "served", "roster": STATE["characters"],
                                  "gold": STATE["gold"], "diamond": STATE["diamond"],
                                  "star_candy": STATE["star_candy"],
                                  "user_level": STATE["user_level"],
                                  "user_exp": STATE["user_exp"],
                                  "represent_character": STATE["represent_character"]},
                             ensure_ascii=False), flush=True)
        elif self.path.rstrip("/") == "/api/game/character/skill/enhance":
            fields = read_proto_fields(raw)
            character_id = next((v.decode("utf-8", "replace") for n, w, v in fields
                                 if n == 1 and w == 2), "")
            target_level = next((v for n, w, v in fields if n == 2 and w == 0), None)
            with STATE_LOCK:
                if character_id in STATE["characters"] and target_level is not None:
                    STATE["character_state"].setdefault(character_id, {})["skill_level"] = target_level
                    save_state()
            payload = b""
            print(json.dumps({"skill_level_saved": character_id,
                              "target_level": target_level}, ensure_ascii=False), flush=True)
        elif self.path.rstrip("/") in (
            "/api/game/character/costume/buy",
            "/api/game/character/costume/change",
        ):
            fields = read_proto_fields(raw)
            character_id = next((v.decode("utf-8", "replace") for n, w, v in fields
                                 if n == 1 and w == 2), "")
            costume_id = next((v.decode("utf-8", "replace") for n, w, v in fields
                               if n == 2 and w == 2), "")
            with STATE_LOCK:
                if character_id in STATE["characters"] and costume_id:
                    if self.path.rstrip("/").endswith("/buy"):
                        if costume_id not in STATE["owned_costumes"]:
                            STATE["owned_costumes"].append(costume_id)
                    else:
                        STATE["character_state"].setdefault(character_id, {})["worn_costume"] = costume_id
                        if costume_id not in STATE["owned_costumes"]:
                            STATE["owned_costumes"].append(costume_id)
                    save_state()
            payload = b""
            print(json.dumps({"costume_saved": self.path.rstrip("/"),
                              "character": character_id, "costume": costume_id},
                             ensure_ascii=False), flush=True)
        elif self.path.rstrip("/") == "/api/game/user/represent_character":
            fields = read_proto_fields(raw)
            character_id = next((v.decode("utf-8", "replace") for n, w, v in fields
                                 if n == 2 and w == 2), "")
            with STATE_LOCK:
                if character_id in STATE["characters"]:
                    STATE["represent_character"] = character_id
                    save_state()
            payload = b""
            print(json.dumps({"represent_character_saved": character_id}, ensure_ascii=False), flush=True)
        elif self.path.rstrip("/") == "/api/game/user/profile":
            fields = read_proto_fields(raw)
            profile = next((v.decode("utf-8", "replace") for n, w, v in fields
                            if n == 1 and w == 2), "")
            with STATE_LOCK:
                if profile:
                    STATE["profile_picture"] = profile
                    save_state()
            payload = b""
        elif re.search(r"(?:nickname|nick[_-]?name|setnick|rename)",
                       urllib.parse.urlparse(self.path).path, re.IGNORECASE):
            fields = read_proto_fields(raw)
            candidates = [value.decode("utf-8", "replace").strip()
                          for number, wire, value in fields
                          if wire == 2 and isinstance(value, bytes)]
            new_nickname = next((value for value in reversed(candidates)
                                 if value and len(value) <= 32), "")
            with STATE_LOCK:
                if new_nickname:
                    STATE["nickname"] = new_nickname
                    save_state()
            payload = b""
            print(json.dumps({"nickname_saved": bool(new_nickname),
                              "nickname": new_nickname if new_nickname else None,
                              "path": urllib.parse.urlparse(self.path).path},
                             ensure_ascii=False), flush=True)
        else:
            # An empty protobuf message is syntactically valid and lets us
            # observe which API is requested next without fabricating data.
            payload = b""
        print(json.dumps({"response_path": self.path, "status": 200,
                          "content_type": "application/x-protobuf",
                          "response_length": len(payload), "response_hex": payload.hex()}, ensure_ascii=False), flush=True)
        self.send_response(200)
        self.send_header("Content-Type", "application/x-protobuf")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        
        if self.path.rstrip("/") == "/api/game/user/info":
            self.write_limited(payload, speed_mbps=5)
        else:
            self.wfile.write(payload)

    do_GET = _handle
    do_POST = _handle
    do_PUT = _handle
        do_PATCH = _handle

    def write_limited(self, payload, speed_mbps=0.5):
        speed_bytes = speed_mbps * 125000
        chunk_size = 1024
        start = time.monotonic()
        sent = 0

        while sent < len(payload):
            chunk = payload[sent:sent + chunk_size]
            self.wfile.write(chunk)
            sent += len(chunk)

            target_time = sent / speed_bytes
            wait = target_time - (time.monotonic() - start)

            if wait > 0:
                time.sleep(wait)

    def log_message(self, fmt, *args):
        pass


def serve_game_api():
    port = int(os.environ.get("GAME_API_PORT", "18081"))
    print(json.dumps({"local_api": "listening", "host": "127.0.0.1", "port": port,
                      "state_file": str(STATE_PATH), "roster": STATE["characters"],
                      "diamond": STATE["diamond"], "gacha_count": STATE["gacha_count"]}), flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    serve_game_api()
