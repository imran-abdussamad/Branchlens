# API change challenge

[Selection plan](PLAN.md) · [Original commits](sample.json) · [Frozen labels](labels.json) · [Starting results](before.json) · [Final results](results.json)

## What the two comparisons measure

The original comparison uses seven unmodified GitHub PRs from ky and ofetch. These pairs were selected after inspecting diffs for request, retry and hook changes. They are neither random nor representative. The base is a historical merge base from the local PR pool. Code and test changes can migrate together.

The frozen comparison deliberately reverses only the test directory on each head. It measures the effect of upgrading the library before updating its test clients. The resulting commits are local constructions. All positive sites come from two related ky changes. Counts on these fixtures are regression evidence only. They do not contribute to the production precision gate.

## Independent reference

Before running BranchLens, we ran the pinned TypeScript compiler with no emit on 19 unique revisions in disposable Linux namespaces. Installs used scripts-disabled npm or pnpm with three sets of dependency inputs. Two sets were reused after verifying lock hashes from the earlier benchmark. The third was installed for ky #827. Compilation used read-only source and dependency mounts without network access. The on-disk ky configuration also included test files to cover the callers in this comparison. The original Git objects remained unchanged. Some ky test files already had hundreds of diagnostics at base. Reviewing the delta avoids treating those as newly broken callers.

[Labels](labels.json) include counts, diagnostic differences, review notes and expected sites. The comparison matches errors by path, diagnostic code, column, message and source line text. Changes to those fields can produce apparent additions, so review matters. In ky #827 a pre-existing callback error moved within the line. In ofetch #626 a new helper invocation failed to type-check. Neither is a newly broken pre-existing call.

In the frozen ky #827 case the independent compiler identified 65 new TS2322 diagnostics. A separate syntax walk maps them to 61 distinct enclosing call locations. Six direct property-access failures across ky #827 and #829 are labelled separately. Destructuring and inferred parameter errors fall outside the direct property and call rules. These labels were reviewed by one assistant and committed before the first predictions. The subsequent fix used the misses from this benchmark, so its rerun is a development result.

## Reproduction

Use a fresh disposable Linux checkout with no credentials. Follow the parent benchmark setup for Node, TypeScript, pnpm and bubblewrap. Use an empty tsc-work directory dedicated to this run. Allow network access for fetching objects and installing dependencies only. Use a network-disabled sandbox for scoring.

```sh
python evaluation/tsc/api/fetch_pairs.py
python evaluation/tsc/api/reference.py --install
python evaluation/tsc/api/labels.py > reviewed-candidate.json
python evaluation/tsc/api/replay.py > candidate-results.json
```

Review any differences from the committed labels before interpreting results. The replay checks reference output and dependency lock hashes. Unlocked npm installs can drift. Preserve existing evidence and report any changed inputs separately. The original baseline used the compiler at bd0845d. Use the same harness with that compiler to reproduce it. Both runs used per-revision declaration trees and measure the core, independently of Action provisioning and network availability.

## Observations

The original seven PRs produced zero labelled predictions. Four reviews were incomplete (57.14%). Precision and recall are undefined. In the constructed comparison, the baseline matched 63 of 67 expected sites. Four identical ky.extend calls were missed. Matching repeated calls by stable location recovered those four sites. Three constructed reviews remained incomplete due to additional diagnostics. Do not use this result to make a production claim.
