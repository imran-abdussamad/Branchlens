# Step 2 accuracy evaluation

**Release recommendation: hold.** Both predictions came from the same development PR. The precision-only check passes on two sites. The additional sample produced no predictions and supplies no independent estimate of precision.

| Sample | Correct | False positives | Missed | Precision | Recall | Incomplete |
|---|---:|---:|---:|---:|---:|---:|
| Pilot with p-queue dependencies | 2 | 0 | 0 | 2/2 | 2/2 | 21/21 |
| Additional PRs | 0 | 0 | 1 | Undefined | 0/1 | 144/179 |
| Combined | 2 | 0 | 1 | 100% | 66.7% | 165/200 (82.5%) |

The 80% recall and below 10% incomplete targets were missed. Only 35 scans completed without reported gaps. Treat the combined precision as descriptive only.

## What changed on the original 21

At commit 28d99507054472b64a76c10eda67db62f9ef97ca, the missing default library gap dropped from 21 cases to zero. Without installed declarations all 21 scans were still incomplete, both known breakages were missed and precision was undefined. With the pinned dependency pack for p-queue, both [stale calls](https://github.com/sindresorhus/p-queue/blob/66be14bd7791bd504d441cf4f849771139dabf37/source/index.ts#L756-L766) were detected. No automatic installation is performed. The ordinary hosted path cannot assume that pack is available.

The pack contains eventemitter3, p-timeout, @types/node, @sindresorhus/tsconfig and a transitive dependency. It is shared between snapshots and across p-queue PRs. It is not a verified per-commit dependency graph. Its Node20 compiler setting is newer than the bundled compiler supports. These limitations remain visible as gaps.

## Sample and labels

- [Manifest](manifest.json) entries 1–21 reuse the pilot and served as development examples. Entries 22–200 use different PRs and head SHAs. The second group is a convenience sample from 12 libraries. It was selected round-robin from recent GitHub pull refs with TypeScript implementation or test changes of at most 350 TypeScript lines. Base and head identify exact local Git snapshots. Bases were computed against upstream history, using the first parent for direct merge commits where available.
- A separate TypeScript 5.9.3 program screened the 179 additional pairs before scoring. It compared semantic diagnostics by path, code and trimmed source line with strict ES2022/NodeNext settings across tracked TypeScript files. It did not use BranchLens predictions, install target packages or load project configurations. The manifest records diagnostic counts by code. A review of candidate diagnostics distinguished existing caller regressions from newly introduced calls, infrastructure gaps and unrelated type errors.
- These are provisional, compiler-assisted labels. No second human reviewer validated them. Both checks use the TypeScript compiler family and can share blind spots. A negative label means no confirmed regression in this screen. It does not establish that the PR is safe.
- The additional positive is [ky #849](https://github.com/sindresorhus/ky/blob/5a9bc3133a4027e5bf6da8a09ad3afd207410fc8/test/hooks.ts#L1394-L1397). An existing ky.post call passes JSON.parse as the parser. The new second context argument conflicts with the optional reviver. Score the call at line 1394, where it starts, even though the diagnostic points to line 1397. The repository tsconfigs exclude this test consumer. This intentionally measures a coverage gap beyond the original pilot's configured-source scope. The combined result is exploratory.
- Each case runs the existing evaluate_accuracy.py independently. [Results](results.json) include site sets and a first gap per PR. Incomplete cases stay in the denominator for labelled misses. Precision uses only emitted sites. Compare the two groups separately before drawing conclusions.

## Replay in a disposable checkout

Use Python 3.12, Git, Node 24 and npm with the BranchLens requirements installed. Commands start from the repository root. Downloaded Git snapshots stay in bare repositories. Only the reviewed, locked dependency pack and separate compiler are installed, with lifecycle scripts disabled.

```sh
unset BRANCHLENS_DEPENDENCY_ROOT
python evaluation/step2/fetch.py
npm ci --ignore-scripts --prefix evaluation/step2/deps
python evaluation/step2/replay.py --jobs 2 > replay.json
python evaluate_accuracy.py evaluation/pilot/manifest.json --require-release-precision > without-deps.json
```

The last command intentionally reproduces a failing precision gate. To inspect the separate label screen, run the following from the same checkout.

```sh
npm ci --ignore-scripts --prefix evaluation/step2/reference
python evaluation/step2/screen.py > diagnostics.jsonl
```

Review diagnostics with the original diffs. Before release, use independently adjudicated positive cases from more repositories, provide matching dependency declarations for each revision, and test the actual hosted configuration.
