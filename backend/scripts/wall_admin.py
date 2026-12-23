"""Review the public dedications from the server's shell (no token needed: you are on the machine).

    docker compose exec api python scripts/wall_admin.py list            # hidden after reports, waiting for review
    docker compose exec api python scripts/wall_admin.py list reported   # every reported one, most reported first
    docker compose exec api python scripts/wall_admin.py restore <id>    # back on the page; reports no longer hide it
    docker compose exec api python scripts/wall_admin.py hide <id>
    docker compose exec api python scripts/wall_admin.py remove <id>     # deleted for good, with its voice
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import wall  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) >= 1 and argv[0] == "list":
        status = argv[1] if len(argv) > 1 else "hidden"
        for d in wall.review(None if status == "reported" else status):
            text = " / ".join(" ... ".join(v) for v in d["verses"][:2])
            print(f'{d["id"]}  [{d["status"]}, {d["reports"]} reports]  إلى {d["to"]}'
                  f'{" من " + d["from"] if d["from"] else ""}: {d["message"]} | {text}')
        return 0
    if len(argv) == 2 and argv[0] in ("remove", "hide", "restore"):
        ok = wall.moderate(argv[1], argv[0])
        print("done" if ok else "not found")
        return 0 if ok else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
