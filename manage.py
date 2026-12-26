"""Local operator commands. Run on the server with the same database and storage."""

import argparse
import json
import os
from pathlib import Path

import studio as s


def main():
    parser = argparse.ArgumentParser()
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("inbox")
    for command in ("show", "quote", "reissue", "revoke", "publish", "support", "hold"):
        p = actions.add_parser(command)
        p.add_argument("reference")
        if command == "quote":
            p.add_argument(
                "amount",
                type=int,
                help="Total in minor currency units including tax and fees",
            )
            p.add_argument("currency")
            p.add_argument("revisions", type=int)
            p.add_argument(
                "terms", type=Path, help="Approved UTF-8 scope and terms document"
            )
        if command == "publish":
            p.add_argument("brand")
            p.add_argument("preview", type=Path)
            p.add_argument("master", type=Path)
            p.add_argument(
                "--qc-approved",
                required=True,
                action="store_true",
                help="Confirm rights, brand, master and visible watermarked review copy",
            )
        if command == "support":
            p.add_argument(
                "status", choices=["OPEN", "WAITING", "RESOLVED", "ESCALATED"]
            )
    args = parser.parse_args()
    s.Base.metadata.create_all(s.engine)
    action = args.action
    ref = getattr(args, "reference", None)
    if action in ("quote", "reissue"):
        token = (
            s.quote(
                ref,
                args.amount,
                args.currency,
                args.terms.read_text(encoding="utf-8"),
                args.revisions,
            )
            if action == "quote"
            else s.rotate(ref)
        )
        print(
            os.getenv("SITE_URL", "http://localhost:3000").rstrip("/")
            + "/#project="
            + token
        )
    elif action == "revoke":
        s.rotate(ref, 0)
    elif action == "publish":
        s.publish(ref, args.brand, args.preview, args.master)
    else:
        with s.transaction() as db:
            if action == "inbox":
                for p in db.scalars(
                    s.select(s.Project).order_by(s.Project.created.desc())
                ):
                    print(
                        p.id,
                        p.state,
                        json.dumps(p.inquiry["brand"]),
                        p.inquiry["kind"],
                        "v" + str(p.version),
                        "changes requested" if p.revision else "",
                        "approved" if p.approved else "",
                    )
                return
            p = s.staff(db, ref)
            if action == "support":
                if p.inquiry["kind"] in ("quote", "call"):
                    raise ValueError("Expected a support ticket")
                p.state = args.status
                s.log(db, p, p.state)
            elif action == "hold":
                p.frozen = True
                p.state = "ESCALATED"
                s.log(db, p, "MANUAL_FREEZE")
            else:
                print(
                    json.dumps(
                        dict(
                            request=p.inquiry,
                            quote=p.offer,
                            brief=p.brief,
                            status=p.state,
                        ),
                        indent=2,
                    )
                )
                for event in db.scalars(
                    s.select(s.Event).filter_by(project=ref).order_by(s.Event.created)
                ):
                    print(event.created, event.kind, json.dumps(event.detail))


if __name__ == "__main__":
    main()
