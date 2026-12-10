---
name: test-ripgrep-comparison
description: Testing context for the small grep and ripgrep comparison tutorial.
---

Run the tutorial in an empty directory on Ubuntu. Installation is part of the
tutorial, not a prerequisite to prepare on its behalf. A previously installed
ripgrep may cause apt to report that it is already the newest version; this is
acceptable for a rerun but does not demonstrate a fresh installation.

Exact package versions, apt progress, search timing, and whitespace around the
line count may vary. Either tool may be faster. The two sorted search outputs
must be identical and contain 100 matching lines. No timing threshold applies.
