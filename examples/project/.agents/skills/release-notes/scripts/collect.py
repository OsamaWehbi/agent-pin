"""List merged pull requests since the last tag."""

import subprocess

tag = subprocess.run(
    ["git", "describe", "--tags", "--abbrev=0"], capture_output=True, text=True, check=True
).stdout.strip()
log = subprocess.run(
    ["git", "log", f"{tag}..HEAD", "--merges", "--oneline"], capture_output=True, text=True, check=True
)
print(log.stdout)
