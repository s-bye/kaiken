# Code style

- Python 3.12+.
- SQL: plain SQL in code, parameters via `%s` / `%(name)s`; never concatenate values. No ORM (D-003).
- Parser: pure functions without DB or network. A new push format = a rule + an example test.
  After the move to `rules/*.toml` (D-015) rules live only in toml, and regexes must be RE2-compatible.
- Language: identifiers, comments and docs are English. User-facing strings (UI, API error messages),
  category names and bank keywords in the parser stay Russian/Kyrgyz — they are product data.
- A comment explains "why", not "what". Reference D-NNN when the code relies on a decision.
- Frontend: vanilla JS without a build step until the Mini App (R-015).
