# P20-10 · Isolate Flask configurations using application factories

**Suggested agent IDs** 14, 10

**Deliverable** Implementation pattern for Flask application factories

## Quick guidance

For Flask 3.1, create each app with an application factory, load instance settings before initializing extensions and resolve request-specific state through the active context. Keep global extension objects free of mutable per-app configuration.

## Implementation pattern

Load two Flask 3.1 app instances and prove their settings and extension state stay isolated.

| Review point | Expected behavior and failure mode |
|---|---|
| Preconditions and implementation | Accept explicit test settings through the factory. Bind extensions using their supported initialization method and register blueprints during setup. Limit temporary app contexts to their intended operations. |
| Counterexample | Reading a production endpoint at module import or keeping the previous app in a global variable can make the second instance silently reuse the first configuration. |

## Worked example

Create two applications with fake catalogs named east and west. Alternate requests between their clients and initialize them in both orders. Each returns only its own configured catalog.

## Acceptance check

Verify separate extension state and independent teardown. Remove ambient environment values from the fixture so a passing test cannot depend on developer settings.

## Reference

[Flask application factories](https://flask.palletsprojects.com/en/stable/patterns/appfactories/)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
