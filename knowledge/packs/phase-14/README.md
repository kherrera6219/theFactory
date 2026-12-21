# Phase 14 · Desktop packaging and offline operation

These 14 draft playbooks cover clean installation, installed resources, disconnected startup, upgrade, local state, removal and recovery. Only the [manifest](manifest.json) entries are ingestion candidates. This guide and the [retrieval questions](acceptance.json) are supporting files.

## Select the applicable target

An assisted NSIS release and a Windows package with identity need separate evidence. Match the updater to the packaging technology. Select wheelhouse, container archive and SQLite guidance only if the product actually includes those dependencies. The examples describe synthetic targets and do not claim those technologies are installed by theFactory.

## Release rehearsal

1. Record the prior and candidate artifact identities, platform, architecture, installer mode, account scope and network policy. Use disposable environments with synthetic data. Preserve the source installation and actual customer state.
2. Compare a fresh profile against a previously installed profile. Start the delivered program without the repository, development tools or inherited caches. Exercise the primary local workflow and classify unavailable remote functions separately.
3. Seed a synthetic project with an attachment, settings and a separate unrelated file. Verify the backup independently. Interrupt an upgrade on the test copy and recover a compatible application and data pair.
4. Run the approved removal workflow and reinstall. Compare expected and observed retention for each data category. Check that separate accounts and unrelated content are unaffected.
5. Record actual outcomes, revision, evidence location, owner and any untested platforms. An installer exit code alone cannot qualify a release.

## Playbooks

| ID | Topic | Agent IDs |
|---|---|---|
| [P14-01](P14-01-install-scope.md) | Qualify an assisted Windows installer on a clean profile | 11, 48, 10 |
| [P14-02](P14-02-asar-layout.md) | Locate resources that cannot run inside an ASAR archive | 48, 11, 15 |
| [P14-03](P14-03-electron-abi.md) | Match a native Node addon to the packaged Electron runtime | 48, 15, 39 |
| [P14-04](P14-04-profile-paths.md) | Preserve desktop settings across a product rename | 48, 47, 56 |
| [P14-05](P14-05-wheelhouse.md) | Qualify a local Python wheelhouse with no registry access | 39, 14, 48 |
| [P14-06](P14-06-offline-images.md) | Verify transported container images before offline startup | 11, 48, 55 |
| [P14-07](P14-07-offline-capability.md) | Distinguish local readiness from internet connectivity | 48, 54, 10 |
| [P14-08](P14-08-vault-restore.md) | Plan credential recovery after a desktop profile restore | 05, 48, 56 |
| [P14-09](P14-09-update-channel.md) | Qualify the installed desktop update channel | 11, 48, 07 |
| [P14-10](P14-10-package-family.md) | Check Windows package identity across distribution channels | 48, 11, 07 |
| [P14-11](P14-11-sqlite-backup.md) | Capture a consistent desktop SQLite backup while the app is open | 45, 47, 55 |
| [P14-12](P14-12-sqlite-upgrade.md) | Gate desktop schema upgrades on restore evidence | 45, 47, 41 |
| [P14-13](P14-13-uninstall-retention.md) | Verify uninstall retention and clean reinstall behavior | 48, 11, 56 |
| [P14-14](P14-14-crash-evidence.md) | Collect offline desktop crash evidence without automatic uploads | 55, 48, 56 |

## Offline preview

From the project root with the project Python environment active, run the following command.

```powershell
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-14 --check-acceptance knowledge/packs/phase-14/acceptance.json
```

The preview checks discovery and lexical ranking. It does not install, update, remove or recover software.
