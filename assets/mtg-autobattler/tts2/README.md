# MTG Auto Battler — TTS 2.0 assets and authoring guide

Save: **MTG Auto Battler (t66 - TTS 2.0)** (`TS_Save_1158_t66_tts2.json`), forked from t66. The t66 save is unchanged.

All of this folder is new. Nothing that already existed in `mtg-table-data` was overwritten.

## What is here

| Path | What it is |
|---|---|
| `glb/fx_all.glb` | All 17 combat effects in one glTF 2.0 binary, with 17 animations named `fx_<event>` and 136 unlit materials. This is the file to import. |
| `glb/fx_<event>.glb` | The same effects, one per file. Use these if one multi-animation GLB will not import. |
| `textures/arena_<texture>__<material>.png` | Arena particle textures with the ParticleUber material baked in: mask, mult, polar and premultiply, as straight alpha. `_sheetNxM` files are flipbook sheets. |
| `fx_manifest.json` | For each event: the Arena bundle and prefab, the particle-system parameters, textures, duration, the Arena→TTS scale and sha256. |
| `fx_preview_contact_sheet.png` | Headless renders of every effect at mid-life. |

Every GLB passes the Khronos glTF-Validator with 0 errors and 0 warnings.

## Arena VFX per event

These are read from the local MTG Arena install, read-only (`MTGA_Data/Downloads`).

| Event | Arena bundle | Arena prefab | Length | Particles | GLB |
|---|---|---|---|---|---|
| attack | `Bucket_Combat.VFXSustain_0` | `ps_atk_trail` | 2.00 s | 7 | 45 KB |
| block | `Bucket_Card.BlockerIcon_0` | `CombatIcon_BlockerFrame` | 2.00 s | 54 | 219 KB |
| hit | `Bucket_Combat.VFXHit_0` | `VFX_CollisionCombat_LowDamage` | 1.20 s | 17 | 567 KB |
| hit_player | `Bucket_LifeChange.LifeLossVfx_0` | `vfx_life_down` | 1.29 s | 87 | 555 KB |
| deathtouch | `Bucket_Card.DeathVFX_0` | `vfx_IKO_ExtinctionEvent_CreatureDeath` | 2.00 s | 114 | 291 KB |
| lifelink | `Bucket_LifeChange.LifeGainVfx_0` | `vfx_m20_ajaniSP_ability1_lifegain_sm` | 1.70 s | 39 | 329 KB |
| lifegain | `Bucket_LifeChange.LifeGainVfx_0` | `vfx_life_up` | 1.68 s | 87 | 585 KB |
| bolt | `Bucket_Resolution.Projectile_0` | `vfx_lightning_projectile_red` | 1.43 s | 105 | 266 KB |
| zap | `Bucket_Resolution.Projectile_0` | `vfx_shock_Hit` | 2.00 s | 64 | 174 KB |
| counter | `Bucket_Counter.SpawnVfx_0` | `vfx_PW_counterAdd_Grn` | 0.59 s | 34 | 209 KB |
| death | `Bucket_Card.DeathVFX_0` | `VFX_SNC_Casualty_Sacrifice` | 1.10 s | 18 | 225 KB |
| prevent | `Bucket_Card.ProtectionApplied_VFX_0` | `vfx_protection_from_white_flare` | 1.63 s | 34 | 221 KB |
| poison | `Bucket_Avatar.DeathVFX_0` | `vfx_phase_ladder_defeat_poison` | 2.00 s | 50 | 351 KB |
| token | `Bucket_Ability.GainVfx_0` | `vfx_WAR_nbdg_etb` | 2.00 s | 37 | 221 KB |
| firststrike | `Bucket_Combat.VFXHit_0` | `vfx_CombatHit_CavalierDawn` | 1.08 s | 46 | 255 KB |
| trample | `Bucket_Projectile.HitVFX_0` | `vfx_ELD_BoneCrusherGiant_Hit` | 1.50 s | 50 | 550 KB |
| drain | `Bucket_LifeChange.LifeGainVfx_0` | `vfx_rna_kaya_energy_pull` | 1.93 s | 73 | 309 KB |

How a prefab becomes a GLB:
- Each prefab's particle systems (bursts, rate, lifetime, start size/colour, colour/size over lifetime, velocity, gravity) are simulated with a fixed seed.
- The result is baked into flat, upward-facing quads. Each quad gets translation and scale keyframes at 30 fps.
- Core glTF cannot animate opacity, so fade-out is folded into scale.
- Materials are `KHR_materials_unlit` plus emissive, with BLEND alpha.

**Block and deathtouch are boosted.** They read too faint at first, so they get a stronger bake. The Arena prefabs and textures are the same; only the tone mapping changes:
- higher alpha;
- glow sheets are treated as light;
- a hot core;
- 3 stacked copies of each particle;
- 30–35% larger.

This is the `BOOST` table in `bake_glb.py`.

**Sounds are not included.** Arena's audio is in Wwise `.pck` banks, and its manifest gives no event names. That means no sound can be matched to an event. The t66 sound effects are unchanged.

## Build the "MAB FX Library" object (one time, in the 2.0 client, needs admin)

The Lua only needs **one object with trigger effects named `fx_<event>`**. How you build it in the Object Editor is up to you. The 2.0 menu names below may differ slightly.

1. Import `glb/fx_all.glb` as a Custom Object (2.0 glTF import). URL:
   `https://raw.githubusercontent.com/Jnipko488/mtg-table-data/main/assets/mtg-autobattler/tts2/glb/fx_all.glb`
2. Open the **Object Editor**. Add one **trigger effect per animation**, 17 in total.
   - Name each one exactly `fx_attack`, `fx_block`, `fx_hit`, `fx_hit_player`, `fx_deathtouch`, `fx_lifelink`, `fx_lifegain`, `fx_bolt`, `fx_zap`, `fx_counter`, `fx_death`, `fx_prevent`, `fx_poison`, `fx_token`, `fx_firststrike`, `fx_trample`, `fx_drain`.
   - Each one plays the animation of the same name.
   - Names are matched case-insensitively, and a missing `fx_` prefix is fine.
3. Plan B: if a trigger effect cannot play a glTF animation clip, build each trigger as an Object Editor particle effect instead.
   - Use the matching `textures/*.png` and the system parameters in `fx_manifest.json`.
   - The Lua does not change.
4. Set the object's **GM Notes** to `MAB2FX|library`, or name it `MAB FX Library`.
   - Do not use a `MABFX…` prefix. START GAME deletes those.
5. Put it anywhere off to the side and save the game. It is invisible while idle.

On load the controller:
- finds the library;
- maps the trigger names through `Effects.getTriggerEffects()`;
- clones a pool of 10 emitters, tagged `MAB2FX|emitter` and rebuilt each session. A new trigger replaces the previous one on the same object, so the pool is what lets effects overlap.

Each emitter is moved to the event, plays `Effects.playTriggerEffect(i)`, then is parked under the table. Projectiles (bolt) glide from source to target.

Without a library, the t66 chain is used unchanged: bundle, then sprites, then highlight.

Trigger effects are not replayed for players who join mid-combat. That is documented 2.0 behaviour.

## Settings

Right-click the controller and open **TTS 2.0**. All settings are saved in the game.

- **Arena VFX (Effects)**: on or off.
- **VFX size**: 50, 100, 150 or 200%.
- **Visual UI HUD**: on, or off to use the t66 XML panels.
- **HUD scale**: 75–150%.
- **Looking for Players**: admin only, and only while seats are open and no game is running.

## Code map (one script, organised as modules)

A save stores one `LuaScript` per object. TTS 2.0's `require()` modules live in the in-game Lua editor, and how they are stored in a save is not documented. So the controller stays one concatenated chunk:

`carddb.lua` + `src/engine.lua` + `src/game.lua` + `src/tts.lua` + **`src/tts2.lua`** (built by `game/build_controller_tts2.py`)

`src/tts2.lua` sections:
- **T2**: feature detection; seats and roles (`admin`, spectators Grey/Black, dedicated servers); translations (`T2_STR.en`).
- **T2FX**: the Effects library, emitter pool and `vfxPlay`/`fxPlayStep` wrappers.
- **T2V**: Visual UI HUDs: player HUD, X/Phyrexian/Electro HUD, trigger label and chooser.
- **T2M**: nested context menus and the controller's TTS 2.0 menu.
- **T2H**: per-player highlights.
- **T2Z**: combat-zone contacts and the `getPositionOnSurface` lunge adapter.

To split into `require` modules later, each section is already self-contained, with globals `T2*` and no new top-level locals except `px`. Move a section into a module of the same name in the Lua editor and `require` it, in the same order, after `tts.lua`.

## Translations

All HUD and menu strings are in `T2_STR.en`. To add a language, add `T2_STR.fr = {…}` with the same keys. Visual UI text then carries inline variants (`{en}Ready{fr}Prêt`), so each player sees their own TTS language. Chat and broadcasts stay English.

## Controller and Steam Deck

- Every HUD action is a large Visual UI button: 52 px primary and 44 px secondary at 100%.
- Every card action is in the right-click menu, which 2.0 shows as a radial menu on a controller or Steam Deck: Activate, Sell, Sacrifice, Ready.
- No action needs a drag.
- HUD scale works on top of the player's own UI scale (50–150%).

## Performance

- Visual UI writes are cached per colour: a value is only sent when it changes. Multi-property updates use `setProperties` as one atomic call.
- Closing a chooser on the Visual UI no longer rebuilds the whole Global XML with `setXml`.
- FX use a fixed pool of 10 emitters and never spawn per effect. Clones are reused across combats.
- Contact handling is limited to one return per card every 0.5 s, and only during casting.

## URP notes (2.0 renders with URP)

- The FX GLBs use unlit glTF materials, which import as URP-native. No custom shaders.
- The t66 AssetBundles (boards, console, combat zones and the t66 FX bundle) were built for the built-in pipeline.
  - Custom shaders in them may show **pink/magenta** under URP.
  - Standard-shader parts should convert.
  - If a bundle is pink, rebuild it with Unity's URP materials. The Lua does not change.
- If effects look too bright or dim with URP bloom or tonemapping, adjust Render Scale or post-processing in the client. The FX textures are LDR.
