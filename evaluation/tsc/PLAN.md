# Prospective compiler check

Freeze 23 previously unscored PRs before either pipeline runs. Use the existing local pool of small TypeScript changes (up to 350 changed TypeScript lines, fetched from the latest 75 pull refs per library at pool creation). Within consola, defu, ky, mitt, ofetch and p-queue, take up to four highest PR numbers with changed non-declaration .ts or .tsx files and root package.json and tsconfig.json at both snapshots. Exclude prior PRs and head SHAs in the 200-case manifest. Mitt has only three eligible pairs. This is a convenience sample, not a random population estimate.

No substitutions. Report BranchLens incomplete or failed scans over all 23, both without declarations and with sandbox-prepared per-revision declarations. Report installation and reference compiler failures separately. Do not score failed reference runs as clean negatives.

Run a real tsc --noEmit for both disk snapshots and subtract pre-existing diagnostics. Review new diagnostics for broken pre-existing callers or removed references before reading BranchLens predictions. Use exact path, caller start line and rule. Report limitations of incomplete dependency resolution. Require at least 20 labelled predictions and a two-sided 95% Wilson lower bound strictly above 90% for precision. Labels from previous development experiments remain separate.
