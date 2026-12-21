# Creature & Spell Reference Guide — Sovereigns of the Arcane

This reference catalogs all **4 playable factions**, **4 Sovereigns**, **16 base creatures**, **16 evolved creature forms**, and **16 unique faction spells** defined in `src/data/`.

---

## 1. The Ember Dominion (Fire / Molten)

**Identity**: Aggressive pyro-tactical faction excelling at burst damage, burn status effects, and volcanic dominance.
- **Sovereign**: **Ignis, Pyre Sovereign** — High offensive magic, fire affinity, commands molten summoning circles.

### Creatures (Base -> Evolved)
1. **Ember Hound** *(Base, Ground, Melee)* -> **Inferno Cerberus** *(Evolved)*: Fast frontline striker that applies Burn and punishes isolated flankers.
2. **Cinder Wyvern** *(Base, Flying, Melee/Ranged)* -> **Solaris Drake** *(Evolved)*: Agile aerial predator capable of crossing Lava and Mountains to strike backline targets.
3. **Magma Golem** *(Base, Ground, Melee)* -> **Obsidian Colossus** *(Evolved)*: Heavily armored siege juggernaut built to hold choke points and Citadels.
4. **Pyre Acolyte** *(Base, Ground, Magic)* -> **Arch-Pyromancer** *(Evolved)*: Ranged flame caster delivering high-impact elemental strikes from cover.

### Faction Spells
1. **Cinder Bolt**: Focused fire projectile dealing direct elemental damage to a single target.
2. **Lava Surge**: Ignites a target hex and damages enemies with volcanic heat, inflicting Burn.
3. **Blazing Fury**: Empowers an allied unit with increased Attack power for aggressive pushes.
4. **Meteor Cataclysm**: High-cost devastation spell raining molten fire across a target area.

---

## 2. The Verdant Covenant (Nature / Earth)

**Identity**: Resilient, terrain-mastering faction focused on regeneration, forest defense, and relentless attrition.
- **Sovereign**: **Sylvara, Thorn Sovereign** — Sustains allied armies with restorative magic and strong defensive presence.

### Creatures (Base -> Evolved)
1. **Thorn Stalker** *(Base, Ground, Melee)* -> **Briar Ravager** *(Evolved)*: Forest-ambush skirmisher with high mobility and counterattack lethality.
2. **Grove Sentinel** *(Base, Ground, Melee)* -> **Ancient Treant** *(Evolved)*: Towering defensive anchor with massive HP and natural resilience.
3. **Spore Mystic** *(Base, Ground, Magic)* -> **Elder Druid** *(Evolved)*: Support caster capable of poisoning foes and bolstering nearby allies.
4. **River Serpent** *(Base, Aquatic, Melee)* -> **Tidal Leviathan** *(Evolved)*: Aquatic apex predator dominating Water and Swamp corridors.

### Faction Spells
1. **Verdant Mend**: Restores significant HP to a wounded allied unit.
2. **Entangling Roots**: Snares an enemy unit, reducing its mobility and leaving it exposed.
3. **Barkskin Ward**: Grants a protective defensive shield to an allied creature.
4. **Wrath of the Wild**: Calls down nature's fury to damage and weaken enemy forces.

---

## 3. The Astral Conclave (Arcane / Celestial)

**Identity**: Precision spellcasters and aerial tacticians leveraging superior range, mobility, and arcane amplification.
- **Sovereign**: **Aurelion, Astral Sovereign** — Master of mana efficiency and long-range celestial projection.

### Creatures (Base -> Evolved)
1. **Starlight Wisp** *(Base, Flying, Magic)* -> **Nova Archon** *(Evolved)*: Swift flying scout and skirmisher ideal for early Mana Conduit captures.
2. **Rune Knight** *(Base, Ground, Melee)* -> **Aegis Templar** *(Evolved)*: Disciplined armored vanguard resistant to hostile magic.
3. **Arcane Archer** *(Base, Ground, Ranged)* -> **Celestial Marksman** *(Evolved)*: Long-range sharpshooter punishing enemies without taking melee counterattacks.
4. **Aether Construct** *(Base, Ground, Magic)* -> **Chrono Titan** *(Evolved)*: High-tier arcane sentinel combining heavy durability with magical blasts.

### Faction Spells
1. **Arcane Lance**: Piercing celestial beam dealing reliable magic damage at range.
2. **Aether Haste**: Accelerates an allied unit, expanding its tactical reach.
3. **Starfall**: Calls down astral shards to strike enemy units in a target zone.
4. **Astral Barrier**: Shields an ally with a shimmering ward that absorbs incoming damage.

---

## 4. The Umbral Dynasty (Shadow / Necrotic)

**Identity**: Cunning dark-fantasy host specializing in debuffs, life drain, ambush tactics, and psychological pressure.
- **Sovereign**: **Malakor, Umbral Sovereign** — Commands necrotic curses and thrives in prolonged attrition.

### Creatures (Base -> Evolved)
1. **Shade Stalker** *(Base, Ground, Melee)* -> **Nightblade Wraith** *(Evolved)*: Evasive assassin built to finish wounded targets and hunt Sovereigns.
2. **Bone Lancer** *(Base, Ground, Melee)* -> **Dread Cavalier** *(Evolved)*: Relentless undead striker with low upkeep and strong charge damage.
3. **Gloom Bat** *(Base, Flying, Melee)* -> **Vampiric Lord** *(Evolved)*: Flying life-draining predator that sustains itself through combat.
4. **Hex Weaver** *(Base, Ground, Magic)* -> **Lich Sovereign-Adept** *(Evolved)*: Dark arcanist inflicting debilitating curses and necrotic bursts.

### Faction Spells
1. **Shadow Bolt**: Launches condensed umbral energy to damage and weaken a target.
2. **Soul Siphon**: Drains vitality from an enemy unit to restore allied strength.
3. **Curse of Frailty**: Strips enemy defenses, setting up lethal focus-fire attacks.
4. **Eclipse**: Shrouds the battlefield in necrotic power, damaging hostile forces.

---

## 5. Elemental Affinity Matrix

Combat calculations in `src/engine/combat.ts` apply `ELEMENTAL_ADVANTAGE_MULTIPLIER` and `ELEMENTAL_RESISTANCE_MULTIPLIER` based on attacker and defender elements:

- **Fire** excels against **Nature**; resisted by **Water/Aquatic**.
- **Nature** excels against **Arcane**; vulnerable to **Fire**.
- **Arcane** excels against **Shadow**; resisted by **Nature**.
- **Shadow** excels against **Fire**; vulnerable to **Arcane**.

Always inspect the hover **Combat Prediction Panel** in-game to see the exact combined effect of Elemental Affinity, Terrain Defense, and Status Effects before attacking.
