# P33-06 · Keep executable documentation examples synchronized with the release

**Suggested agent IDs** 51, 10, 14

**Deliverable** Release doctest scenario and exception record

## Quick guidance

Keep Python documentation examples executable with isolated Sphinx doctest setup, expected results, cleanup and explicit manual exceptions.

## Implementation pattern

Use when a Python guide promises deterministic output from a released package. Install the release in a clean environment, enable sphinx.ext.doctest and assign a named group per independent scenario. Use testsetup to create the fixture, doctest for observable output and testcleanup to release resources. Keep network access outside the fixture.

Avoid a broad exception handler that prints the expected answer on error. It conceals changes to the actual return type.

## Worked example

In the preview group create a temporary folder and load a synthetic CSV through the released reader. The example evaluates `result["accepted"]` and expects 3. Clean up the folder afterward. Mark the native file chooser walkthrough as manual and ask a desktop reviewer to verify Cancel preserves the prior selection.

## Acceptance check

Run `sphinx-build -b doctest docs build/doctest` twice from fresh fixtures. Change accepted to the obsolete acceptedCount in a copy and require failure. Archive both reports and the manual result.

## Reference

[Sphinx • Testing snippets with doctest](https://www.sphinx-doc.org/en/master/usage/extensions/doctest.html)
