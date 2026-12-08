---
trigger: always_on
---

# Token Efficiency & Accuracy

- **Search before reading:** Use `git grep` / `rg` to locate exact lines, then read only the relevant slice (≤150 lines) instead of whole files.
- **Batch independent calls:** Run independent reads or searches in parallel in a single turn.
- **Keep edits minimal:** Change only what is required; avoid unnecessary refactors or re-reading unchanged code.
- **Verify precisely:** Run the narrowest relevant test class/command first before broader suites.
- **Be concise:** Give direct, accurate answers without filler or repeating tool output.
