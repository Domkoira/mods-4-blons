# BLONS — a ROUNDS-style 2D duel for Roblox

A Roblox recreation of the core loop of [ROUNDS](https://store.steampowered.com/app/1557740/ROUNDS/):

- **2D 1v1** — characters are locked to a flat plane with a side-view camera that frames both fighters.
- **Lose a round, gain an upgrade** — the loser of every round picks 1 of 3 random cards from **40 upgrades** (buckshot, bouncy bullets, homing, vampirism, explosive rounds, double jump, thorns, second wind…). Cards stack, so builds snowball.
- **First to 3 round wins** takes the match, then a fresh match starts.
- **5 maps** (Highlands, The Pit, Ziggurat, Skyline, Canyon) rotating every round.
- **Block** — a shield burst on a cooldown that deletes nearby bullets and makes you briefly invulnerable.
- **Solo-friendly** — with only one player in the server you fight a **Practice Bot**; when a second player joins, the bot match ends and the humans duel. With 3+ players, the two who have waited longest fight and everyone else spectates.

## Play it / publish it (no installs)

1. Open **`BLONS-Rounds.rbxlx`** in Roblox Studio (double-click it, or File → Open from File).
2. Press **Play** — you'll be matched against the Practice Bot straight away.
   For a real 1v1 test: *Test → Clients and Servers → 2 Players → Start*.
3. To put it on Roblox: **File → Publish to Roblox**, name it, and set it Public in the game's settings on the Creator Dashboard. Anyone who joins can then play; the first two players duel.

Everything (all scripts, settings) is already inside the `.rbxlx` file — nothing to copy, paste or sync.

## Controls

| Input | Action |
| --- | --- |
| A / D | Move |
| W / Space | Jump (extra jumps with Rocket Boots) |
| Mouse | Aim |
| Left click (hold) | Shoot |
| F or Right click | Block |
| Touch | Stick to move, jump button, tap/hold anywhere to aim & shoot, on-screen BLOCK button |

## Repo layout (for editing the game)

```
BLONS-Rounds.rbxlx        The ready-to-open place file (built from src/)
default.project.json      Rojo project used to build that file
src/shared/               ReplicatedStorage.Shared: Config, Upgrades (40 cards), Maps (5 arenas)
src/server/               ServerScriptService.Server: Main (match director), Bot, MapBuilder, PlayerStats, Projectiles
src/client/               StarterPlayerScripts: Main (input, camera, HUD, card picker)
```

You can also edit scripts directly inside Studio after opening the `.rbxlx`. If you'd rather edit the files in `src/` with an external editor, install [Rojo](https://rojo.space/) and run `rojo build -o BLONS-Rounds.rbxlx` to regenerate the place file (this is optional and only for development).

## Tweaking

- Add or change cards in `Upgrades.lua` — each is one table with a name, description and an `apply` function over the stat sheet defined in `Config.lua`.
- Change match length, reload/ammo defaults, block timings, gravity, etc. in `Config.lua`.
- Add arenas in `Maps.lua` as lists of `{centerX, centerY, width, height}` platforms.

All combat is server-authoritative: clients only send aim points and button presses; the server owns cooldowns, ammo, bullets, damage and blocking.
