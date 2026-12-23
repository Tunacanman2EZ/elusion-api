# Guide: items and economy

Covers trades, loot, gold, the store, quality rolls, gear bonuses, levels, larder and smith.
Search this file for a heading; do not read it whole.

<!-- The sections below are moved word for word from CLAUDE.md (API, 23 Dec 2026). -->

## Trades

The money of a trade - tax, burn, the supply invariant - is `test_economy.py`.
Everything around it is `test_trades.py`, and each rule below was a defect
found by driving a trade between two real accounts:

- **An offer goes to the character the other player is PLAYING.** The client
  names its slot on the broadcast poll (`stamp_presence(db, slot)` fills
  `sessions.playing_slot`); `PLAYING_SLOT_SQL` is the rule - a fresh session's
  said slot with a save behind it, else the most recent save - and
  `_playing_slot()` runs it. One SQL expression because `/api/players/nearby`
  needs the same answer for twenty accounts inside one query. `to_slot` used to
  default to 0, so a typed name reached the other player's first character.
- **Only to somebody online.** An unanswerable trade blocks both players for
  `TRADE_EXPIRY_SECONDS`.
- **Accept names the revision it saw.** `trades.revision` moves on every real
  change (trade/data.py `touch()`); `trade_confirm` requires it and conditions the UPDATE
  on it - a compare-and-set, not a read-then-write. An identical update is not
  a change and un-accepts nobody.
- **Both bags are flagged when a trade runs** (`saves.resync_trade`, in the
  trade's transaction). Whoever accepted FIRST is not the one whose request ran
  it; their client was told nothing and its next whole-bag
  `PUT /api/character/inventory` deleted what they received. While a flag is up
  that PUT is refused with 409 and the bag the server holds; the trade poll and
  the broadcast poll deliver the same thing (`_take_resync`, cleared on
  delivery). The requester is flagged too, in case their response was lost.
- **Items leave the bag before the hotbar keys** (`keys_last=True`).
- **History** is `GET /api/trade/history`, worded from the caller's side
  (trade/data.py `record()`). Finished trades are kept for good - they are what a
  moderator reads when somebody says they were scammed; cancelled ones are
  pruned after `TRADE_CANCELLED_KEPT_SECONDS`, on the offer route, through the
  partial index `idx_trades_cancelled`. **Partial on purpose:** a plain
  `(state, updated_at)` index was picked by the planner for "find my open
  trade" and turned the most-polled read into a scan of every open trade.
- **Same-second ties break on rowid** in trade/data.py's `find_page()`.

- **Staff read an account's trades** at `GET /api/staff/trades` - every state,
  worded from that account's side, a tally by state, under reach
  (`_moderation_target`: out of reach is the same 404 as no such account).
  Paged by the pair `(updated_at, rowid)` through trade/data.py `find_page()`,
  one bounded index read per (side, state); `find_recent()` is its first page.
  app.py still calls the two `_trade_find_page` and `_trade_find_recent`.

**Which character an account is playing** is one rule, `PLAYING_SLOT_SQL`,
and every surface asks it: the trade offer, `/api/players/nearby`, the online
list (and the caller's own "here"), the guild roster, the staff account view's
`playing` flag and a staff teleport's default area. `test_playing.py` holds
the surfaces and scans app.py for any new "saved last" pick.

**Guild chat** has been live since guilds: chat/'s write check and `read_chat`
gate it on membership, and a line carries its guild in `target_id`. The one
sentence for "no guild", reading or writing, is `GUILD_CHAT_NO_GUILD`. The
client refused the tab locally until it was reported; see the game's CLAUDE.md.

## Trade gates: the owner's switch and the 48-hour hold

E3_SCOPE.md, option B, built 6 Oct. The kill is still the game's word (E-3),
so a cheated kill mints real loot; a trade is the only road from one account
to another, so the gates are on it. `test_tradegates.py`.

- **The switch** is `TRADE_KEY` in `server_settings`, beside maintenance and
  PvP: `POST /api/server/trade` (owner, 404 to everyone else, `{"on": bool}`),
  announced, logged as `trade`, and on `/api/status` as `"trade"`. No row
  reads ON (trading came first); an unreadable row reads OFF.
- **Off refuses only `POST /api/trade/offer`**, with 503 - the door is shut,
  nothing is wrong with the caller, the reading `maintenance_refusal()` made.
  The owner, 6 Oct: "allow trade to finish". An open trade may still be
  changed, accepted, executed or cancelled, and dies after
  `TRADE_EXPIRY_SECONDS` untouched, so off is never a half-done trade. The
  answer says how many are still open.
- **The hold**: a mythic-tier piece or a Perfect roll (`trade_held_kind()`)
  taken from a loot bag or bought from the shop gets a `trade_holds` row per
  piece for `TRADE_HOLD_SECONDS` (48 h) - `place_trade_hold()`, called by
  `/api/loot/take` and `/api/shop/buy`. Not by staff grants or trades. A held
  piece is refused by `/api/trade/update` and again at execution
  (trade/data.py `hold_refusal()`, the same sentence both times, saying when).
- **Counted per account and id, not per cell**: free = owned in every
  character's bag and the bank, less live holds. A piece walked to an alt
  through the bank is still held; an older copy of the same id may go. Two
  pieces with one id are one piece.
- **Placing a hold prunes the account's own finished ones**, never anybody
  else's - so `test_ownership.py` needs no allowlist entry for it.

## Loot: the tier first, then the item

`gamedata.roll_loot_tier()` picks which tier a filled bag slot lands on from
the enemy's `tier_odds` (top first: the enemy's own tier, one below, two
below), and `pick_loot_item()` then picks evenly inside that tier, stepping
DOWN to the nearest tier that has something. It used to be one weight per
item, `2^(max_tier - tier)`, which let the catalogue set the odds: eleven iron
pieces outvoted everything and 58% of a boss bag was iron.

- **Every gear piece can drop.** The amethyst and ember weapons and armour
  were finished items marked not droppable and not sold, so the best reachable
  gear was cobalt. `max_loot_tier` is what keeps them rare: nothing drops above
  it. Fishing rods, cooked fish and pets keep their own `droppable = false`.
- **A boss bag is one piece of gear and sometimes a potion**
  (`slots_are_gear`, `bonus_potion_chance`), at its tier or one below.
  `tier_up_chance` rolls one ABOVE the enemy's tier, for elites.
- **Rarest first.** `rarest_first()` orders a bag pet, items, coins, and
  `LOOT_BAG_CAPACITY` is nine. It was six with the coins first and the pet
  appended last, and a drop's gold is up to four coin entries - so on the old
  rules 76% of boss bags ran past six and 573 of 616 boss pet wins were cut by
  `_create_loot_bag()` without a word. A cut now costs the smallest coin.

**Legendary is rare, and `tier_odds` may hold zeros for it.** Dark normals put
ember on 3% of slots (about one an hour); the fire boss and the Crowned roll
`[0, 0.25, 0.75]` from tier 6 (legendary 1 in 4); the other bosses have a zero
on every ember share. A zero keeps `max_loot_tier` - which also sets gold and
pet odds - unchanged. `test_rewards.py` measures the rates with the real roll.

`test_loot.py` holds the odds, the unlock, the boss bag and the order;
`test_api.py` holds that a boss bag with a pet never loses the pet or its gear
to the cell limit.

**Tier 6 is mythic, and it is a roll of its own.** Day 2 filled it with three
weapons that bring their own attack - the Meteorite (mage), the Double Axe
(warrior) and Dynamite (tank), level 22. No `tier_odds` reaches tier 6 (every
boss whose `max_loot_tier` is 6 has a zero first). Instead every enemy row
carries `mythic_odds`, "one in N", which the game works out
(`EnemyData.mythic_odds()`: a table by tier, bosses apart, and an override) and
exports. The owner's call: regular mobs and bosses both drop them, "mixed
rarity but it should be super rewarding getting 1".

- **`gamedata.roll_mythic(enemy, class_id)`** runs at every kill, beside the
  bag. A win is the killer's own class's piece (`mythic_pool()`). A class with
  no mythic of its own, the healer for now, gets any of them.
- **A win makes a bag** even when the bag roll said no, as a pet does, and
  `rarest_first()` ranks it with the pet, so the cell limit never cuts it.
- **The kill answers `mythic`**, and posts a broadcast of kind `"mythic"`
  (`MYTHIC_BROADCAST_KIND`, `by` = the finder), in the same commit as the bag.
  The game draws it as a red banner for everyone online. The owner's
  announcement route takes only `system` and `shout`, so nobody can type one.
- **The rates**: the Crowned 1 in 150 (about 8 hours of farming it), the
  other bosses 300 to 600, then 20,000 for the dark band down to 500,000 for
  light and wind, with small slimes a quarter of their band's ticket.
  `test_loot.py` holds the order, the rates and the roll; `test_equipment.py`
  holds the kill, the bag, the take and the notice, plus the class and level
  gates. The weapons' damage follows the ladder with the Double Axe as the
  tier's sword - since game 0.11.9 a sword of 140, 1.4 times ember's 100 (the
  owner: "pretty weak for a super rare drop"), and 15% damage on each, so a
  mythic is clearly past a Perfect ember piece. `test_equipment.py` still
  holds the Meteorite (53) and Dynamite (23) to the axe's share.
- **The kill is still the client's word** (SECURITY_NOTES E-3). The ceiling
  bounds how many kills a modified client can claim, so it bounds its mythic
  rolls too, but it does not stop them.

## Gold per kill: straight to the purse (game 0.191.0)

Lord, a player, 9 Dec: "Since we have gold as a common currency we should get
gold per kill ... It feels like a chore to pick it up everytime", and the
owner's yes. A kill's gold no longer comes as coins in a bag.
- **`gamedata.roll_kill_rewards(..., gold_alone=True)`** - keyword only, so
  the minigames' `__defaults__[-2:] == (1, True)` check still holds - rolls
  the kill's gold on its own (`roll_kill_gold()`) and returns it as `"gold"`;
  the bag (`build_bag_contents(enemy, with_gold=False)`) holds only items,
  materials, a pet and a mythic. Without it the roll is exactly as before
  (the Endless chest, the pacing tests and every other caller).
- **The same gold as before, on average.** A bag dropped `chance` of the time
  and held `roll_bag_gold()`'s heap; a kill now pays that heap times `chance`,
  at least 1, on every kill. The jackpot dice still roll, and a hit pays the
  whole jackpot heap only `chance` of the time - as rare as before. 200,000
  kills each: bushmage 62.00 vs 63.75, darkslime 407.8 vs 413.7, boss 3519 vs
  3524 - kills are a hair richer (the gate's share of the jackpots).
- **Far fewer bags.** A bag now drops only when it holds something: bushmage
  30.6% of kills -> 9.6%, darkslime 30.3% -> 9.2%; a boss still always drops.
- **The mint: `/api/combat/kill`** credits it through `gold_delta(db,
  user_id, slot, gold, "loot", "kill <enemy>")` after `record_kill`, in the
  kill's own commit, and answers `"gold"` and `"purse"` (the purse it left,
  or null when there was no gold). `kill.register` takes `gold_delta` now.
  Reason `"loot"`, so events/data.py's `EARNED_REASONS` count it as earned
  gold and the gold-flow report puts it with bag coins. It is the second loot
  mint site; loot/routes.py's take (coins still in old bags, a GM's gift) is
  the first, and both go through `gold_delta()`.
- Tests: test_loot.py (never coins in a gold-alone bag; within 6% of the
  bags' gold, seeded), test_economy.py (a kill's mint keeps the invariant,
  its ledger row, its "purse"; the bag take's mint on a planted coin bag),
  test_packages.py (the bare app's kill pays 12 into the purse through the
  ledger), test_concurrency.py CC-2 (counts its own bag's ledger row only).
  The spies in test_events, test_world and test_larder pass `gold_alone`
  through.
- **Deploy this first.** A 0.191.0 game against an older server gets coins in
  its bags, as before. An older game against this server gets its gold in the
  purse with no "+gold" shown, and the purse on screen catches up at its next
  load. Nothing is lost: a save's `gold` is ignored (saves/routes.py), so an
  older game's stale figure cannot write over it.

## The store sells iron to amethyst

Decided by the owner on day 1: the general store stocks every weapon and armour
piece from iron to amethyst (tiers 1-4) at its value, so a player farming one
band saves for the next band's set, and the fishing worm and the iron to
amethyst rods, without which only the iron rod could be had and worms came one
at a time from loot. Ember, armour or rod, is still found, never bought. The
stock list is the game's `generalstore.tres`, read here through gamedata.json,
so a stock change is a re-export, a copy and a restart, with no code change.

- **Anyone may buy any piece.** `/api/shop/buy` has no level gate on purpose;
  the equip routes refuse a piece until the character reaches its
  `required_level`.
- **The pace is measured, not assumed.** `test_pacing.py`, "THE STORE SELLS
  IRON TO AMETHYST", rolls kills through the real `roll_kill_rewards()` with a
  seeded generator swapped in for `_rng`, and holds each next set at 2.5 to
  4.5 hours of the previous band's gold (about 3 to 4 today; 5 to 9 until
  game 0.118.0 doubled the gold - "A quicker game" below). It also holds the
  shelf against the catalogue: every tier 1-4 piece on it, nothing of tier 5.
- **The 5 Oct price pass** (the owner: a few lucky kills or a good fishing
  trip made the old prices trivial): every weapon, armour piece, amulet and
  rod doubled, every potion quadrupled, worms, fish, gold and pets left alone.
  Sets were 2 to 6 hours. Potions were a quarter of what a cooked fish of the
  same tier costs per point healed; now they match, within a fifth, at every
  tier, and `test_pacing.py` holds that too. Gold drops do not read item
  values (`GOLD_TIER_RATIO` in the game), so a price change is a pure sink
  change. It also moves the trade tax, which is 5% of `value`.
- **The shop buys** (5 Oct). `POST /api/shop/sell` takes one carried cell
  and the item the game saw in it (ONE CELL AT A TIME), prices it with
  `gamedata.shop_sell_price()` - `value` times the shop's `sell_multiplier`
  (0.05), rounded down, never at or above what the same shop charges - and
  MINTS the gold through `gold_delta()` under `shop_sell`. Money, pets and
  quest items are refused (`SELLABLE_TYPES`). `GET /api/shop/<id>` lists
  `sell_prices` from the same function. The rate is measured, not guessed:
  `test_pacing.py` holds an hour's drops sold at a tenth to the whole of the
  hour's coin, and the next set four to nine hours away even selling
  everything. **Selling turns an item grant into gold**, which is one reason
  `/api/staff/grant` is owner-only (since 6 Oct 2026; it was mod and up, and a
  mod could give themselves potions and sell them, or a Perfect mythic and
  trade it on). The whole-bag and whole-bank writes went with it - see "The
  owner is the only item source" below.
- **Tests read prices from the catalogue.** `test_economy.py` and
  `test_equipment.py` had a potion's 50 typed in, and the price pass turned
  seven checks red that were about the ledger and the tooltip, not the price.
- **The mythic weapons are free (game 0.69.0).** The owner: "add mythic
  weapons to the shop marked as free so new players can use free"; asked how,
  "Real ones, free, any level". The shop's `free` list (the game's
  `ShopData.free`, exported) is the Meteorite, the Double Axe and Dynamite, and
  all three are worn from level 1 now (`required_level` was 22).
  - `shop_price()` is 0 for them; everything else keeps its floor of 1.
  - `/api/shop/buy` hands one over with no gold moved, no ledger row (a zero
    is not a ledger event) and no trade hold, ONE EACH per character:
    `shop/data.py where_held()` counts its bag, what it wears and its
    account's bank, and the refusal says where the first one is. Quantity 1
    only. The write lock every write route takes keeps two claims at once
    from both reading "none".
  - **The plain piece, never rolled.** A drop always rolls
    (`meteorite~d104p96`), so the plain id is the free one:
    `gamedata.is_free()`. `shop_sell_price()` refuses it and `shop_sell` says
    why; `trade/data.py hold_refusal()` refuses it at the offer and again at
    the crossing. A rolled drop sells and trades as it always did, and is
    capped by what the shop would charge in gold for the base
    (`vendor_pays()`, which the catalogue answer's `sell_prices` uses).
    Throwing the free one away and taking another re-rolls nothing. An owner
    grant of the plain id ("plain") is the free piece too.
  - `GET /api/shop/<id>` lists the free rows first, `"free": true` at price 0,
    and names the plain free ids in `free_ids`, which the game's Sell list
    leaves out.
  - Lost on a full death like any worn gear; the shop gives another. The
    healer has no mythic yet, so there is none for it.
  - `test_economy.py`, "the free mythics".

## Quality rolls: the roll is in the id

The owner, 5 Oct: "random stats on all items because it gives loot a better
value if a rare max roll". A dropped piece of gear rolls every stat it has
above zero - damage, armour, max health, max mana, the damage bonus - each on
its own, `QUALITY_LOW` to `QUALITY_HIGH` (85-115) percent of the catalogue
number, from a triangle peaked at 100. One drop in `QUALITY_PERFECT_ODDS` (100)
is Perfect, every stat at `QUALITY_PERFECT` (120). Gear bought from the shop
rolls the same way, at the till. QUALITY ROLLS in gamedata.py; the numbers and the
letters come from the game through gamedata.json.

- **The roll is part of the item id**: `jadechest~a104h96`. That is the whole
  design, and the reason is everything that did not change: carry, bank, loot
  bag entries, the equipment map, trade rows and staff whole writes all hold
  an id, and every route that moves one checks "the item the game saw in that
  cell" - so a rolled piece moves by the paths that exist, and those checks
  cover the roll. No migration: a piece from before is a plain id, 100%.
- **`gamedata.item_row(id)` is the one way to ask what an id is.** A rolled id
  is not a key of `ITEMS`, and `ITEMS.get("ironsword~d107")` is None - an item
  nobody has heard of: `_stack_limit()` gave it 9,999, a trade offer said "No
  such item", `equip_slot_for()` gave it no slot. Every lookup by id in
  gamedata.py and app.py goes through `item_row()` / `has_item()` now, which
  hand back the base row with the rolled stats scaled, `base_id`, `rolls` and
  `perfect`, and "Perfect " on a Perfect name. Iterating `ITEMS` (the shelf,
  the loot pool) is still right. **`test_quality.py` Q-7 scans app.py and
  gamedata.py for an `ITEMS` lookup by id** and fails on a new one.
- **`split_variant()` is strict**: every stat the piece has, once, in
  `QUALITY_FIELDS` order, 85-115 each or 120 all. One roll has one spelling,
  or two spellings of it would be two items to every cell check.
- **`scale_stat()` is integer arithmetic, halves up** - `ItemRegistry` does
  the same sum in GDScript, and `gear_bonuses()` derives max health from it.
  Both suites hold one table of pairs.
- **A roll changes what a piece does, not its price.** `value` is the
  catalogue's, so `shop_sell_price()` pays a roll its base piece's price
  (capped by what the shelf charges for the base - the shelf never holds a
  roll) and the trade tax is 5% of the same number.
- **Where a roll is made**: `build_bag_contents()` for every gear slot,
  `roll_kill_rewards()` for the mythic, and `/api/shop/buy` for every piece it
  sells (`roll_quality()`, which reads `_rng` when called, so a test's seeded
  generator reaches it).
- **The shop rolls at the till.** The owner, 5 Oct: "item stats say ? and
  are revealed upon buying in shop only". The shelf lists the catalogue id
  and its price (a roll cannot be bought by name: `shop_price()` has none),
  and the purchase hands over `roll_quality()` of it at that price, whatever
  it rolls - so an average purchase is the catalogue piece, as it was, and a
  Perfect is a hundred purchases on average. The answer's `item_id` is the
  roll, `stock_id` the shelf's id, and the ledger line names the roll.
  `/api/staff/grant` takes `"quality": "plain" | "roll" | "perfect"` ("store",
  which the first build-3 game sends, is read as plain), and
  refuses an id that looks like a roll and is not one (an unknown plain id is
  still stored as typed - ids are not whitelisted).
- **The broadcast names the piece, not the id**: `mythic_find_text()` reads
  `item_row()`, so a Perfect find says "found the Perfect Meteorite".
- **`CURRENT_CLIENT_BUILD` is 6** (game 0.44.0): a build-2 game reads a
  rolled id as its error item, a build-3 game a resisting one (below), a
  build-4 game - anything from 0.11 to 0.40 - draws nobody's aim or health and,
  in a browser left on an old upload, swings every keyboard attack at the
  screen's corner (Gary's "only attack left" in Chrome), and a build-5 game
  sends no install id, so its logins are not bound (TOKEN LIFECYCLE, below).
  Raise the minimum to 6 once 0.44.0 is on the site: that binds every login,
  ends every unbound one, and asks staff for the password again.
- **One spelling means ASCII and the very end.** `_VARIANT_PART` and
  `_VARIANT_SUFFIX` said `\d` and `$` until 7 Oct: Python's `\d` is every
  Unicode digit and `$` matches before a final newline, so
  `"ironsword~d\u0661\u0660\u0667"` and `"ironsword~d107\n"` were the 107 roll
  too - three ids for one piece, two of them the error item in the game. It
  is `[0-9]` and `fullmatch` now; the MALFORMED list holds both.

**Armour resists an element** (0.11.0, ELEMENT RESISTANCE in gamedata.py). The
owner, 7 Oct: "add resistance to armor with a ? random roll also in the shop".
Every piece of ARMOR worn in a slot (helm to amulet; never a weapon) rolls one
of `RESIST_ELEMENTS` (the game's `Element.Type` 1-7, the seven lands) and a
percent from its tier's row of `RESIST_RANGES`, evenly - the top of it on a
Perfect - as the LAST part of the roll: `jadechest~a104h96r605` is fire, 5%.

- **`_parse_variant()` is the parser** (base, rolls, resist); `split_variant()`
  wraps it and stays a pair, `item_row()` adds `resist_element` and
  `resist_percent` (0 and 0 for none). A resistance on a weapon, outside the
  range, not two digits of percent, not last, twice, or below the top on a
  Perfect is a malformed roll; one missing is a piece from before and fine.
- **`roll_quality()` appends it** (`_resist_part()`), so a drop, the till and
  the owner's `"roll"` grant all carry one. `perfect_id()` alone stays one
  answer per piece, for tests; `perfect_id(id, resist=True)` is what a Perfect
  drop and the owner's `"perfect"` grant hand over.
- **Nothing else here reads it.** What it does - matching pieces added up to
  `RESIST_CAP`, taken off a hit of that element - is the game's
  `Player.damage_taken()`, on damage this server never sees. It changes no
  price, maximum, bound or trade rule.

`test_quality.py`, Q-8 for the resistance. test_loot, test_rewards and
test_equipment read dropped ids through `item_row()` / `base_id()` for the
same reason the app does.

## Gear bonuses: a character's maximum includes what it wears

Amulets add max health (`bonus_max_hp`), max mana (`bonus_max_mana`) or a
damage percent (`bonus_damage_percent`, applied by the client). The first two
are the server's business because `max_hp` and `max_mana` are server-derived
and the status route clamps hp to them.

- `gamedata.gear_bonuses(equipment)` sums the three fields over what is worn,
  counting a piece **only in the slot it is worn in** and flooring negatives.
  `max_stats_for(class_id, level, equipment)` adds hp and mana to the curve.
- **app.py derives maxima only through `_derived_stats(row)`**, which reads the
  row's own `equipment` with `row["equipment"]` - a SELECT that forgot the
  column fails loudly rather than deriving a bare maximum. Save, status, kill,
  revive, respawn and both equip routes use it (equipment/ is handed it as
  `derived_stats`); `test_gearbonus.py` fails if `max_stats_for(` is called
  anywhere else - app.py or a package, as `gamedata.` or `catalogue.`.
- **The equip routes move the maxima in the same transaction**
  (equipment/'s `apply_worn_maxima()`) and bring hp/mana DOWN to them, never up. Taking off a
  Vitality amulet at full health leaves you at the lower full. The response
  carries `stats` so the client can see it agrees. The save route clamps the
  same way when it rewrites the maxima.
- The healing reconciler still applies: raising the ceiling does not grant the
  health in it, regeneration does, at the rate the new maximum allows.
- **It is not only amulets.** Every gear piece from jade up carries a bonus now
  (plate health, cloth mana, weapons damage, plain rings and amulets all
  three), so a full ember warrior is +150 max health on the server too.
  `test_rewards.py` holds the sums.

## Levels: the curve is derived, never read back

The curve is 1,250 x 1.22 (about four and a half hours to level 22; it was
1.27 and eight hours until game 0.118.0) and comes from gamedata.json's
`xp_base` / `xp_growth`.

- **`apply_xp()` derives the requirement from the level** (`need(level)`) and
  ignores the stored `xp_to_next`. A row still holding the table's DEFAULT 100
  would otherwise give a new character a first level twelve times too cheap.
  Skills pass their own curve with `need=`; before that argument existed, a
  skill grant crossing two levels priced the second on the character curve.
- A new character is written `xp_to_next = xp_needed_for_level(1)`, and
  `_migrate_xp_to_next_from_curve()` rewrites every row's display copy on boot
  (idempotent, skipped if gamedata.json did not load, never touches xp).
- **A boss is `slots_are_gear`, not "1,000+ health".** killwatch used health,
  and a normal dark bush mage now has 1,555; `killwatch.is_boss()` falls back
  to health only for a catalogue without the field.
- **A small slime's kill ceiling is eight per placed large** (the exporter's
  `placed_count`), plus the smalls a map places itself (game 0.94.2: the
  Field's Splitters pack is a large and two smalls). The large grants
  nothing and a kill claim for it is 400. test_pacing.py counts the placed
  smalls from the areas' spawns.
- **`placed_count` is every scene added together.** Day 2 the game gained a
  second field, the Big Field, and most ceilings rose about fivefold (one
  light sprite in the world became five). A player is only ever in one area,
  so this loosens the ceiling and never refuses an honest kill. Copy the new
  gamedata.json across whenever a scene gains enemies, or the server judges
  that scene's kills against the old, lower ceiling. A test that needs a
  breach works it out from the file: `test_killwatch.py` said "15 kills, the
  ceiling is 11" and went quiet the day the ceiling became 55.

`test_pacing.py` holds all of it, including the hours to each level.

## Attack XP: banked at the kill, with the class specialty

Attack trains only at `/api/combat/kill`. `proficient_amount(class_id, skill,
raw)` is the one rule for `SKILL_PROFICIENCY` - the kill and `/api/skill/train`
both call it - so a warrior banks 1.5x the enemy's `attack_xp_reward`. It used to
be applied only by the train route, which never handles attack, and the client
showed the 1.5 (plus per-hit attack XP of its own) that the server never banked.

The kill answer carries `attack_xp_gained` (what was banked), `attack_level`,
`attack_xp` and `attack_xp_to_next`; the client copies those onto its bar rather
than adding up its own. `kill_reports.attack_xp` records what was paid.
`test_attackxp.py`.

## The larder, the smith and the crown's ledger (game 0.74.0)

The owner, 22 Oct: materials and cooking from the Clockwork pack, "Cooking + a
smith", "recipes people can make with the food", and all five economy ideas,
"max power". Built by five agents against one written contract and merged.
Four new packages and changes to five old ones:

| package | routes | table(s) | ledger reason |
|---|---|---|---|
| `larder/` | `POST /api/cooking/recipe`, `GET /api/cooking/recipes` | - | - |
| `consuming/` (meals) | the existing consume route answers `food_buff` | `food_buffs` (one per character) | - |
| `smith/` | `GET /api/smith/status`, `POST /api/smith/quote`, `/temper`, `/certify` | `smith_ranks` | `smith_temper`, `royal_certification` |
| `kingdom/` (patronage) | `POST /api/kingdom/donate`; titles on the board | - (the ledger) | `donation` |
| `economyrules/` | `GET /api/economy/rules`, `GET`/`PUT /api/owner/economy/rules` | `economy_rules`, `economy_rule_changes` | - |
| `economywatch/` | `GET /api/owner/economy/flow`, `GET`/`POST /api/owner/economy/canary` | - (reads the ledgers) | - |

- **Material drops** are `gamedata.roll_kill_rewards()`'s: each enemy's
  `material_drops` rolled independently at `chance * material_drop_scale`. A
  kill whose bag roll said no makes a bag of materials ALONE - no gold, ever
  (a material must never be a reason for more gold). Boss bags with materials
  could push coins past the nine cells, so `fold_coins()` merges the two
  smallest coin stacks into one of the same value - only when a bag has
  materials, so every other bag is byte-for-byte as before.
- **Recipes** take every ingredient from the whole carry (bag cells first, then
  the hotbar keys - never the bank), roll the fish's burn on the recipe's level
  and mastery, and pay `recipe.xp` cooking XP. A burnt meal takes the
  ingredients anyway.
- **Meals** record the buff in `food_buffs` the moment the server takes the
  meal; one at a time, a potion leaves it running. The presence ticket carries
  it (players/), so the books bound a Might fighter by the higher hit; the
  aura's heal grant is sized on Vigour health (presence.py `_vigour_of()`); and
  `_derived_stats()` adds Vigour and Wisdom to the maxima while the meal lasts
  - without that, found at the merge, the status route cut a fed character back
  to the bare ceiling on every save. Only a row that says whose it is (user_id,
  slot) can carry a meal; anything else derives as before.
- **Bait**: the catch uses the best bait carried (most `bait_rolls`, ties to the
  first id), rolls the catch that many times and keeps the highest tier.
- **Tempering** rewrites the quality letters in the item id
  (`jadechest~a104h96r605` -> `~a107h99r605`): every rolled stat +temper_step
  to temper_cap, the resistance untouched, Perfect and fully tempered refused.
  The piece keeps its trade hold under the new id (`trade/data.py
  move_hold()`), so a fresh mythic cannot escape its 48-hour hold through the
  anvil. Gold = value x temper_gold_rate x temper_gold_scale, at least one coin.
- **Certification** is the next rank only, per character; a deleted character
  takes its ranks and its meal with it (`saves/data.py drop()`).
- **Patronage** counts an ACCOUNT's lifetime `donation` rows for the title.
- **Economy rules**: `economyrules.value(db, key)` is the one reader - the
  owner's row or the default, cached per database for a few seconds and cleared
  on a change. With no rows every number is exactly what it was. The shop's
  buy and sell prices and the trade tax read it; the larder and the smith read
  `material_drop_scale`, `temper_gold_scale`, `certification_gold_scale`. A
  change asks for the password again (owner only), is bounded, and is logged in
  `economy_rule_changes` and the staff log. The trade tax floor cannot go below
  1: at 0 small trades go untaxed, which the exporter already refuses.
- **The gold flow** groups gold_ledger (and lusion_ledger) per UTC day and
  reason; `idx_gold_ledger_at` and `idx_lusion_ledger_at` keep it bounded.
- **The canary runs hourly on the server.** `update_server.sh` installs
  `/etc/cron.d/elusion-canary` (idempotent; also `--install-canary-cron` on its
  own). Root only opens the root-only settings file and hands it over on
  standard input; `runuser` drops to the service user before Python starts, so
  no setting is ever on a command line. `canary.py --status-file` writes the
  result atomically and the database stays read-only. On a failure it mails the
  owner's confirmed recovery address (co-owners while their switch is on) via
  `mailer.py` - `send_mail()` moved there so the canary can mail without
  importing app.py, which writes the database on import - when the books first
  break, when what is broken changes, and once a day while they stay broken.
  The first server update that brings this runs the OLD update script, so the
  cron arrives on the update after, or at once with `--install-canary-cron`.

Tests: `test_larder.py`, `test_smith.py`, `test_patronage.py`,
`test_economyrules.py`, `test_goldflow.py`, `test_canary.py`, and the bare-app
runs of the new packages in `test_packages.py`. Every new check was watched
failing with its fault put back.

## A quicker game: regen, the curve, gold (game 0.118.0)

The owner, 4 Nov: "we need to speed up the game even more look into what we
can advance", then "they all sound good to me lets do it". Three numbers in
gamedata.json, no code here:

- **Regeneration twice as fast**: `regen_percent_per_second` 0.0167 ->
  0.0333 (an empty bar in about 30 s, not 60) and `regen_minimum_per_second`
  1 -> 2. `_reconcile_heals()` allows what these say, so **this file must be
  live before a 0.118.0 game plays**, or every honest heal past the old rate
  is clamped and logged as unexplained. The game's suite now holds all three
  regen numbers in gamedata.json to its own (they had no check).
- **A gentler curve**: `xp_growth` 1.27 -> 1.22. `apply_xp()` derives each
  level's need from the level, so no row changes: a character just needs
  less for its next level, and one already past it levels on its next kill.
- **Twice the gold**: `gold_base_unit` 1 -> 2, every tier with it. Prices
  are unchanged, so each band is about half as long and its next set about
  half as many hours of it (`test_pacing.py`, 2.5 to 4.5) - the same gear at
  the same level as after the 5 Oct price pass.

The game's gamedata.json also carries the Descent's area (no spawns), which
this copy had missed since game 0.112.0.

## A mythic's sentence names a boss as one (7 Nov, game 0.134.3)

The owner's first mythic read "Tunacan found the Double Axe on Ice The Crowned
Beholder!": a boss's catalogue name ("Ice The Crowned Beholder") dropped into
the sentence as it is. kill/services.py `boss_in_a_sentence()` moves the "The"
to the front, lower case ("the Ice Crowned Beholder", "the Crowned Beholder");
a name with no "The" is left alone. And the sentence says "from", not "on":
"Tunacan found the Double Axe from the Ice Crowned Beholder!", "... from a Dark
Sprite!". test_packages.py ("a boss in the sentence"), test_quality.py,
test_equipment.py.

