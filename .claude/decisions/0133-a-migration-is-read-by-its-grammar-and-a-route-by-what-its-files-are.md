---
title: A migration is read by the grammar of its text, and a merge's route by what its files are
paths: plugin/lib/claude_bestpractice/sqlscan.py, plugin/lib/claude_bestpractice/mergecheck.py, plugin/lib/claude_bestpractice/projectfiles.py, plugin/lib/claude_bestpractice/testcount.py, plugin/bin/pre-tool
date: 2026-11-30
---

## Decision
**`sqlscan` reads a migration by its grammar**: SQL as Postgres lexes it (`''`/`E''` strings,
`$tag$` bodies, `--` and nested `/* */`, quoted names, `;` tokens); Python by `ast`, literals
joined as Python joins them, `downgrade()`, `reverse_sql`/`reverse_code` and bare strings out;
other code by its quotes, heredocs and comments; prose not at all. Token sequences find schema loss
(DROP TABLE/VIEW/MATERIALIZED VIEW/SCHEMA/DATABASE, TRUNCATE of a table, ALTER TABLE actions that
drop, retype or rename a column) and DELETE/UPDATE with no WHERE at their own depth. A `DO` body
and `EXECUTE`'s strings run now, a function's body does not. **A change adds the file after it
less the file before it**: Write/Edit against the disk, a merge against its merge base, a shell
line by its heredocs and words. 0120's semantics stand.
**The route's logic is all but tests (`testcount.a_test_path`, TODO 0047), prose, data tables and
SVG by extension, lock files, maps and snapshots by their tools' names, and what `.gitattributes`
(`linguist-generated`/`-vendored`) or the opening comments (`@generated`, `DO NOT EDIT`/`MODIFY`)
call generated**; no directory name counts. **Every `conftest.py` decides green.** **Risky paths
are a heuristic, said in code**: whole words of the path against a list, `security`, `session`,
`middleware`, `wallet` added. **A verdict is the last one on a line of its own outside a quote
or fence**. Revises 0120's route and 0125's "last `VERDICT`".
Card 0196 (#520): `linguist-documentation` leaves a file out too, and `.jsonl`/`.ndjson` are data tables.
A refusal names the attribute only for a data file among its biggest (decision 0014), and a pull
request whose own `.gitattributes` change leaves out a file it changes takes the full path.
A data file is a record below the root, no config by name (`package*.json`, `pom.xml`, `.vscode/`, …),
and a git with no `check-attr --source` (before 2.40) takes the full path for any `.gitattributes` change.

## Why
> в целом в плагине не должно быть костыля

Regexes passed `ALTER TABLE public.users DROP email` and `DROP MATERIALIZED VIEW`, merged
`DELETE FROM users /* WHERE id=1 */`, held an UPDATE in two literals, refused fuddy's 0116 for a
trigger function's TRUNCATE. On fuddy's 247 migrations: write gate 10 files to 11 (0116 out, 0039
and 0046 in), notes 73 to 79. The route counted 0 under `gen/`, `build/`, `dist/`, `doc/`; on
1,230 merged fuddy changes risky words fire on 30% (27% before). Two of four real reviewer replies
list files after their verdict, so it is not read as the last line.

## Rejected
- **knex's `dropColumn`, Rails' `remove_column`.** Their `down` halves need a JS or Ruby parser.
- **A header in any case.** "Do not edit this without …" in a hand-written file is a note.

## Cost accepted
An unparseable Python migration finds nothing until it parses; a function body that drops is not
read; a conftest fixture edit waits for `+merge`; a plain-line draft verdict counts if last.
