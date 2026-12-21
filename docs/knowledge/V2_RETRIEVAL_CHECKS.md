# V2 retrieval checks · Phase 8

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Offline evaluation
Audience: Knowledge curators and ingestion engineers

## What the results mean

The importer located the expected document for all 14 original questions and all 14 symptom variations in the Phase 8 pack. These checks used known prompts. In a separate 110-document comparison, only nine of 14 new questions placed the expected answer in the first three with either method individually. A passing pack preview does not establish reliable retrieval on unfamiliar reports.

| Question set | Plain keyword top three | Weighted preview top three |
|---|---:|---:|
| First wording review before troubleshooting edits | 7/14 | 10/14 |
| Same prompts after targeted edits | 13/14 | 14/14 |
| Independent wording after edits | 9/14 | 9/14 |

## Method

Use the [V1 packs and Phase 8](README.md) only, in phase and manifest order. Flatten the offline preview documents into one 110-document list. Compare the one intended ID with the returned list, using one-based ranks. This is a routing check. Another useful document can precede the intended one.

- For the plain keyword run, substitute the list for storage in the orchestrator's _keyword_search with the document ID, complete body, documentation kind and general language. Use lowercased questions.
- For the weighted run, call preview_lexical_query over the combined preview documents with the first suggested agent for each intended document. This hint is available only in the weighted run.
- These runs use synthetic questions and start with known target topics. They do not use production data, vector stores, an embedding provider or the live agent prompt path. No claim about real-world success rates follows from this small exercise.

## First wording review

The reviewer saw the topic titles and inherited prior conversation context. These questions became development examples. The table preserves the original ranks before additional troubleshooting cues.

| Expected | Question | Keyword | Weighted |
|---|---|---:|---:|
| P8-01 | My editor recognizes the import but tsc says cannot find module. What should I look at? | 1 | 2 |
| P8-02 | Why does Node refuse to require a file that I can see under node_modules? | 5 | 1 |
| P8-03 | Can I remove either copy of lodash or do different packages need both versions? | 3 | 1 |
| P8-04 | Will npm ship the README and the templates folder when I publish? | 12 | 1 |
| P8-05 | It runs on my laptop but Ubuntu cannot open src/UserCard.tsx after a case-only rename. | 2 | 1 |
| P8-06 | The build failed and dist still has yesterday's files. Did QA run the right bundle? | 4 | 1 |
| P8-07 | The model cut off halfway through writing the last component. Can we salvage the earlier ones? | 69 | 54 |
| P8-08 | Three bugs are fixed and the fourth is still open. How do I save our progress without releasing? | 1 | 1 |
| P8-09 | Can two agents fix different bugs at once in the same Git repo without colliding? | 1 | 2 |
| P8-10 | It worked last Friday. How do I narrow down the commit that broke it? | 71 | 22 |
| P8-11 | The agent keeps trying the identical fix and burning credits. When should we stop? | 21 | 4 |
| P8-12 | The test report is green but the entire payments suite vanished. How can I confirm what ran? | 3 | 1 |
| P8-13 | Chrome failed on the first try then turned green. Does that count as flaky? | 1 | 1 |
| P8-14 | Can a second clean machine produce an identical binary from our release tag? | 5 | 8 |

## Independent wording

A separate reviewer received only the topic names. The following prompts were evaluated after the edits and were not used to tune the pack. Use them as regression cases from now on. Collect a fresh set for future evaluation.

| Expected | Question | Keyword | Weighted |
|---|---|---:|---:|
| P8-01 | Why does tsc say it can't find @/utils when the app runs fine in Vite? | 25 | 23 |
| P8-02 | Why does Node throw ERR_PACKAGE_PATH_NOT_EXPORTED when I can see lib/helpers.js in the installed package? | 1 | 1 |
| P8-03 | How do I fix ERESOLVE when one plugin needs React 18 and another needs React 19? | 47 | 41 |
| P8-04 | My package works with npm link, but dist/ is missing after a registry install. What did I leave out? | 1 | 1 |
| P8-05 | Why does import './Header' work on my Mac but fail on Linux CI where the file is header.tsx? | 1 | 3 |
| P8-06 | I deleted a TypeScript file, but its old JavaScript still runs from dist/. How do I clear it out? | 1 | 4 |
| P8-07 | The AI keeps cutting off halfway through the third file. How can I get it to finish without repeating the first two? | 4 | 6 |
| P8-08 | The agent fixed six tests, then broke them again fixing the seventh. How can I save each working fix as it goes? | 17 | 15 |
| P8-09 | Two coding agents keep overwriting each other's changes to the same file. How can I run them safely in parallel? | 1 | 1 |
| P8-10 | Login worked last month. Can Git use my failing test to find which of the last 80 commits broke it? | 2 | 1 |
| P8-11 | My agent has paid for 20 attempts at the same failing command. How do I make it give up sooner? | 4 | 1 |
| P8-12 | Why does pytest report zero tests when I have a check_login function in tests/login.py? | 1 | 1 |
| P8-13 | Playwright passes on the second try in CI. How can I see what happened during the first run? | 1 | 1 |
| P8-14 | Why do two clean builds of the same commit produce ZIP files with different checksums? | 2 | 1 |

## Follow-up decisions

- Verify routing of compiler aliases and bundler path differences. A Vite-specific alias may require more than a general module lookup playbook.
- A peer dependency conflict before installation differs from tracing installed duplicates. Queue a dedicated peer-resolution entry or revision before treating this question as covered.
- For interrupted generation and regressing repair attempts, test the vocabulary operators use against recovery and checkpoint guidance.
- Request a separate comparison with authorized semantic retrieval and actual agent context, including the ranks of unrelated hits. Keep permissions identical across methods.
