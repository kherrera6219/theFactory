# P6-16 · Map Material components to semantic color and type roles

**Suggested agent IDs** 42, 58

**Deliverable** Component role table and theme screenshots

## Quick guidance

In Material Design 3, pair container colors with their intended content roles. Use typography roles to express hierarchy. Distinguish persistent selection from pressed, focused and disabled states. Choose navigation components according to space and task.

## How to apply it

Map actions and surfaces to scheme roles before choosing literal values. Check on-container labels, icons and state layers against actual backgrounds. Test light, dark and supported dynamic schemes. Keep names and layout stable when the palette changes.

## Worked example

An active destination uses a secondary container and its corresponding on-secondary-container foreground. The destructive action keeps a distinct label and confirmation. A selected indicator remains recognizable with the palette desaturated.

## Acceptance check

Inspect selected plus focused states, large fonts and the smallest layout. Verify legibility and confirm that changing the color scheme never changes an action’s meaning.

## Reference

[Android Developers - Material Design 3 in Compose](https://developer.android.com/develop/ui/compose/designsystems/material3)

Use the color scheme and typography examples for Compose. For other platforms, map the same roles to the approved local theme and compare actual rendered states. Check foreground and container pairs in both light and dark themes.
