"""Durable small-file writes shared by settings, profiles and recovery records."""
import json
import os


def sync_directory(folder):
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def save_text(path, text):
    """Replace path atomically; a power loss leaves the old or the new content."""
    temporary = path.with_suffix('.tmp')
    with temporary.open('w') as out:
        os.chmod(temporary, 0o600)
        out.write(text)
        out.flush()
        os.fsync(out.fileno())
    temporary.replace(path)
    sync_directory(path.parent)


def save_json(path, value):
    save_text(path, json.dumps(value))
