# P33-04 · Publish a configuration precedence reference

**Suggested agent IDs** 51, 48, 11

**Deliverable** Configuration source trace template

## Quick guidance

Document Docker Compose environment precedence for a nonsecret setting through image defaults, service files, explicit values and one-off overrides.

## Engineering template

The operations writer records the service, Compose version, key, each candidate value, interpolation inputs, launch command, observed value and winning source. Review when the image or deployment files change. Distinguish the project .env file used for substitution from a service env_file that supplies container variables. Limit diagnostic output to the selected public key.

## Worked example

A sample inspector image defines REPORT_STYLE as short. Its service env_file sets plain and the Compose environment block explicitly sets table. A project .env supplies wide, but no interpolation references it.

Run `docker compose run --rm inspector printenv REPORT_STYLE` against a fixture image with printenv and no entrypoint. Expect table. Repeat with `-e REPORT_STYLE=json` immediately before inspector. The authorized one-off override yields json.

## Acceptance check

Capture both values and launch commands. Repeat the first launch to confirm table returns. Reject documentation that predicts wide from the project file alone or treats a one-off override as a persistent edit.

## Reference

[Docker Docs • Environment variable precedence in Compose](https://docs.docker.com/compose/how-tos/environment-variables/envvars-precedence/)
