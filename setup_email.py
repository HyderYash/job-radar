#!/usr/bin/env python3
"""Configure and test Gmail delivery without storing secrets in Git."""
import argparse
import getpass
import sys
from pathlib import Path

from radar.mail import MailSettings, send_mail, save_settings, error_label

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description="Switch Job Radar to Gmail-only delivery")
    parser.add_argument("--recipient", required=True)
    parser.add_argument("--sender", help="Personal Gmail sender; defaults to recipient")
    args = parser.parse_args()
    if not sys.stdin.isatty():
        parser.error("Run interactively so the app password can be entered securely.")
    password = "".join(getpass.getpass("Google app password (hidden): ").split())
    try:
        settings = MailSettings(args.sender or args.recipient, args.recipient, password)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    try:
        send_mail(settings, "JOB RADAR | Email delivery test",
                  "Your Mac mini can send Job Radar alerts through Gmail. No applications were submitted.")
    except Exception as exc:
        print("Email test failed: " + error_label(exc), file=sys.stderr)
        print("Settings not changed. Verify the Gmail address and app password.", file=sys.stderr)
        return 1
    try:
        save_settings(ROOT, settings)
    except OSError:
        print("Test accepted by Gmail, but local settings could not be saved.", file=sys.stderr)
        return 1
    print("Gmail accepted test email. Email-only mode enabled for future scans.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
