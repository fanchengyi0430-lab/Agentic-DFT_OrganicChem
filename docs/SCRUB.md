# Scrub before a commit or release

Maintainers use the scrub to find credentials and private research or site details before they leave the checkout. Keep the private term list outside the repository. Use a UTF-8 text file with one literal term per line. Include project names, cluster and host names, logins, partition names and people's names.

Run these commands from the checkout, substituting the path to the private list for FILE.

- Before each commit, run `dft dev scrub --terms FILE`. It searches tracked files and new files that Git does not ignore. If a tracked file has further edits on disk, it also checks the staged copy. The search ignores case.
- Before a release and before making the repository public, run `dft dev scrub --terms FILE --history` in a full clone. This also searches the message of every commit and each distinct file version reachable from HEAD.

A hit gives the file or commit, the matching line, and the term's line number in FILE. Built-in checks on tracked files report a pattern name for a private key header, an email address, a home directory or a Slurm submission number. The command exits with status 1 on a hit. It omits matching text and redacts a path that contains private data.

Inspect each hit locally. Remove private data and rerun the scrub. If it reached a commit, rewrite the affected history before any push and repeat the history scrub. For an intentional built-in match, document the path and line, pattern and reason in `docs/SCRUB-ALLOW.txt`. Record the scrub result and the commit it was run on in the release record.
