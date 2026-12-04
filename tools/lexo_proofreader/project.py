"""Project state, atomic auto-save persistence (.lexoproof.json), and recent projects registry."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from platformdirs import user_config_dir

PROJECT_EXTENSION = ".lexoproof.json"
PROJECT_VERSION = 1
MAX_RECENT_PROJECTS = 20

_MYANMAR_DIGITS = str.maketrans("0123456789", "၀၁၂၃၄၅၆၇၈၉")

PAGE_NUM_STYLES = ("myanmar", "arabic")
PAGE_NUM_POSITIONS = (
    "header_center",
    "footer_center",
    "header_outer",
    "footer_outer",
    "none",
)


def format_page_number(number: int, style: str = "myanmar") -> str:
    """Format a positive page number in Myanmar or Arabic numerals."""
    raw = str(number)
    return raw.translate(_MYANMAR_DIGITS) if style == "myanmar" else raw


@dataclass
class PageNumberingConfig:
    """Book page numbering rules (PDF offset -> printed page sequence)."""

    enabled: bool = False
    start_pdf_page: int = 1  # 1-based PDF page where printed numbering begins (e.g., 23)
    start_number: int = 1  # Printed number at start_pdf_page (e.g., 1)
    style: str = "myanmar"  # "myanmar" or "arabic"
    position: str = "header_center"  # header/footer center or outer, or none

    def printed_number_for(self, pdf_page_1based: int) -> int | None:
        if not self.enabled or pdf_page_1based < self.start_pdf_page:
            return None
        return self.start_number + (pdf_page_1based - self.start_pdf_page)

    def formatted_for(self, pdf_page_1based: int) -> str | None:
        num = self.printed_number_for(pdf_page_1based)
        if num is None:
            return None
        return format_page_number(num, self.style)

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "start_pdf_page": self.start_pdf_page,
            "start_number": self.start_number,
            "style": self.style,
            "position": self.position,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> PageNumberingConfig:
        if not isinstance(data, dict):
            return cls()
        style = str(data.get("style", "myanmar"))
        if style not in PAGE_NUM_STYLES:
            style = "myanmar"
        pos = str(data.get("position", "header_center"))
        if pos not in PAGE_NUM_POSITIONS:
            pos = "header_center"
        return cls(
            enabled=bool(data.get("enabled", False)),
            start_pdf_page=max(1, int(data.get("start_pdf_page", 1))),
            start_number=max(1, int(data.get("start_number", 1))),
            style=style,
            position=pos,
        )


@dataclass
class PageState:
    """Editable rich-text state for a single 1-based page slot."""

    html: str = ""
    done: bool = False
    hide_page_number: bool = False
    pdf_page: int | None = None  # 1-based PDF page index, or None for an inserted page
    image_path: str = ""  # Optional attached phone photo (.jpg/.png) for inserted pages
    excluded: bool = False  # True if skipped/excluded duplicate scan page
    chapter_title: str = ""  # Non-empty marks a chapter start & running Word header title

    @property
    def is_inserted(self) -> bool:
        return self.pdf_page is None


@dataclass(frozen=True)
class RecentProjectEntry:
    """Metadata for a recently opened/saved project shown in the Projects manager."""

    project_path: str
    name: str
    pdf_path: str
    page_count: int
    done_count: int
    current_page: int  # 0-based
    updated_at: str

    def exists(self) -> bool:
        return Path(self.project_path).is_file()

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_path": self.project_path,
            "name": self.name,
            "pdf_path": self.pdf_path,
            "page_count": self.page_count,
            "done_count": self.done_count,
            "current_page": self.current_page,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RecentProjectEntry | None:
        raw_path = data.get("project_path")
        if not raw_path:
            return None
        path = Path(str(raw_path))
        return cls(
            project_path=str(raw_path),
            name=str(data.get("name") or path.name.removesuffix(PROJECT_EXTENSION)),
            pdf_path=str(data.get("pdf_path", "")),
            page_count=int(data.get("page_count", 0)),
            done_count=int(data.get("done_count", 0)),
            current_page=int(data.get("current_page", 0)),
            updated_at=str(data.get("updated_at", "")),
        )


@dataclass
class ProofreadProject:
    """Full proofreading session linking a PDF and OCR text."""

    pdf_path: str
    ocr_path: str
    page_count: int
    current_page: int = 0  # 0-based index
    default_font: str = "Pyidaungsu"
    default_font_size: float = 12.0
    numbering: PageNumberingConfig = field(default_factory=PageNumberingConfig)
    pages: dict[int, PageState] = field(default_factory=dict)  # 1-based page -> PageState
    project_path: Path | None = None
    updated_at: str = ""

    def display_name(self) -> str:
        if self.project_path is not None:
            name = self.project_path.name
            if name.endswith(PROJECT_EXTENSION):
                return name[: -len(PROJECT_EXTENSION)]
            return self.project_path.stem
        if self.pdf_path:
            return Path(self.pdf_path).stem or "Untitled"
        if self.ocr_path:
            return Path(self.ocr_path).stem or "Untitled"
        return "Untitled"

    def page_state(self, page_index_0: int) -> PageState:
        """Return (and ensure) PageState for a 0-based slot index."""
        slot_num = page_index_0 + 1
        if slot_num not in self.pages:
            self.pages[slot_num] = PageState(pdf_page=slot_num)
        return self.pages[slot_num]

    def ensure_initialized(self, pdf_page_count: int) -> None:
        """Ensure slot count covers all PDF pages while preserving any inserted pages."""
        if not self.pages:
            for num in range(1, pdf_page_count + 1):
                self.pages[num] = PageState(pdf_page=num)
            self.page_count = pdf_page_count
            return
        self.page_count = max(self.page_count, len(self.pages), max(self.pages.keys(), default=0))

    def insert_page(
        self,
        insert_index_0: int,
        *,
        html: str = "",
        image_path: str = "",
    ) -> int:
        """Insert a new virtual/missing page at 0-based slot index; return new 0-based index."""
        total = max(self.page_count, max(self.pages.keys(), default=0))
        insert_index_0 = max(0, min(insert_index_0, total))
        insert_slot = insert_index_0 + 1

        new_pages: dict[int, PageState] = {}
        for slot in range(1, total + 1):
            state = self.pages.get(slot, PageState(pdf_page=slot))
            if slot < insert_slot:
                new_pages[slot] = state
            else:
                new_pages[slot + 1] = state

        new_pages[insert_slot] = PageState(
            html=html,
            done=False,
            hide_page_number=False,
            pdf_page=None,
            image_path=image_path,
            excluded=False,
        )
        self.pages = new_pages
        self.page_count = total + 1
        return insert_index_0

    def delete_page(self, slot_index_0: int) -> bool:
        """Delete any page slot (PDF-backed or inserted) from the project.

        Does not modify the source PDF file on disk. Refuses to delete the last remaining page.
        """
        total = max(self.page_count, max(self.pages.keys(), default=0))
        if total <= 1:
            return False
        slot = slot_index_0 + 1
        if slot < 1 or slot > total:
            return False

        new_pages: dict[int, PageState] = {}
        for cur in range(1, total + 1):
            if cur == slot:
                continue
            target_slot = cur if cur < slot else cur - 1
            new_pages[target_slot] = self.pages.get(cur, PageState(pdf_page=cur))

        self.pages = new_pages
        self.page_count = total - 1
        if self.current_page >= self.page_count:
            self.current_page = max(0, self.page_count - 1)
        return True

    def delete_inserted_page(self, slot_index_0: int) -> bool:
        """Delete an inserted page at 0-based slot index. Refuses to delete PDF-backed pages."""
        slot = slot_index_0 + 1
        state = self.pages.get(slot)
        if state is None or not state.is_inserted:
            return False
        return self.delete_page(slot_index_0)

    def shift_text_up(self, slot_index_0: int, *, blank_html: str = "") -> int:
        """Delete text at slot_index_0 and pull all subsequent pages' text up by 1 slot.

        PDF pages on the left stay fixed; only the editable text/HTML shifts up so
        extra/misaligned OCR or Word pages snap back into sync with the PDF.
        Returns the number of subsequent pages shifted.
        """
        total = max(self.page_count, max(self.pages.keys(), default=0))
        slot = slot_index_0 + 1
        if slot < 1 or slot > total:
            return 0
        for s in range(slot, total):
            cur_state = self.page_state(s - 1)
            next_state = self.page_state(s)
            cur_state.html = next_state.html
        self.page_state(total - 1).html = blank_html
        return max(0, total - slot)

    def shift_text_down(self, slot_index_0: int, *, blank_html: str = "") -> int:
        """Insert a blank text page at slot_index_0 and push subsequent text down by 1 slot.

        PDF pages on the left stay fixed; if the last slot has non-empty text, a trailing
        overflow slot is added so no text at the end of the book is lost.
        """
        total = max(self.page_count, max(self.pages.keys(), default=0))
        slot = slot_index_0 + 1
        if slot < 1 or slot > total:
            return 0

        last_html = self.page_state(total - 1).html
        has_last_text = bool(last_html and last_html.strip() != blank_html.strip())
        if has_last_text:
            total += 1
            self.pages[total] = PageState(html=blank_html, pdf_page=None)
            self.page_count = total

        for s in range(total, slot, -1):
            target_state = self.page_state(s - 1)
            prev_state = self.page_state(s - 2)
            target_state.html = prev_state.html
        self.page_state(slot - 1).html = blank_html
        return max(0, total - slot)

    def numbering_start_slot(self, cfg: PageNumberingConfig | None = None) -> int | None:
        """Return 1-based slot index where printed page numbering begins."""
        num_cfg = cfg if cfg is not None else self.numbering
        if not num_cfg.enabled:
            return None
        total = max(self.page_count, max(self.pages.keys(), default=0))
        # Match by original PDF page number first so inserting pages before start_pdf_page
        # never shifts where Printed Page 1 starts!
        for slot in range(1, total + 1):
            state = self.pages.get(slot)
            if state is not None and state.pdf_page == num_cfg.start_pdf_page:
                return slot
        if 1 <= num_cfg.start_pdf_page <= total:
            return num_cfg.start_pdf_page
        return None

    def printed_numbers_by_slot(
        self, cfg: PageNumberingConfig | None = None
    ) -> dict[int, int | None]:
        """Compute 1-based slot -> printed page number, skipping excluded duplicate pages."""
        num_cfg = cfg if cfg is not None else self.numbering
        total = max(self.page_count, max(self.pages.keys(), default=0))
        start_slot = self.numbering_start_slot(num_cfg)
        result: dict[int, int | None] = {}
        if start_slot is None:
            for slot in range(1, total + 1):
                result[slot] = None
            return result

        counter = num_cfg.start_number
        for slot in range(1, total + 1):
            if slot < start_slot:
                result[slot] = None
                continue
            state = self.pages.get(slot)
            if state is not None and state.excluded:
                result[slot] = None
                continue
            result[slot] = counter
            counter += 1
        return result

    def printed_number_for_slot(
        self, slot_index_0: int, cfg: PageNumberingConfig | None = None
    ) -> int | None:
        return self.printed_numbers_by_slot(cfg).get(slot_index_0 + 1)

    def formatted_number_for_slot(
        self, slot_index_0: int, cfg: PageNumberingConfig | None = None
    ) -> str | None:
        num_cfg = cfg if cfg is not None else self.numbering
        num = self.printed_number_for_slot(slot_index_0, num_cfg)
        if num is None:
            return None
        return format_page_number(num, num_cfg.style)

    def done_count(self) -> int:
        return sum(1 for p in self.pages.values() if p.done and not p.excluded)

    def excluded_count(self) -> int:
        return sum(1 for p in self.pages.values() if p.excluded)

    def active_page_count(self) -> int:
        total = max(self.page_count, max(self.pages.keys(), default=0))
        return max(0, total - self.excluded_count())

    def hidden_page_number_count(self) -> int:
        return sum(
            1 for p in self.pages.values() if p.hide_page_number and not p.excluded
        )

    def chapters(self) -> list[tuple[int, str]]:
        """Return ordered list of (1-based slot, chapter_title) for all marked chapter starts."""
        total = max(self.page_count, max(self.pages.keys(), default=0))
        result: list[tuple[int, str]] = []
        for slot in range(1, total + 1):
            state = self.pages.get(slot)
            if state is not None and not state.excluded and state.chapter_title.strip():
                result.append((slot, state.chapter_title.strip()))
        return result

    def active_chapter_by_slot(self) -> dict[int, str]:
        """Map each 1-based slot -> active running chapter title (empty before first chapter)."""
        total = max(self.page_count, max(self.pages.keys(), default=0))
        active = ""
        result: dict[int, str] = {}
        for slot in range(1, total + 1):
            state = self.pages.get(slot)
            if state is not None and not state.excluded and state.chapter_title.strip():
                active = state.chapter_title.strip()
            result[slot] = active
        return result

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": PROJECT_VERSION,
            "pdf_path": self.pdf_path,
            "ocr_path": self.ocr_path,
            "page_count": self.page_count,
            "current_page": self.current_page,
            "default_font": self.default_font,
            "default_font_size": self.default_font_size,
            "numbering": self.numbering.to_dict(),
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "pages": {
                str(num): {
                    "html": state.html,
                    "done": state.done,
                    "hide_page_number": state.hide_page_number,
                    "pdf_page": state.pdf_page,
                    "image_path": state.image_path,
                    "excluded": state.excluded,
                    "chapter_title": state.chapter_title,
                }
                for num, state in sorted(self.pages.items())
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], project_path: Path | None = None) -> ProofreadProject:
        raw_pages = data.get("pages", {})
        pages: dict[int, PageState] = {}
        for key, val in raw_pages.items():
            try:
                num = int(key)
            except (TypeError, ValueError):
                continue
            if isinstance(val, dict):
                # Backward compatibility: v1 projects without "pdf_page" key default to slot num
                if "pdf_page" in val:
                    raw_pdf_page = val.get("pdf_page")
                    pdf_page = int(raw_pdf_page) if raw_pdf_page is not None else None
                else:
                    pdf_page = num
                pages[num] = PageState(
                    html=str(val.get("html", "")),
                    done=bool(val.get("done", False)),
                    hide_page_number=bool(val.get("hide_page_number", False)),
                    pdf_page=pdf_page,
                    image_path=str(val.get("image_path", "")),
                    excluded=bool(val.get("excluded", False)),
                    chapter_title=str(val.get("chapter_title", "")),
                )
        return cls(
            pdf_path=str(data.get("pdf_path", "")),
            ocr_path=str(data.get("ocr_path", "")),
            page_count=int(data.get("page_count", len(pages))),
            current_page=int(data.get("current_page", 0)),
            default_font=str(data.get("default_font", "Pyidaungsu")),
            default_font_size=float(data.get("default_font_size", 12.0)),
            numbering=PageNumberingConfig.from_dict(data.get("numbering")),
            pages=pages,
            project_path=project_path,
            updated_at=str(data.get("updated_at", "")),
        )

    def save(self, target_path: Path | None = None) -> Path:
        """Atomically save the project JSON file and update recent projects."""
        path = target_path or self.project_path
        if path is None:
            base = Path(self.pdf_path) if self.pdf_path else Path(self.ocr_path)
            path = base.with_name(f"{base.stem}{PROJECT_EXTENSION}")
        self.project_path = path
        path.parent.mkdir(parents=True, exist_ok=True)

        now_iso = datetime.now().isoformat(timespec="seconds")
        data = self.to_dict()
        data["updated_at"] = now_iso

        payload = json.dumps(data, ensure_ascii=False, indent=2)
        tmp_path = path.with_name(f"{path.name}.tmp")
        tmp_path.write_text(payload, encoding="utf-8")
        os.replace(tmp_path, path)
        self.updated_at = datetime.now().strftime("%H:%M:%S")
        record_recent_project(self, path, updated_at=now_iso)
        return path

    @classmethod
    def load(cls, path: Path) -> ProofreadProject:
        data = json.loads(path.read_text(encoding="utf-8"))
        project = cls.from_dict(data, project_path=path)
        record_recent_project(
            project,
            path,
            updated_at=project.updated_at or datetime.now().isoformat(timespec="seconds"),
        )
        return project


def _app_state_file() -> Path:
    cfg_dir = Path(user_config_dir("LexoProofreader", appauthor=False))
    cfg_dir.mkdir(parents=True, exist_ok=True)
    return cfg_dir / "state.json"


def _read_state() -> dict[str, Any]:
    try:
        state_file = _app_state_file()
        if not state_file.exists():
            return {}
        data = json.loads(state_file.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _write_state(data: dict[str, Any]) -> None:
    try:
        state_file = _app_state_file()
        state_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def record_recent_project(
    project: ProofreadProject,
    project_path: Path,
    *,
    updated_at: str | None = None,
) -> None:
    """Record a project at the top of the recent projects list and as last_project."""
    resolved = str(project_path.resolve())
    state = _read_state()

    entry = RecentProjectEntry(
        project_path=resolved,
        name=project.display_name(),
        pdf_path=project.pdf_path,
        page_count=project.page_count,
        done_count=project.done_count(),
        current_page=project.current_page,
        updated_at=updated_at or datetime.now().isoformat(timespec="seconds"),
    )

    existing_raw = state.get("recent_projects", [])
    entries: list[dict[str, Any]] = [entry.to_dict()]
    if isinstance(existing_raw, list):
        for item in existing_raw:
            if not isinstance(item, dict):
                continue
            if str(item.get("project_path", "")).lower() == resolved.lower():
                continue
            entries.append(item)
            if len(entries) >= MAX_RECENT_PROJECTS:
                break

    state["last_project"] = resolved
    state["recent_projects"] = entries
    _write_state(state)


def load_recent_projects(*, only_existing: bool = False) -> list[RecentProjectEntry]:
    """Return recent projects ordered most-recent first."""
    state = _read_state()
    raw_list = state.get("recent_projects", [])
    result: list[RecentProjectEntry] = []
    if isinstance(raw_list, list):
        for item in raw_list:
            if not isinstance(item, dict):
                continue
            entry = RecentProjectEntry.from_dict(item)
            if entry is None:
                continue
            if only_existing and not entry.exists():
                continue
            result.append(entry)
    return result


def remove_recent_project(project_path: str) -> None:
    """Remove a project entry from the recent projects list."""
    state = _read_state()
    raw_list = state.get("recent_projects", [])
    if isinstance(raw_list, list):
        state["recent_projects"] = [
            item
            for item in raw_list
            if isinstance(item, dict)
            and str(item.get("project_path", "")).lower() != project_path.lower()
        ]
    if str(state.get("last_project", "")).lower() == project_path.lower():
        remaining = state.get("recent_projects", [])
        state["last_project"] = remaining[0]["project_path"] if remaining else ""
    _write_state(state)


def save_last_project_path(project_path: Path) -> None:
    state = _read_state()
    state["last_project"] = str(project_path.resolve())
    _write_state(state)


def load_last_project_path() -> Path | None:
    state = _read_state()
    raw = state.get("last_project")
    if not raw:
        return None
    path = Path(str(raw))
    return path if path.exists() else None
