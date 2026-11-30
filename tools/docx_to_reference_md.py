#!/usr/bin/env python3
"""Convert a .docx reference into Lexo's marked Markdown format.

Pages are taken only from explicit Word page breaks. If the document has none,
the script refuses to guess and asks for a marked .md instead.

Usage:
    python tools/docx_to_reference_md.py book.docx
    python tools/docx_to_reference_md.py book.docx -o book_reference.md
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from lexo.proofread.reference import ReferenceFormatError, load_reference


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("docx", type=Path, help="Source .docx with explicit page breaks")
    parser.add_argument("-o", "--out", type=Path, help="Output .md (default: next to source)")
    args = parser.parse_args(argv)

    if args.docx.suffix.lower() != ".docx":
        parser.error("input must be a .docx file")
    try:
        reference = load_reference(args.docx)
    except (OSError, ReferenceFormatError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    out = args.out or args.docx.with_name(f"{args.docx.stem}_reference.md")
    blocks = [f"## Page {page.number}\n\n{page.text}" for page in reference.pages]
    out.write_text("\n\n".join(blocks).rstrip() + "\n", encoding="utf-8")
    print(f"wrote {out} ({len(reference.pages)} pages)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
