# P28-14 · Migrate a saved match with stable entity identities

**Suggested agent IDs** 57, 46, 41

**Deliverable** Save schema crosswalk and next-turn comparison

## Repairing broken squad links when loading an older save

Translate saved entity references through stable IDs before rebuilding live relationships. Validate the complete candidate in memory and retain the original file for recovery.

## Migration mapping

Version 1 identifies squads by their position in a saved array. Version 2 stores a squad ID per record and an owner ID on each unit. Read the version before transforming data. Allocate a deterministic ID for every original index, create all records, then resolve links in a second pass. Reject duplicate IDs, invalid references and unsupported future versions without modifying the source.

## Worked example

A scout belongs to squad index 1 in a save ordered West, East. Map index 1 to the East squad ID before sorting the new roster alphabetically. Restore into a clean scene and issue the original East rally command. The scout should move with East.

## Acceptance check

Compare roster links, turn number and next-turn outcomes with the reference. Exercise a dangling index and a future version. Both leave the original save intact and the active match unchanged.

## Reference

[Godot Saving games](https://docs.godotengine.org/en/stable/tutorials/io/saving_games.html)
