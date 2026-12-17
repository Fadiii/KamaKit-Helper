"""Build 3.8.4.9 (seen 2026-12-15): new message keys only.

Read from redacted recordings of the official client (update-3.8.4.9-*.jsonl), compared with the recordings of 3.8.2.5
(`kamakit capture remap`, then by hand: docs/prototype/protocol-remap.md). Field numbers, nesting and the request envelope (field 2)
are those of 3.8.2.5, so its field table is used as it is (every matched message had the same field shape).

The keys moved almost in one block: from `ijv` on, nearly every new key is its 3.8.2.5 key plus a constant in base 26 (40,768 to 40,779,
one less after each type taken out), so a key between two checked ones is known from its neighbours. Below `ijv` (Zaaps, fights'
`attack_group`) the gap varies, and those keys were read from their contents.

A third recording (login, the Sell tab, an achievement claimed) confirmed the login, selling and claiming keys, which had been predicted.
ASSUMPTION (`# predicted`): keys not seen in any recording, taken from the two checked neighbours with the same gap: moving an item,
an achievement completed.
"""

from kamakit.protocol.build_3_8_2_5 import FIELDS  # noqa: F401 - the same field numbers as 3.8.2.5

KEYS = {
    # login
    "auth_ticket": "ctax", "server_key_request": "ctbt", "client_key": "ctbw", "character_list_request": "ctfl",
    "character_list": "ctgj",
    "character_select": "ctgt", "ready": "cubq", "tick": "cucj", "ping": "cubr", "ping_reply": "cubz",
    "server_time": "cuca", "heartbeat": "ctaw", "heartbeat_reply": "ctbg",
    # character
    "characteristics": "cteh", "pods": "crdi", "jobs": "crbl", "achievements": "curs",
    "quest_list": "cqmi", "quest_details": "cqlz",
    # items and kamas
    "inventory": "crcp", "item_added": "crdd", "item_quantity": "crde", "kamas_update": "crcy", "info_message": "cuce",
    "item_move": "crfb", "item_moved": "crdg",   # predicted
    # bank
    "storage_opened": "cspt", "bank_contents": "cree", "bank_kamas_update": "crem", "bank_kamas_transfer": "cspp",
    # map
    "current_map": "csaf", "movement": "csak", "move_request": "csaz", "move_confirm": "csav", "change_map": "csbf",
    "map_info_request": "csye", "map_extra_request": "csay", "map_loaded": "cuko", "map_complementary": "crzr",
    "map_actor_updates": "csap", "map_actor_removed": "csya",
    "interactive_use": "crfp", "interactive_used": "crfn", "zone_bonuses": "cukr",
    # Zaaps (read from their contents: the same known Zaaps, destinations and choices as in 3.8.2.5)
    "known_zaaps": "chmg", "teleport_destinations": "chmr", "teleport_choose": "chql",
    # marketplace
    "storage_view": "crev", "market_info": "csnq", "market_type": "csnf", "market_type_items": "csqc", "market_item": "csqu",
    "market_item_prices": "csrv", "market_prices_update": "csno", "market_buy": "csnc", "market_bought": "csnk",
    "market_sell_opened": "csoj", "market_sales_history_request": "ctlt", "market_sales_history": "ctls",
    "market_listing_added": "csmh", "market_sell": "csmy", "market_sell_prices": "csqj",
    "price_history_request": "crcu", "price_history": "crdx", "average_prices": "crdl",
    # NPCs and dialogues
    "npc_action": "cqxo", "npc_dialog_open": "cqxg", "npc_question": "cqxn", "npc_reply": "cqya", "dialog_leave": "csvr", "dialog_left": "csvx",
    # exchange windows and crafting
    "trade_closed": "csrs", "craft_opened_window": "csph", "craft_recipe": "csql", "trade_items": "csqa", "trade_confirm": "cslu",
    "exchange_item_removed": "csoo", "item_removed": "crcr", "item_crafted": "crdq", "craft_result": "csoy",
    # crushing, Perceptor Watch, quests, achievements, fights
    "crusher_opened": "csrr", "trade_add_item": "csne", "crush": "cspq", "crush_result": "csmd",
    "alliance_perceptors": "cuos",
    "quest_started": "cqmu", "quest_objective_update": "cqmm", "quest_finished": "cqmc",
    "achievement_completed": "cuqu",   # predicted
    "achievement_claimed": "cuqr",
    "xp_gained": "cten", "achievement_details": "cuqs", "achievement_overview": "cuqy",
    "attack_group": "cppw", "fight_joined": "cslo", "fight_started": "csle", "fight_ended": "csgl",
}
