"""Build 3.8.2.5 (the update of 2026-12-08): new message keys, and new field numbers inside every message.

Read from one recording of the official client on 2026-12-09 (a login, Zaap and Zaapi trips, a resource marketplace: types,
items, price histories and one purchase, an NPC, the alliance window, ~7 minutes), compared with redacted recordings of 3.7.14.18
(`kamakit capture remap`, then each message by hand). Requests now come in envelope
field 2 (`messages.REQUEST_FIELD`).

KEYS: our name -> this build's key. FIELDS: our name -> {this build's field: the 3.7.12.12 field the readers use, or (field, table of
the sub-message)}; fields not listed are dropped. Only what the Helper reads is mapped, each one checked on values present in both
builds' recordings unless marked ASSUMPTION. A second recording (same day: crushing, a perceptor, a quest, achievements, a fight) added
the rest of what the Helper reads; trades between players and groups are still missing (not recorded).
"""

# --- sub-messages used in several places
ITEM = {1: (1, {1: 1, 2: 4}), 4: 5, 5: 3, 6: 4}   # {per location {quantity, 1 bag / 2 bank / 3 haven}, uid, quantity, item id}
ITEM_ENTRY = {1: 4, 2: (1, ITEM)}              # {position, item}: old {4: position, 1: item}
QUEST_DETAIL = {1: 1, 2: (3, {3: 1, 1: (3, {2: 1, 3: 4, 4: 2})})}   # {quest, step {step id, objective {status, id, name}}}
CHARACTERISTIC = {5: 2, 4: (5, {1: 1, 3: 7, 5: 3, 6: 5}), 2: (1, {5: 1, 7: 4}), 3: (3, {1: 2})}
PRICE_SALE = {1: 4, 2: 1, 3: 2, 4: 3}         # {quantity, unit price, item id, time}: old {4, 1, 2, 3}
# Someone on the map: {id, {direction, cell}, {look, what: player {name}, NPC {NPC id}, monster group {leader, others}}}. Kinds were
# 3 player, 4 NPC, 5 monsters; now 6, 9, 2 (checked: NPC 6639 = Captain Draphter, monsters 4557..4560 = the robots of the maps visited)
MONSTER = {1: 2, 3: 3, 4: 4, 5: 5}           # {grade, look, level, monster id}
# A perceptor of the alliance window's list: {uuid, map, sub-area, placed (s), {x, y}, owner's name, level?, loot {kamas value, pods},
# owner's character id}: old {12, 11, -, -, 2 {3: x, 1: y}, 8, -, 1 {2 {3: kamas, 1: pods}}, 10} (client/perceptors.py)
PERCEPTOR = {1: 12, 2: 11, 6: (2, {1: 3, 2: 1}), 7: 8, 11: (1, {1: (2, {1: 3, 2: 1})}), 16: 10}
# Our block of the fight results: {result (2 = won), {our id, {{experience}, level}}, loot {drop {item {id, quantity}}..., kamas}};
# experience {total, for the next level, gained, at level start}: old {3, 6, 8, 4} (client/state.py _loot_from_results)
FIGHT_RESULT = {3: 1, 4: (2, {5: 5, 1: (3, {1: (1, {1: (1, {1: 3, 2: 6, 3: 8, 8: 4})}), 2: 2})}), 2: (3, {1: (1, {5: (3, {1: 3, 3: 1})}), 2: 2})}
ACHIEVEMENT_PROGRESS = {1: 1, 2: (2, {1: 1, 2: 2, 3: 3})}   # {achievement, objective {value, max, objective id}}
ACTOR = {1: 1, 2: (2, {4: 3, 2: 4}), 3: (3, {3: (1, {
    6: (3, {2: 5}),
    9: (4, {6: 1, 5: 7}),
    2: (5, {1: 1, 4: 5, 2: (6, {1: (3, MONSTER), 2: (4, MONSTER)})}),
})})}

KEYS = {
    # login
    "auth_ticket": "ksq", "server_key_request": "ktm", "client_key": "ktp", "character_list_request": "kxf",
    "character_list": "kyd", "character_select": "kyn", "ready": "lto", "tick": "luh", "ping": "ltp", "ping_reply": "ltx",
    "server_time": "lty", "heartbeat": "ksp", "heartbeat_reply": "ksz",
    # character
    "characteristics": "kwb", "pods": "iuz", "jobs": "itb", "achievements": "mju",
    "quest_list": "idx", "quest_details": "idn",
    # items and kamas
    "inventory": "iuf", "item_added": "iuu", "item_quantity": "iuv", "item_move": "iws", "item_moved": "iux", "kamas_update": "iup",
    "info_message": "luc",
    # bank (opened through the banker's dialogue: `storage_opened` {2: 15}, then the contents)
    "storage_opened": "khm", "bank_contents": "ivv", "bank_kamas_update": "iwd", "bank_kamas_transfer": "khi",
    # map
    "current_map": "jrx", "movement": "jsc", "move_request": "jsr", "move_confirm": "jsn", "change_map": "jsx",
    "map_info_request": "kpx", "map_extra_request": "jsq", "map_loaded": "mco", "map_complementary": "jrj",
    "map_actor_updates": "jsh", "map_actor_removed": "kpt",
    "interactive_use": "ixg", "interactive_used": "ixe", "zone_bonuses": "mcr",
    # Zaaps
    "known_zaaps": "hjv", "teleport_destinations": "hjz", "teleport_choose": "hkc",
    # marketplace
    "storage_view": "iwm", "market_info": "kfj", "market_type": "kex", "market_type_items": "khv", "market_item": "kin",
    "market_item_prices": "kjo", "market_prices_update": "kfh", "market_buy": "keu", "market_bought": "kfd",
    # the Sell tab (helper/trades.py reads them raw): our listings, a listing accepted, the request that made it, an item's cheapest prices
    "market_sell_opened": "kgc", "market_listing_added": "kdz", "market_sell": "keq", "market_sell_prices": "kic",
    "market_sales_history_request": "ldn", "market_sales_history": "ldm",   # the marketplace's sales history tab (recording of 2026-12-13, client 3.8.4.8: same keys)
    "price_history_request": "iul", "price_history": "ivo", "average_prices": "ivc",
    # NPCs and dialogues
    "npc_action": "ipe", "npc_dialog_open": "iow", "npc_question": "ipd", "npc_reply": "ipq", "dialog_leave": "knk", "dialog_left": "knq",
    # exchange windows (marketplace, workbench, bank) and crafting (one craft at a workbench, 61-66 s)
    "trade_closed": "kjl", "craft_opened_window": "kha", "craft_recipe": "kie", "trade_items": "kht", "trade_confirm": "kdm",
    "exchange_item_removed": "kgh", "item_removed": "iuh", "item_crafted": "ivh", "craft_result": "kgr",
    # second recording (2026-12-09): crushing, Perceptor Watch, a quest started and finished, achievements, a fight
    "crusher_opened": "kjk", "trade_add_item": "kew", "crush": "khj", "crush_result": "kdv",
    "alliance_perceptors": "mgs",
    "quest_started": "iej", "quest_objective_update": "ieb", "quest_finished": "idq",
    "achievement_completed": "miw", "achievement_claimed": "mit", "xp_gained": "kwh",
    "achievement_details": "miu", "achievement_overview": "mja",
    "attack_group": "hpx", "fight_joined": "kdg", "fight_started": "kcw", "fight_ended": "jyd",
}
# Not mapped: job_skills (`isr`, not read by the Helper), trades with players and groups (not recorded), and the fight messages that only
# older research read (turns, actions, placement): the Helper only times a fight from its start to its results.

FIELDS = {
    "auth_ticket": {1: 1, 2: 2}, "client_key": {1: 1}, "server_key_request": {}, "character_list_request": {},
    "character_list": {1: (2, {1: 3, 2: (4, {1: 3, 2: 6, 5: (5, {6: 3})})})},   # {id, {level, name, {class}}}
    "character_select": {1: 1},
    "ready": {1: 1}, "tick": {}, "ping": {}, "ping_reply": {1: 1},
    "server_time": {2: 1, 1: 2},                       # {60, epoch ms}: old {epoch ms, 60}
    "heartbeat": {2: 2}, "heartbeat_reply": {4: 1},
    # {wrapper: {kamas, experience, at level start, for the next level, characteristic...}}
    "characteristics": {3: (1, {3: 6, 4: 11, 5: 8, 10: 2, 6: (1, CHARACTERISTIC)})},
    "pods": {1: 1, 2: 2},
    "jobs": {2: (1, {1: 1, 2: 5, 3: 2, 6: 3, 4: 6})},  # {level, job id, xp, xp at level start, xp for the next}
    "achievements": {1: (1, {3: 1, 2: 2, 1: 3})},       # {character id, achievement id}; 1 -> 3 (reward waiting): ASSUMPTION, not seen
    "quest_list": {1: (5, {1: 2, 2: 1}), 3: 2, 4: (6, QUEST_DETAIL)},   # finished {quest, 1}, active ids, details
    "quest_details": {1: (1, QUEST_DETAIL)},
    "inventory": {1: (2, ITEM_ENTRY), 3: 4},            # {entry..., kamas}
    "item_added": {1: (2, ITEM_ENTRY)},
    "item_quantity": {2: (3, {1: 1, 2: 3}), 3: (2, {1: 1, 2: 4})},
    "item_move": {1: 2, 2: 3, 3: 1},                   # {uid, position, quantity}
    "item_moved": {2: 1, 3: 3},                        # {uid, position}
    "storage_opened": {1: 1, 2: 2},                    # {2147483647, kind}: 15 the bank (after the banker's reply); 18 another (not known)
    "bank_contents": {1: (2, ITEM_ENTRY), 3: 1},       # {entry..., bank kamas}
    "bank_kamas_update": {2: 1},
    "bank_kamas_transfer": {2: 1},                     # signed: a withdrawal is negative   # {stack {quantity, uid}, per container {quantity, container}}
    "kamas_update": {1: 2},
    "info_message": {4: 2, 3: 4},                       # {parameters..., message id}
    "current_map": {1: 1},
    "movement": {6: 1, 1: 2, 3: 4},                     # {packed key movements, seq, actor id}
    "move_request": {3: 1, 2: 2}, "move_confirm": {}, "change_map": {2: 2},
    "map_info_request": {1: 1}, "map_extra_request": {1: 1}, "map_loaded": {},
    # {element {1, cell, uid, skills {?, skill id, element id}}..., actor...}: old 7 {2, 4: cell, 6: uid, 5 {2, 3: skill, 1: element}}
    # Resource nodes (checked 2026-12-16 on the 3.8.4.9 recordings, same layout): an element's skills that cannot be used now (a harvested
    # node) are in its field 3, not 2, and its field 1 is taken for the node's harvest bonus in % (0 to 28 seen; ASSUMPTION); the nodes'
    # states are the top-level 8 {1: state (absent = 0, ready; 1 harvested), 2: cell, 4: uid, 5: 1}. 3.7.12.12 had no reader for these:
    # they get numbers of our own, 8, 9 and 10 (client/nodes.py)
    "map_complementary": {14: (3, ACTOR), 9: (7, {4: 2, 6: 4, 5: 6, 1: 10, 2: (5, {2: 2, 3: 3, 4: 1}), 3: (8, {2: 2, 3: 3, 4: 1})}),
                          8: (9, {1: 1, 2: 2, 4: 4, 5: 5})},
    "map_actor_updates": {1: (1, ACTOR)},
    "map_actor_removed": {1: 1},
    "interactive_use": {1: 1, 3: 3},
    "interactive_used": {1: 1, 4: 2, 5: 4, 3: 5},       # {element, 1, actor, skill id}
    "zone_bonuses": {2: (1, {2: 1, 3: 2, 4: 3, 5: 5})},  # {anomaly, bonus %, sub-area, expiry}
    "known_zaaps": {1: 1},
    # {Zaapi: 1, destination {map id, sub-area, ?, cost}}: old {2: 1, 4 {4: map, 6: sub-area, 1: ?, 2: cost}}
    "teleport_destinations": {1: 2, 3: (4, {1: 4, 3: 6, 4: 1, 5: 2})},
    "teleport_choose": {3: 1, 1: 2},                    # Zaap {2: 5, 3: map}, Zaapi {1: 1, 2: 1, 3: map}: 2 is new (not mapped)
    "storage_view": {1: 3, 3: 2},
    "market_info": {},
    "market_type": {1: 2, 2: 3},
    "market_type_items": {1: 2, 2: 1},
    "market_item": {1: 1, 2: 2},
    "market_item_prices": {1: 2, 2: (1, {1: 3, 2: 2, 3: 4, 5: 1}), 3: 3},   # {type, {entry id, prices, type, item id}, item id}
    "market_prices_update": {1: 1, 3: 2, 4: 4, 5: 3},
    "market_buy": {1: 3, 2: 5, 3: 1},                   # {entry id, price, quantity}
    "market_bought": {1: 2, 2: 3},
    # the Sell tab, numbers kept as sent (helper/trades.py): an item is {2: item id, 3: units, 4: uid}
    "market_sell_opened": {1: (1, {4: 4}), 2: (2, {1: 1, 3: 3, 4: (4, {2: 2, 3: 3, 4: 4})})},   # {{sale slots}, listings {seconds left, price, item}}
    "market_listing_added": {1: 1, 3: 3, 5: (5, {2: 2, 3: 3, 4: 4})},                            # {seconds left, price, item}
    "market_sell": {1: 1, 2: 2, 3: 3},                                                            # client: {inventory uid, units, price}
    "market_sales_history_request": {},                                                           # client: empty
    "market_sales_history": {1: (1, {1: 1, 2: (2, {1: 1, 4: 4}), 3: 3, 5: 5})},                   # sales {kamas, {item id, units}, time (ISO, UTC), 1261 in every row: unknown}
    "market_sell_prices": {1: 1, 3: (3, {2: 2})},                                                 # {item id, {cheapest price per lot size}}
    "price_history_request": {1: 1},
    "price_history": {1: (1, PRICE_SALE), 2: (3, PRICE_SALE)},   # sales of the last day, then one per day
    "average_prices": {1: (3, {1: 1, 3: 2})},
    "npc_action": {4: 1, 3: 2, 1: 3},                  # {NPC actor, map, action}
    "npc_dialog_open": {2: 3, 3: 5},                   # {map, NPC actor}
    "npc_question": {1: (1, {3: 1}), 2: 3},            # {reply {id}..., message id}
    "npc_reply": {1: 1}, "dialog_leave": {},
    "dialog_left": {2: 1},                             # {1 an NPC, 10 a Zaap}
    "trade_closed": {1: 1},                            # {11}: a window closed (the marketplace, the workbench, the bank)
    "craft_opened_window": {3: 1},                     # {skill id}
    "craft_recipe": {1: 1},                            # {item id to craft}
    "trade_items": {1: 1, 4: (3, ITEM_ENTRY)},         # {0 ours, entry}: an ingredient put in
    "trade_confirm": {2: 1, 3: 2},                     # {changes so far, 1}
    "exchange_item_removed": {2: 3},                   # {uid}
    "item_removed": {1: 1},                            # {uid}
    "item_crafted": {1: (1, ITEM_ENTRY)},
    "craft_result": {3: 1, 2: (2, {1: (4, ITEM)})},    # {2 crafted, {item}}
    # crushing (one item, 280, normal, 44-48 s): put in {uid, quantity}, crush {changes so far, 1}, result {item {rune {quantity, id}...,
    # coefficient before (float), uid, after}}: old {1: before, 2: after, 3: uid, 4: runes}
    "crusher_opened": {}, "trade_add_item": {1: 1, 2: 3},
    "crush": {1: 1, 2: 3, 3: 2},                       # 3 -> 2 (focused effect): ASSUMPTION, only a normal crush was recorded
    "crush_result": {1: (1, {1: (4, {1: 1, 2: 2}), 2: 1, 5: 3, 7: 2})},
    "alliance_perceptors": {5: (3, PERCEPTOR)},         # {guild, member..., perceptor...}: one perceptor, placed at 133 s, 17 then 60 pods
    "quest_started": {1: 1},                           # {quest} (983, accepted at 264 s)
    "quest_objective_update": {1: 2, 3: 1},            # {quest, objective}: old {objective, quest}
    "quest_finished": {2: 1},                          # {quest} (983 at 290 s)
    "achievement_completed": {1: (3, {3: 1, 2: 2, 4: 3})},   # {{character, achievement, 200}} (8832 and 854 at 479 s)
    "achievement_claimed": {2: 1, 3: 3},                # {achievement, 1} (both claimed at 484 s)
    # How far each achievement is, objective by objective. `miu` answers the client opening a category of the achievements window
    # (`mjr` {category}); `mja` comes when the window opens (two unfinished achievements at 292 s). Entry {achievement, objective
    # {value, max, objective id}...}: a finished objective has no value (854 at 364 s: thirteen without, one with 0; completed at 479 s)
    "achievement_details": {1: (1, ACHIEVEMENT_PROGRESS)},
    "achievement_overview": {3: (1, ACHIEVEMENT_PROGRESS)},
    "xp_gained": {1: 1},
    "attack_group": {1: 2},                            # {monster group actor}
    "fight_joined": {3: 1, 4: 4, 6: 7},                # {our id, monster group, fight id}
    "fight_started": {},                               # placement over (after our ready, 145.8 s)
    "fight_ended": {4: (4, FIGHT_RESULT)},             # results, one block per fighter (153.4 s)
}
