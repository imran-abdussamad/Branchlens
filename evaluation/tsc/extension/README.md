# Additional compiler sample

Freeze the next four eligible PRs per repository in the same six local pools, in descending pull number order. Exclude the original 200 PRs and 23-pair compiler sample by URL and head. Require 1–350 changed TypeScript lines, changes beyond declarations, root tsconfig.json and package.json at both revisions, and both dependency input hashes already available in the original reference run. No substitutions. Fourteen pairs qualify. This convenience sample favors stable dependency sets and shares some base commits with the earlier sample.

Run the on-disk compiler and review diagnostic differences before any predictions. Use the same scoring rule and preserve every incomplete or unavailable result.
