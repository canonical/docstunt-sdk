# Compare searches with grep and ripgrep

This tutorial installs ripgrep on Ubuntu and compares equivalent recursive
searches. Run each command in order from an empty working directory. You need
network access, Python 3, GNU grep, and permission to use `sudo`.

## 1. Install ripgrep

```bash
sudo apt-get update
sudo apt-get install -y ripgrep
rg --version
```

The version command should identify ripgrep; the exact version may vary.

## 2. Generate repeatable input

```bash
python3 - <<'PY'
from pathlib import Path
root = Path("search-data")
root.mkdir()
for number in range(100):
    lines = [f"record {line:04d} file {number:03d}\n" for line in range(1000)]
    lines[500] = "needle: tutorial-test\n"
    (root / f"file-{number:03d}.txt").write_text("".join(lines))
print("Created 100 files, each containing one matching line.")
PY
```

Expected output:

```text
Created 100 files, each containing one matching line.
```

## 3. Search and compare results

```bash
LC_ALL=C grep -rFn -- 'needle: tutorial-test' search-data | LC_ALL=C sort > grep-results.txt
LC_ALL=C rg --no-config --color never --no-heading -n -F -- 'needle: tutorial-test' search-data | LC_ALL=C sort > rg-results.txt
diff -u grep-results.txt rg-results.txt
wc -l < rg-results.txt
```

`diff` should print nothing and exit successfully. The count should be `100`.

## 4. Compare timings

```bash
python3 - <<'PY'
import subprocess
import time
commands = {
    "grep": ["grep", "-rFn", "--", "needle: tutorial-test", "search-data"],
    "rg": ["rg", "--no-config", "--color", "never", "--no-heading", "-n", "-F", "--", "needle: tutorial-test", "search-data"],
}
for name, command in commands.items():
    start = time.perf_counter()
    for _ in range(5):
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
    print(f"{name}: {time.perf_counter() - start:.6f} seconds for 5 searches")
PY
```

Expect two nonnegative durations. Neither tool is guaranteed to be faster:
caching, process startup overhead, and machine load affect this small example.
The result-equivalence check, not the relative timing, determines correctness.
