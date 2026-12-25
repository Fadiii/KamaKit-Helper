"""Envelopes and known messages, keyed by game build.

Obfuscated type keys rotate on every build, so every key lives in REGISTRY under the
game version it was observed on. Semantic names are ours. Field numbers are per
message and may also shift between builds. Source: docs/prototype/protocol-3.7.12.12.md
"""

from dataclasses import dataclass

from kamakit.protocol.framing import read_varint, write_varint
from kamakit.protocol.rawdecode import decode

TYPE_PREFIX = "type.ankama.com/"
# The envelope field of the client's requests, where it is not 4. The recording of 2026-12-09 (the update after 3.7.14.18) has every
# request in field 2, laid out as before ({1: request id, 2: Any}); replies (1) and events (3) did not change.
REQUEST_FIELD: dict[str, int] = {}

# Per build whose field numbers differ from the ones the readers were written for (3.7.12.12): {name: table for `renumber`}. A build
# listed here needs a table for every message of its REGISTRY (empty for a message read without its body).
FIELDS: dict[str, dict[str, dict]] = {}

REGISTRY: dict[str, dict[str, str]] = {
    "3.7.12.12": {
        # login (game server)
        "auth_ticket": "knc",            # {1: ticket (32 hex, from connection server), 2: language}
        "client_key": "kod",             # {1: decimal str(pow(2, x, p))}, RFC 2409 768-bit group, random x; sent with a real request id
        "character_list_request": "ksj",  # {}
        "random_name_request": "ktb",   # empty; server responds with ksp {1: name}
        "random_name": "ksp",
        "character_create": "kru",      # {1: {2: name, 4: breed, 5: head, 7: body, 8: packed colors}}
        "character_created": "ksn",     # empty on observed success; followed by character list
        "character_select_new": "ksl",  # observed immediately after creation: {1: character id, 3: 1}
        "character_select": "kta",       # {1: character id}; client sends it twice
        "ready": "lnt",                  # {1: n}: the answer to the server's `lnu`, n = how many `lnu` this connection has had (1 for the login's, sent ~0.4 s after character_select; 21, 22, 23, 24 at four ticks of a 15-minute recording of the official client). Unanswered ticks get the session cut
        # empty or near-empty requests the client sends ~1.3 s later, before the server puts it on a map. Purpose unknown
        "init_kkn": "kkn", "init_kkt": "kkt", "init_klu": "klu", "init_klx": "klx", "init_kmj": "kmj",
        "init_jgm": "jgm",               # sent twice: first {1: 3}, then empty
        "init_jcy": "jcy", "init_kkc": "kkc",
        # sent right after the map event, before the client asks about the map (ibj ids: copied from one capture, may be per-account)
        "post_lpj": "lpj", "post_jej": "jej", "post_hlf": "hlf",   # post_hlf {1: 1}
        "post_kpu": "kpu",               # {1: packed 0..4,8,10,12,13,16..19, 2: packed 5,6,9,11,15}
        "post_ibj": "ibj",               # {1: n}; 954, 2005, 954, 2005 in the reference capture
        "post_iqu": "iqu", "post_kmk": "kmk", "post_kmu": "kmu", "post_hkv": "hkv",
        "map_loaded": "lwx",             # {}; sent with map_info_request and map_extra_request
        # world
        "map_info_request": "kjt",       # {1: map id}; ~1.3 s after current_map
        "map_extra_request": "jpe",      # {1: map id}; sent with map_info_request, purpose unknown
        "move_request": "jok",           # {1: packed key movements, 2: map id}
        "move_confirm": "jny",           # {}; sent when the walk animation ends
        "change_map": "joc",             # {2: target map id}; sent right after move_confirm
        "heartbeat": "kne",              # {2: 1}; ~every 5 s while active
        "unknown_after_confirm": "keq",  # {1: 22, 2: 1}; sent with move_confirm on 3 of 4 maps
        # server -> client
        "server_key_request": "kog",     # event {}: the client answers with client_key (and character_list_request)
        "character_list": "ksc",         # event {2: {3: character id, 4: {3: level, 5: {3: class id}, 6: name}}}; the client selects its character 22 ms later
        "movement": "jnz",               # event {1: packed key movements, 2: seq, 4: actor id}
        "noop_reply": "jpk",             # reply to move_confirm
        # the alliance window's list of the guild's perceptors, sent each time it opens (recording of 2026-11-29, build 3.7.14.18):
        # {2: {1: [members], 3: [perceptors], 4: guild}}, see client/perceptors.py
        "alliance_perceptors": "mbc",
        "current_map": "jow",            # event {1: map id}
        "map_complementary": "jnj",      # event, actors on the map: repeated 3 {1: actor id, 2: {3: cell, 4: direction}, ...}
        "map_actor_updates": "jns",      # repeated 1: actor records; field 2 not yet mapped
        "map_actor_removed": "kjz",      # {1: actor id}; observed when an attacked group disappears
        "server_time": "lok",            # event {1: epoch ms, 2: 120 (tz offset?)}
        "heartbeat_reply": "knb",        # event {1: 1}
        "tick": "lnu",                   # server, empty: at login, then every 240 s from the 2nd minute on (together with `lou`). MUST be answered with `ready` {1: n}; sessions that skipped it were cut at the next tick (2026-10-24 logs and a 15 minute recording of the official client)
        "ping": "lou",                   # server, empty, every 240 s per session: answered with ping_reply
        # --- game state, server -> client (field layouts: docs/prototype/state-and-actions.md; 2026-10-24 captures)
        "tutorial_exit": "ibd",         # empty request, observed once in tutorial
        "quest_list": "ica",           # login: field 6 carries quest details; field 5 meanings unverified
        "quest_started": "icb",          # {1: quest id}; observed on two quest acceptances
        "quest_details": "icj",          # observed quest detail response; objective status interpretation provisional
        "quest_objective_update": "ibg", # {1: objective id, 2: quest id}; refresh details for full state
        "quest_finished": "ibc",         # {1: quest id}; one completion observed
        "character_sheet_request": "kuw",  # client {1: character id}: the character sheet; recording 2026-10-29: sent with `kut`, answered by `kve`
        "character_stats_request": "kut",  # client {1: character id}, sent with the sheet request; answered by `kxh` (not decoded)
        "character_sheet": "kve",        # {3: {1: {2: character id, 3: class id, 4: name, 5: level, 6: look, ...}}}: the answer to the sheet request
        "inventory": "irl",              # {2: item entry..., 4: kamas}; entry {1: {3: quantity, 4: item id, 5: uid}, 4: position (63 = bag)}
        "pods": "iqq",                   # {1: pods used, 2: pods max}
        "item_added": "iqx",             # {2: item entry}
        "item_removed": "iqm",           # {1: uid}
        "item_quantity": "irx",          # {2: {1: quantity, 4: container}} per place, {3: {1: new total, 3: uid}}: a stack whose quantity changed (Lemon 10 -> 9 after a sale). Container 1 = bag, 2 = bank, 3 = Haven Bag (wealth/tracker.py)
        "item_moved": "iqn",             # {1: uid, 3: new position}: equip / unequip (63 = bag, 7 = cape slot)
        "kamas_update": "ith",           # {2: kamas total}: arrives with every change, before the stats message
        "bank_contents": "irp",         # bank opened: {1: bank kamas, 2: inventory entry...}; zero kamas omitted (2026-11-02 capture)
        "bank_kamas_update": "ita",      # {1: bank kamas}; empty body means zero, also sent at login
        "bank_kamas_transfer": "jyj",    # client {1: signed amount}; deposit positive, withdrawal negative
        "zone_bonuses": "lxb",          # map overlay: repeated 1 {2: XP/loot bonus %, 3: sub-area id, 1: anomaly active, 5: anomaly expiry ms}
        "xp_gained": "krm",              # {1: experience just gained}: achievements and fights
        "achievements": "mdp",           # login: repeated 1 {1: achievement id, 2: when completed, 3: 68 only while the reward is NOT claimed yet}; all completed achievements (107 + 2 unclaimed in the 2026-10-24 recording)
        "travel_acknowledged": "hgu",    # {3: destination map id, 4: 400}: answer to the travel destination
        "average_prices": "isr",         # login, once: repeated 3 {1: item id, 2: average market price} for ~8800 items (2 omitted = 0, no price); refreshed daily by the server (7276 of 8775 changed between recordings 3 days apart)
        "achievement_completed": "mdi",  # event {3: {1: achievement id, 2: when, 3: 199}}: an achievement was just completed (Harvest Time = 649, 2026-10-30), reward waiting; arrives in the burst of the last quest's rewards
        "achievement_claimed": "mdj",    # {1: achievement id, 3: 1}: last message of a claim
        "info_message": "lof",           # {2: message id, 4: parameters...}: 45 = kamas gained (3480), 21 = item received (quantity, item id), 252 = bought (item id, uid, quantity, price). Also used with other shapes
        "market_listing": "jxt",         # {1: price, 2: {1: item id, 3: listing id, 4: quantity}, 3: duration in s}
        "interactive_refused": "ity",    # event right after our itz when the use is refused: twice live (2026-10-26) on a Zaapi used from too far, or with the marketplace open. ASSUMPTION from those two cases; body not decoded
        "interactive_used": "itv",       # event {1: skill uid, 2: 1, 4: actor id, 5: skill id}: someone used an element
        "teleport_destinations": "hgq",  # event after using a Zaap / Zaapi: {1: saved Zaap map?, 2: 1 for a Zaapi, 4: {1: ?, 2: cost in kamas (absent = free: where we are), 4: map id, 5: ?, 6: sub-area} repeated} (2026-10-26)
        "known_zaaps": "hgw",            # event at login: {1: packed varints} = the map ids of the Zaaps the character has discovered (34 in the 2026-10-26 recording; the same 34 the first Zaap menu offered)
        "teleport_choose": "hgz",        # client, request id -1: Zaap {1: map id}; Zaapi {1: map id, 2: 1, 4: 1}. Answered by current_map, kamas_update, info_message 46 (fee), dialog_left {1: 10}
        "craft_opened_window": "jyz",    # event after using a workbench: {1: skill id} (12 = Jeweller, 2026-10-26)
        "craft_recipe": "kar",           # client: {1: item id to craft}; the server puts the selected quantity of ingredients in (trade_items, from bag or bank), then craft_result reports the output stack quantity; confirmed with trade_confirm {1: changes so far, 2: 1}
        "exchange_item_removed": "kcx",  # event {3: uid}: a stack left the window (the ingredients, after a craft); counts as a change
        "craft_result": "kco",           # event {1: 2 = crafted, 2: {4: item entry {3: quantity, 4: item id}}}; batch quantity confirmed 2026-10-27
        "item_crafted": "isg",           # event {1: item entry}: the item made, in the bag (position 63)
        "crusher_opened": "kbn",         # event {} after using a crusher (skill 181, rune workshop of Bonta, 2026-10-26); items go in with trade_add_item {1: uid, 3: quantity (negative takes out)}
        "crush": "jxy",                  # client: {1: changes to the window so far, 2: focused effect id (absent: normal), 3: 1}
        "crush_result": "kag",           # event repeated {1: {1: coefficient before (float32), 2: after, 3: uid crushed, 4: {1: quantity, 2: rune item id} repeated}}; a batch returns one result per item (2026-10-27)
        "price_history_request": "iqp",  # client, request id -1: {1: item id}; the item's price history window (2026-10-26)
        "price_history": "ire",          # event: repeated 1 {1: unit price, 2: item id, 3: ISO time, 4: quantity} = each sale of the last ~24 h, repeated 3 {same} = one per day for 30 days: quantity-weighted mean unit price (rounded down), time of the day's last sale, units (economy/history.py)
        "market_bought": "jzx",          # {2: market entry id, 3: 1}: a purchase went through (2026-10-26: entry 866 = Iron)
        "market_info": "jyt",            # event after opening a marketplace (skill 355): {1: {1: packed item types sold, 2: 398, 3: 1261, 4: -1, 6: 200, 7: packed lot sizes 1, 10, 100, 1000, 9: 672 (h listed = 28 days?)}}
        "storage_view": "itq",           # client, right after a marketplace ({2: 1, 3: packed 2}) or a workbench ({2: 2, 3: packed 2, 3}) opens; probably which storages to show (the bank is used by both), copied
        "market_type": "kcp",            # client: {2: item type, 3: 1} show a type (answered by market_type_items), {2: type} stop
        "market_type_items": "kbj",      # event: {1: packed item ids on sale, 2: item type}
        "market_item": "kcy",            # client: {1: item id, 2: 1} open an item (answered by market_item_prices), {1: item id} close it
        "market_item_prices": "jzs",     # event: {1: {1: item id, 2: packed cheapest price per lot size (1, 10, 100, 1000), 3: market entry id, 4: type, 5: stats}, 2: type, 3: item id}; without 1 when the item is closed or not on sale. Field 1 REPEATS: a resource has one entry (its cheapest price per size); equipment has one entry per listing, in no order, each with its price at size 1 (48 for the Ancestral Torc), so the cheapest is the minimum
        "market_prices_update": "kas",   # event while an item is open, and after each purchase: {1: packed prices, 2: item id, 3: type, 4: entry id}
        "job_skills": "ipg",             # at login, before jobs: repeated 1 {1: job id, 2: repeated {3: skill id, 2 (gathering): {1: {1: most, 2: fewest} a harvest, 2: 30}}}; read: docs/prototype/map-page.md
        "jobs": "ipz",                 # repeated 1 {5: job id, 1: level, 2: xp, 3: xp at level start, 6: xp for next level}; the 20 professions
        "friends": "kmt",                # repeated 1 {3: {5: character id, 9: level, 12: name}}
        "group_invite": "ije",           # {3: inviter name, 5: party id, 6: our id, 7: inviter id}
        "group_state": "iiw",            # {2: party id, 6: leader id, 10: member {3: id, 4: {3: level, 6: name}}...}
        "group_left": "ihz",             # {2: party id}
        "leader_position": "ijc",        # {1: leader cell, 2: leader id, 3: {6: map id}}; sent when we start following, and again every time the leader moves while we follow
        "follow_ack": "ihw",             # reply to follow_leader
        "unfollow_event": "ikb",         # {1: id of the member who stopped following}
        "unfollow_ack": "iie",           # reply to unfollow
        # trades: field meanings from two recordings (2026-10-24 the side asked, 2026-10-25 the requester's side)
        "trade_request": "kaz",          # {1: 1, 2: requester id, 3: id of the one asked}; also sent to the requester
        "trade_opened": "kbc",           # {2: id of the one asked, 6: requester id, 1/7 and 4/5: pods and max pods of each (which is whose: unknown)}
        "trade_items": "kch",            # {1: 1 when it is the PARTNER's side (absent: ours), 3: {1: {3: quantity, 4: item id, 5: uid}, 4: position}...}; each one is a change to the window
        "trade_ready": "kec",            # {1: 1 = accepted (absent: acceptance withdrawn, e.g. by a change to the window), 2: player id}
        "trade_closed": "kbr",           # {1: 11, 2: 1 when the trade went through (absent: cancelled)}
        "trade_change_other": "kdr",     # body not seen yet. Seen once, 2.5 s after the window opened (after only untradeable items were offered); the partner's acceptance then named one change more than that side's kch count (9 vs 8), so it is counted as a change (ASSUMPTION)
        "fight_joined": "jxi",           # {1: our id, 4: monster group id, 7: fight id}
        "fight_fighter": "jwj",          # {1: fighter record}, observed at preparation
        "fight_fighters": "juo",         # repeated 1: fighter records, observed at fight start
        "fight_spell_bar": "juf",        # observed field 2 spell slots; fields 4,6 identify fighter
        "fight_spell_modifier": "hkg",   # field 1: lac spell modifier; field 2: fighter id
        "fight_positions": "kjl",        # repeated 2 {2: fighter id, 3: cell, 4: direction}
        "fight_turn_order": "jvu",       # repeated 1 {2: {1: fighter id}}, observed in preparation
        "fight_stat_update": "jtk",      # {1: stat container, 2: fighter id}
        "fight_action": "jsq",           # action id in 22; payload varies by action
        "fight_start_cells": "jxk",      # {1: {1, 2: packed starting cells}, 2: team indicator}
        "fight_started": "jxr",          # preparation ends
        "fight_ended": "jwp",            # results
        "round_start": "jvi",            # {1: round number}
        "turn_start": "jvj",             # {2: duration, 3: fighter id (-1 = monster), 7: round}
        "your_turn": "jte",              # {} sent only when it is our turn
        "turn_end": "jup",               # {2: fighter id}
        "move_refused": "jpc",           # {2: code, 3: ?}: 18 (-5) the move started from a cell the server does not have us on (the client then moved again from its LAST CONFIRMED cell); 7 (-7) an impossible path (a cliff, Sufokia [15,27]); 19 (5) every move refused for minutes on Sufokia [17,24], taken to mean a move of ours still under way. See client/session.py REFUSED_PENDING
        "member_fight": "iia",           # a group member entered a fight: {1: fight id, 2: account id, 4: name, 5: character id, 6: {6: map id}, 7: party id}
        "characteristics": "krg",        # {1: {6: kamas, 11: experience, 8: experience at level start, 2: experience for the next level, 1: characteristic entries...}}
        "fighter_ready": "jxd",          # fight placement: {2: fighter id, 3: 1 when ready}
        "sequence_marker": "jsy",        # fight: {2: action id, 3: kind, 4: author fighter id}
        "sequence_batch_end": "jug",     # fight: {2: fighter id} ends a batch of events; the client answers with turn_ready
        # --- actions, client -> server (request id -1)
        "group_accept": "ijh",           # {1: party id}
        "group_leave": "ihb",            # {4: party id}
        "follow_leader": "ihi",          # {} start following the group leader. The real client sends it on joining a group when its auto-follow setting is on
        "unfollow": "ikr",               # {} stop following
        "trade_ask": "jzf",              # {1: id of the player we ask}: request a trade
        "trade_accept": "kax",           # {}
        "trade_add_items": "jyk",        # {1: packed uids}: whole stacks; the server refuses untradeable ones
        "trade_add_item": "jys",         # {1: uid, 3: quantity}: one stack, or part of it
        "trade_confirm": "kba",          # {1: changes to the window so far, 2: 1}: accept; without 2: withdraw our acceptance. Cancel = dialog_leave
        "end_turn": "jwo",               # {} skips / ends our turn
        "attribute_spend": "krc",        # {2: vitality, 4: chance, 8: wisdom, ...}: per attribute the TOTAL attribute points spent on it so far; a real request (ids 12, 13, 14 were used), answered by iqq and the stats message
        "achievement_claim": "mdw",      # {1: achievement id}
        "ping_reply": "loj",             # {1: latency in ms}, a numbered call (the shared counter: 3 for the first, as in the recordings); the official client answers every `lou` within ~5 ms (225, 192, 178, 184 ms in four recordings); the server sends no reply
        "interactive_use": "itz",        # {1: interactive element id, 3: skill instance uid}: use a transport, a door ...; the map-info message lists both (recording of the client's own travel)
        "travel_destination": "hhp",     # {1: destination map id}: the client sends it when a trip starts (world-map click or /travel); answered by hgu
        "item_move": "ito",              # {1: quantity, 2: uid, 3: position}: equip / unequip
        "item_use": "iql",               # {1: uid}: use or consume one
        "item_destroy": "itp",           # {1: {1: quantity, 3: uid}}
        "market_sell": "jyq",            # {1: uid, 2: quantity, 3: price}
        "market_buy": "kbf",             # {1: quantity, 3: listing id, 5: price}
        "fight_join": "jwz",             # {2: fight id, 3: the group member's character id}: join a member's fight on our map
        "fight_map_loaded": "igk",       # {}; ~1 s after the map change into a fight, with map_info_request(fight map)
        "fight_prepare": "kua",          # {}; sent twice after joining a fight (purpose unknown)
        "fight_prepare_end": "kto",      # {}; after fight_prepare
        "sequence_ack": "jst",           # {2: action id, 3: 1}: for each sequence_marker of ours whose kind (field 3) is not 3
        "turn_ready": "jtd",             # {1: 1}: once per sequence_batch_end, ~0.2-0.4 s later
        "fight_ready": "jxj",            # {1: 1}
        "fight_place": "jxb",            # {1: cell, 2: fighter id}, observed in preparation
        "attack_group": "hms",           # {2: monster group actor id}: start a fight
        "cast_spell": "jsr",             # {1: spell id, 2: target cell}
        # --- NPC dialogues (recording of 2026-10-25: Kanojedo Guard on map 88212247, two replies that each ended the dialogue)
        "npc_action": "ilt",             # client {1: action (3 = talk), 2: map id, 3: NPC actor id (negative, -20000)}
        "npc_dialog_open": "ilx",        # server {3: map id, 5: NPC actor id}
        "npc_question": "ilf",           # server {1: {1: reply id} (one per reply offered, in the order shown), 3: message id}
        "npc_reply": "iky",              # client {1: reply id}
        "dialog_left": "kis",            # server {1: 1}: the dialogue closed (1 = an NPC dialogue, as Dofus 2's DialogTypeEnum: ASSUMPTION)
        "dialog_leave": "kiq",           # client {}: close the dialogue without a reply (Escape); answered by kis 0.14 s later (2026-10-25)
    },
}


class Messages:
    def __init__(self, game_version: str):
        if game_version not in REGISTRY:
            raise KeyError(f"no message registry for {game_version}; capture and map this build first")
        self.version = game_version
        self.key = REGISTRY[game_version]
        self.name = {v: k for k, v in self.key.items()}
        self.fields = FIELDS.get(game_version)   # this build's field numbers -> the ones the readers know (None: the same)

    def has(self, *names: str) -> bool:
        """Whether this build maps every one of these messages."""
        return all(n in self.key for n in names)

    # --- game envelope: reply 1{1: id, 2: Any}, event 3{1: Any}, request 4{1: id, 2: Any} (2{...} from REQUEST_FIELD's builds on)

    def parse(self, payload: bytes) -> "GameMessage | None":
        fields = decode(payload)
        if not fields or len(fields) != 1 or not isinstance(fields[0][1], list):
            return None
        kind = {1: "reply", 2: "request", 3: "event", 4: "request"}.get(fields[0][0])   # 2 or 4: either build (a connection
        # server message also starts with 2, but holds no type URL, so it stops below)
        inner = dict(fields[0][1])
        any_ = inner.get(1 if kind == "event" else 2)
        if kind is None or not isinstance(any_, list):
            return None
        any_ = dict(any_)
        key = str(any_.get(1, "")).removeprefix(TYPE_PREFIX)
        body = any_.get(2, [])
        rid = inner.get(1) if kind != "event" else None
        if isinstance(rid, int) and rid >= 1 << 63:
            rid -= 1 << 64
        raw = _scan_len(_scan_len(_scan_len(payload, fields[0][0]) or b"", 1 if kind == "event" else 2) or b"", 2) or b""
        name = self.name.get(key)
        if self.fields is not None and name is not None and raw:
            raw = renumber(raw, self.fields[name])
            body = decode(raw) or []
        return GameMessage(kind, rid, key, name, body if isinstance(body, list) else [], raw)


def renumber(raw: bytes, table: dict) -> bytes:
    """A message with its field numbers changed by `table` ({number: new number, or (new number, table of that sub-message)}),
    values kept byte for byte. Fields the table does not name are left out: a reader must not take them for others."""
    out, pos = bytearray(), 0
    while pos < len(raw):
        header = read_varint(raw, pos)
        if header is None:
            break
        tag, start = header
        wire, number = tag & 7, tag >> 3
        if wire == 0:
            value = read_varint(raw, start)
            if value is None:
                break
            end = value[1]
        elif wire == 2:
            length = read_varint(raw, start)
            if length is None or length[1] + length[0] > len(raw):
                break
            end = length[1] + length[0]
        elif wire in (1, 5):
            end = start + (8 if wire == 1 else 4)
        else:
            break
        pos = end
        target = table.get(number)
        if target is None:
            continue
        if isinstance(target, tuple):
            target, sub = target
            if wire == 2:
                inner = renumber(raw[length[1]:end], sub)
                out += write_varint(target << 3 | 2) + write_varint(len(inner)) + inner
                continue
        out += write_varint(target << 3 | wire) + raw[start:end]
    return bytes(out)


def invert(table: dict) -> dict:
    return {(t[0] if isinstance(t, tuple) else t): ((n, invert(t[1])) if isinstance(t, tuple) else n) for n, t in table.items()}


@dataclass(frozen=True)
class GameMessage:
    kind: str                  # request | reply | event
    request_id: int | None
    key: str                   # obfuscated type key, e.g. "jok"
    name: str | None           # our semantic name, if known for this build
    body: list                 # decoded fields. The decoder guesses whether a byte string is text, a nested message or
    #                            raw bytes, so a field of packed numbers can come out wrong. Use `packed` for those.
    raw_body: bytes = b""      # the message body exactly as sent

    def field(self, number: int, default=None):
        return next((v for n, v in self.body if n == number), default)

    def packed(self, number: int) -> list[int]:
        """Field `number` read as packed varints straight from the bytes ([] if absent). Never guesses."""
        data = _scan_len(self.raw_body, number)
        return unpack_varints(data) if data else []


def _scan_len(buf: bytes, number: int) -> bytes | None:
    """The bytes of the first length-delimited top-level field `number` of a protobuf message, or None."""
    pos = 0
    try:
        while pos < len(buf):
            header = read_varint(buf, pos)
            if header is None:
                return None
            tag, pos = header
            wire = tag & 7
            if wire == 0:
                value = read_varint(buf, pos)
                if value is None:
                    return None
                pos = value[1]
            elif wire == 2:
                length = read_varint(buf, pos)
                if length is None or length[1] + length[0] > len(buf):
                    return None
                start = length[1]
                if tag >> 3 == number:
                    return bytes(buf[start:start + length[0]])
                pos = start + length[0]
            elif wire == 1:
                pos += 8
            elif wire == 5:
                pos += 4
            else:
                return None
    except ValueError:
        return None
    return None


def fixed32_fields(buf: bytes) -> dict[int, float]:
    """The top-level 32-bit float fields of a message (wire type 5), which scan_fields skips: {field number: value}."""
    import struct

    out, pos = {}, 0
    try:
        while pos < len(buf):
            header = read_varint(buf, pos)
            if header is None:
                break
            tag, pos = header
            wire = tag & 7
            if wire == 0:
                value = read_varint(buf, pos)
                if value is None:
                    break
                pos = value[1]
            elif wire == 2:
                length = read_varint(buf, pos)
                if length is None:
                    break
                pos = length[1] + length[0]
            elif wire == 1:
                pos += 8
            elif wire == 5:
                out[tag >> 3] = struct.unpack_from("<f", buf, pos)[0]
                pos += 4
            else:
                break
    except (ValueError, struct.error):
        pass
    return out


def scan_fields(buf: bytes) -> list[tuple[int, int | bytes]]:
    """Top-level fields of a protobuf message as (number, value): varints as ints (negatives restored), length-delimited as
    raw bytes, never guessed to be anything else. Stops at the first thing it cannot read."""
    out, pos = [], 0
    try:
        while pos < len(buf):
            header = read_varint(buf, pos)
            if header is None:
                break
            tag, pos = header
            wire = tag & 7
            if wire == 0:
                value = read_varint(buf, pos)
                if value is None:
                    break
                pos = value[1]
                out.append((tag >> 3, value[0] - (1 << 64) if value[0] >= 1 << 63 else value[0]))
            elif wire == 2:
                length = read_varint(buf, pos)
                if length is None or length[1] + length[0] > len(buf):
                    break
                out.append((tag >> 3, bytes(buf[length[1]:length[1] + length[0]])))
                pos = length[1] + length[0]
            elif wire == 1:
                pos += 8
            elif wire == 5:
                pos += 4
            else:
                break
    except ValueError:
        pass
    return out


def unpack_varints(data: bytes) -> list[int]:
    out, pos = [], 0
    while pos < len(data):
        value, pos = read_varint(data, pos)
        out.append(value)
    return out

# ASSUMPTION (2026-11-19): build 3.7.14.18 keeps the messages of 3.7.12.12 (3.7.13.17 did: all 170 classes were identical),
# so it uses the same table. Not captured on 3.7.14.18 yet; if a message fails there, compare a recording first.
REGISTRY["3.7.14.18"] = REGISTRY["3.7.12.12"]

# Build 3.8.2.5 (2026-12-08): every key and field number changed, requests moved to envelope field 2 (protocol/build_3_8_2_5.py).
from kamakit.protocol import build_3_8_2_5 as _b3825   # noqa: E402

REGISTRY["3.8.2.5"] = _b3825.KEYS
FIELDS["3.8.2.5"] = _b3825.FIELDS
REQUEST_FIELD["3.8.2.5"] = 2

# Build 3.8.4.9 (2026-12-15): every key renamed again, fields as in 3.8.2.5 (protocol/build_3_8_4_9.py).
from kamakit.protocol import build_3_8_4_9 as _b3849   # noqa: E402

REGISTRY["3.8.4.9"] = _b3849.KEYS
FIELDS["3.8.4.9"] = _b3849.FIELDS
REQUEST_FIELD["3.8.4.9"] = 2
