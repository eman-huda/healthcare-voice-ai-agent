"""What clinic staff use to answer requests: python -m clinic.staff --help"""

import argparse
import time
from datetime import datetime

from . import config
from .book import Book, BookingError, doctor_by_id
from .call import owner_message, say_date, say_deadline, say_time
from .notify import send


def show(book: Book) -> str:
    rows = book.waiting()
    if not rows:
        return "Nothing is waiting."
    lines = []
    for r in rows:
        at = datetime.fromisoformat(r["starts_at"])
        lines.append(
            f"{r['id']}: {r['name']} ({r['phone']}), {doctor_by_id(r['doctor_id']).name}, {say_date(at)} at {say_time(at)}. "
            f"Reason: {r['reason'] or 'none given'}. Owner: {r['owner']}. Answer by {say_deadline(r)}."
        )
    return "\n".join(lines)


def decide(book: Book, number: int, confirm: bool, by: str) -> str:
    row = book.decide(number, confirm, by)
    return f"Request {number} is {row['status']} by {row['decided_by']}. Now call the patient to tell them."


def escalate(book: Book, tell=send) -> int:
    """Hand late requests to the backup person. A failed message is tried again next time."""
    late = book.overdue()
    done = 0
    for row in late:
        message = owner_message("LATE: nobody has answered request", row)
        if tell(f"{message} Now with {config.BACKUP_OWNER}."):
            book.mark_escalated(row["id"])
            done += 1
    return done


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m clinic.staff", description="Answer booking requests.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="show requests that are waiting")
    for name in ("confirm", "decline"):
        command = commands.add_parser(name, help=f"{name} a request")
        command.add_argument("number", type=int)
        command.add_argument("--by", required=True, help="your name")
    commands.add_parser("watch", help="check for late requests every minute")
    args = parser.parse_args()

    book = Book()
    try:
        if args.command == "list":
            print(show(book))
        elif args.command == "watch":
            print("Watching for late requests. Press Ctrl+C to stop.")
            while True:
                escalate(book)
                time.sleep(60)
        else:
            print(decide(book, args.number, args.command == "confirm", args.by))
    except BookingError as error:
        raise SystemExit(str(error))
    except KeyboardInterrupt:
        pass
    finally:
        book.close()


if __name__ == "__main__":
    main()
