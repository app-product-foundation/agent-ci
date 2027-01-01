import subprocess


def changed_files(base, head):
    output = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "-z", f"{base}...{head}"], check=True, capture_output=True, text=True
    ).stdout
    return [path for path in output.split("\0") if path]
