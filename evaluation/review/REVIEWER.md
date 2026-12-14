# Independent review instructions

Use [the blank form](review.csv). Review each comparison independently. Keep the form and these instructions separate from scanner output, mining metadata and earlier labels. The order is randomized deterministically. Every decision starts blank.

1. Verify the base and head revisions. Check whether the public API, exported types or inherited members changed. Follow the affected code to existing consumers, including tests.
2. In disposable isolated environments prepare each revision's dependencies with scripts disabled. Keep credentials out. Run the same pinned TypeScript 5.9.3 compiler with no emit at both revisions offline. Record the config, dependency evidence and new diagnostics in the reason field. Mark unresolved or ambiguous cases uncertain.
3. Use **broken** for an existing call or member access that compiled at base and now fails due to the change. Duplicate a row for each affected site. Use the head path, one-based call start or member line, and the rule Call compatibility or Removed symbol reference. A newly written invalid call does not qualify.
4. Use **clear** only if the reference is adequate and there are no qualifying sites. Use **uncertain** when evidence is missing. Do not infer correctness from a revert, merge, issue title or passing CI.
5. Record your reviewer identifier and return the completed form privately. Leave the original blank. Resolve disagreements before unblinding any predictions.
