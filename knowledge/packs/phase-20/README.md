# Phase 20 · Frameworks, libraries and SDKs

These 25 draft resources focus on individual integration decisions. The [manifest](manifest.json) lists candidate documents. This guide and the [retrieval fixtures](acceptance.json) remain outside the indexed corpus.

## Versioned integration checklist

1. Identify the actual package, lockfile version, runtime, build mode and supported deployment targets. Record the applicable reference version. Links to rolling documentation may change. Confirm compatibility against the release in the mission before applying any example.
2. Select one decision at a time. When choosing a framework, compare the same user operation and deployment constraint across alternatives. Record an alternative rejected and the reason. No playbook requires adopting its framework.
3. Create a synthetic fixture with an observable success and a deliberate counterexample. Identify the owning agent, affected entry point, expected output, failure behavior and cleanup responsibility. Run authorized checks only in the approved environment.
4. Test the integration at its actual boundary. A mocked frontend cannot validate installed native bindings. A framework unit test cannot demonstrate distribution packaging. Retain build identity, observed evidence and untested platforms separately.

## Example rehearsal

An inventory editor must switch warehouses without displaying the previous warehouse’s data. Use the React identity and TanStack Query entries to test form state and cache isolation separately. Select the matching backend playbook for the deployed API, then repeat the workflow with a delayed response and an invalid record. Keep scope enforcement on the server. Do not install unrelated frameworks to reproduce the example.

## Resources

| ID | Decision | Agent IDs |
|---|---|---|
| [P20-01](P20-01-react-identity.md) | Reset a React editor when record identity changes | 15, 42 |
| [P20-02](P20-02-react-snapshot.md) | Read a React external store without unstable snapshots | 15, 49 |
| [P20-03](P20-03-next-boundary.md) | Choose a Next.js server or client component | 15, 44 |
| [P20-04](P20-04-next-freshness.md) | Select a Next.js cache invalidation strategy after editing | 15, 45 |
| [P20-05](P20-05-vue-watchers.md) | Cancel stale Vue watcher work | 15, 42 |
| [P20-06](P20-06-angular-http.md) | Test Angular HTTP requests without a live backend | 15, 10 |
| [P20-07](P20-07-fastapi-lifespan.md) | Own shared resources through FastAPI lifespan | 14, 55 |
| [P20-08](P20-08-fastapi-response.md) | Filter FastAPI output through a response model | 14, 05 |
| [P20-09](P20-09-django-commit.md) | Delay Django side effects until a transaction commits | 14, 45 |
| [P20-10](P20-10-flask-factory.md) | Isolate Flask configurations using application factories | 14, 10 |
| [P20-11](P20-11-aspnet-order.md) | Diagnose ASP.NET Core middleware short circuits | 27, 59 |
| [P20-12](P20-12-dotnet-clients.md) | Choose named or typed HTTP clients in .NET | 27, 59 |
| [P20-13](P20-13-spring-config.md) | Explain Spring Boot configuration overrides | 26, 48 |
| [P20-14](P20-14-spring-tests.md) | Choose Spring Boot slice or full context tests | 26, 10 |
| [P20-15](P20-15-node-streams.md) | Respect Node writable stream backpressure | 15, 49 |
| [P20-16](P20-16-express-errors.md) | Route Express async failures to one error handler | 15, 59 |
| [P20-17](P20-17-electron-protocol.md) | Register Electron custom protocols on the correct session | 48, 15 |
| [P20-18](P20-18-tauri-commands.md) | Define a Tauri command bridge with typed results | 48, 22, 15 |
| [P20-19](P20-19-flutter-channel.md) | Align Flutter platform channels across host implementations | 58, 59 |
| [P20-20](P20-20-rn-codegen.md) | Regenerate React Native TurboModule bindings | 58, 15 |
| [P20-21](P20-21-phaser-scale.md) | Align Phaser canvas scaling with pointer selection | 57, 15, 42 |
| [P20-22](P20-22-godot-runtime.md) | Load external images into a Godot runtime | 57, 48 |
| [P20-23](P20-23-query-keys.md) | Separate TanStack Query caches by request identity | 15, 59 |
| [P20-24](P20-24-zod-boundary.md) | Handle transformed Zod schema results | 15, 10 |
| [P20-25](P20-25-grpc-stream.md) | Select the appropriate Python gRPC streaming shape | 14, 59 |

## Offline preview

```powershell
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-20 --check-acceptance knowledge/packs/phase-20/acceptance.json
```

This checks draft structure and search ranking. It provides no evidence that a target framework is installed or that the example passed on that platform.
