#!/usr/bin/env python3
"""imap_test.py - uji login IMAP gmail (FO)."""
import imaplib, sys
email = sys.argv[1] if len(sys.argv) > 1 else "dodykurniawan7590@gmail.com"
pw = sys.argv[2] if len(sys.argv) > 2 else "REDACTED_PW"
try:
    m = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=30)
    r, d = m.login(email, pw)
    print("LOGIN OK:", r, d)
    r, boxes = m.list()
    print("boxes:", len(boxes or []))
    m.select("INBOX")
    r, data = m.search(None, "ALL")
    print("INBOX total:", data[0][:100] if data and data[0] else "0")
    m.logout()
except Exception as e:
    print("IMAP GAGAL:", type(e).__name__, str(e)[:250])
