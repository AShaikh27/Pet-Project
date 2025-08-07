# healthjobs_crawler.py
"""HealthJobsUK crawler → **Tkinter GUI** with column filters

* Crawls the site for default or CLI keywords.
* Employer whitelist applied *after* parsing.
* Results shown in a scrollable Tkinter window.
* Filter bars (one per column) allow text-based filtering.
"""

from __future__ import annotations

import argparse
import logging
import random
import re
import time
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List
from urllib.parse import urlencode, urljoin

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# GUI
import tkinter as tk
from tkinter import ttk

# ─────────────────────────────────────────────────────────────────────────────
# Whitelist (case-insensitive)
# ─────────────────────────────────────────────────────────────────────────────
APPROVED_EMPLOYERS = {
    s.lower(): None for s in [
        "Great Ormond Street Hospital for Children NHS Foundation Trust",
        "Moorfields Eye Hospital NHS Foundation Trust",
        "North London NHS Foundation Trust",
        "Royal Free London NHS Foundation Trust",
        "Royal National Orthopaedic Hospital NHS Trust",
        "Tavistock and Portman NHS Foundation Trust",
        "University College London Hospitals NHS Foundation Trust",
        "Whittington Health NHS Trust",
        "Barnet, Enfield and Haringey Mental Health NHS Trust",
        "North Middlesex University Hospital NHS Trust",
        "Barking, Havering and Redbridge University Hospitals NHS Trust",
        "Barts Health NHS Trust",
        "East London NHS Foundation Trust",
        "Homerton University Hospital NHS Foundation Trust",
        "North East London NHS Foundation Trust",
        "Central and North West London NHS Foundation Trust",
        "Central London Community Healthcare NHS Trust",
        "Chelsea and Westminster Hospital NHS Foundation Trust",
        "Imperial College Healthcare NHS Trust",
        "London Ambulance Service NHS Trust",
        "London North West University Healthcare NHS Trust",
        "The Hillingdon Hospitals NHS Foundation Trust",
        "West London NHS Trust",
        "Guy’s and St Thomas’ NHS Foundation Trust",
        "King’s College Hospital NHS Foundation Trust",
        "Lewisham and Greenwich NHS Trust",
        "Oxleas NHS Foundation Trust",
        "South London and Maudsley NHS Foundation Trust",
        "Croydon Health Services NHS Trust",
        "Epsom and St Helier University Hospitals NHS Trust",
        "Kingston and Richmond NHS Foundation Trust",
        "The Royal Marsden NHS Foundation Trust",
        "St George’s University Hospitals NHS Foundation Trust",
        "South West London and St George’s Mental Health NHS Trust",
    ]
}

# ─────────────────────────────────────────────────────────────────────────────
# Defaults & constants
# ─────────────────────────────────────────────────────────────────────────────
DEFAULT_KEYWORDS = [
    "FY2",
    "SHO",
    "FY3",
    "Trust grade doctor",
    "Trust grade fellow",
    "Junior clinical fellow",
    "clinical fellow",
]

BASE_URL = "https://www.healthjobsuk.com/job_list/ns"
HEADERS = {"User-Agent": "HealthJobsCrawler/3.1"}
CARD_SELECTOR = "li.hj-job"

GUI_COLS = [
    ("keyword", "Keyword", 90),
    ("title", "Job Title", 260),
    ("grade", "Grade", 180),
    ("employer", "Employer", 260),
    ("location", "Location", 120),
    ("speciality", "Speciality", 160),
]

# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _make_params(q: str, page: int = 1) -> Dict[str, str]:
    p = {
        "JobSearch_q": q,
        "JobSearch_QueryIntegratedSubmit": "Search",
        "_tr": "JobSearch",
        "_ts": "00001",
    }
    if page > 1:
        p["_pg"] = str(page)
    return p


def _session() -> requests.Session:
    s = requests.Session()
    s.headers.update(HEADERS)
    s.mount("https://", HTTPAdapter(max_retries=Retry(total=3, backoff_factor=0.5)))
    return s


def _txt(node):
    return node.get_text(strip=True) if node else ""


def _clean_spec(raw: str) -> str:
    return re.sub(r"^Specialit(y|ies):?\s*", "", raw, flags=re.I)

# ─────────────────────────────────────────────────────────────────────────────
# Parsing + Crawling
# ─────────────────────────────────────────────────────────────────────────────

def parse_results(html: str, keyword: str) -> List[Dict[str, str]]:
    soup = BeautifulSoup(html, "lxml")
    rows: List[Dict[str, str]] = []
    for li in soup.select(CARD_SELECTOR):
        a = li.find("a", href=True)
        if not a:
            continue
        title = _txt(li.select_one("div.hj-jobtitle"))
        if not title:
            continue

        abs_url = urljoin("https://www.healthjobsuk.com", a["href"])
        url_key = abs_url.split("?", 1)[0].lower()

        rows.append({
            "key": url_key,
            "keyword": keyword,
            "title": title,
            "grade": _txt(li.select_one("div.hj-grade")),
            "employer": _txt(li.select_one("div.hj-employername")),
            "location": _txt(li.select_one("div.hj-locationtown")),
            "speciality": _clean_spec(_txt(li.select_one("div.hj-primaryspeciality"))),
            "url": abs_url,
        })
    return rows


def crawl_keyword(sess: requests.Session, kw: str, delay: float):
    page = 1
    seen: set[str] = set()
    while True:
        logging.info("%-22s page %d", kw, page)
        html = sess.get(BASE_URL, params=_make_params(kw, page)).text
        rows = [r for r in parse_results(html, kw) if r["key"] not in seen]
        if not rows:
            break
        for r in rows:
            seen.add(r["key"])
            yield r
        page += 1
        time.sleep(delay + random.uniform(0.2, 0.5))


def crawl(keywords: List[str], delay: float):
    with _session() as s:
        all_seen: set[str] = set()
        for kw in keywords:
            for job in crawl_keyword(s, kw, delay):
                if job["key"] in all_seen:
                    continue
                all_seen.add(job["key"])
                yield job

# ─────────────────────────────────────────────────────────────────────────────
# GUI
# ─────────────────────────────────────────────────────────────────────────────

def show_gui(rows: List[Dict[str, str]]):
    root = tk.Tk()
    root.title("HealthJobsUK Scraper Results")
    root.configure(bg="#1e1e1e")

    style = ttk.Style()
    style.theme_use("default")
    style.configure("Treeview",
                    background="#1e1e1e",
                    foreground="#f0f0f0",
                    fieldbackground="#1e1e1e",
                    font=("Segoe UI", 10))
    style.configure("Treeview.Heading",
                    background="#3c3c3c",
                    foreground="#f0f0f0",
                    font=("Segoe UI", 10, "bold"))

    filters = {}
    filter_frame = ttk.Frame(root)
    filter_frame.pack(fill="x", padx=5, pady=3)

    for i, (key, heading, width) in enumerate(GUI_COLS):
        label = ttk.Label(filter_frame, text=heading)
        label.grid(row=0, column=i)
        ent = ttk.Entry(filter_frame, width=width // 10)
        ent.grid(row=1, column=i, padx=2)
        filters[key] = ent

    tree_frame = ttk.Frame(root, padding=5)
    tree_frame.pack(fill="both", expand=True)

    tree = ttk.Treeview(tree_frame, columns=[c[0] for c in GUI_COLS], show="headings")
    vscroll = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
    hscroll = ttk.Scrollbar(tree_frame, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=vscroll.set, xscrollcommand=hscroll.set)

    for key, heading, width in GUI_COLS:
        tree.heading(key, text=heading)
        tree.column(key, width=width, anchor="w")

    # Zebra striping colors
    tree.tag_configure("even", background="#2a2a2a")
    tree.tag_configure("odd", background="#1e1e1e")
    tree.tag_configure("highlight", background="#444444")

    def refresh(data):
        tree.delete(*tree.get_children())
        for idx, row in enumerate(data):
            values = [row.get(k, "") for k, *_ in GUI_COLS]
            tag = "even" if idx % 2 == 0 else "odd"
            tree.insert("", "end", iid=row["key"], values=values, tags=(tag, row["url"]))

    def apply_filter():
        filtered = rows
        for k, ent in filters.items():
            val = ent.get().strip()
            if not val:
                continue

            is_exclusion = val.startswith("!")
            if is_exclusion:
                val = val[1:]

            patterns = [v.strip() for v in val.split(",") if v.strip()]
            regexes = []
            for pattern in patterns:
                try:
                    regexes.append(re.compile(pattern, flags=re.IGNORECASE))
                except re.error:
                    continue

            def match_any(text):
                return any(r.search(text) for r in regexes)

            if is_exclusion:
                filtered = [r for r in filtered if not match_any(r[k])]
            else:
                filtered = [r for r in filtered if match_any(r[k])]

        refresh(filtered)

    def on_double_click(event):
        item = tree.identify_row(event.y)
        if item:
            url = tree.item(item, "tags")[0]
            webbrowser.open_new_tab(url)

    # Row hover tracking
    current_hover = [None]
    def on_hover(event):
        region = tree.identify("region", event.x, event.y)
        rowid = tree.identify_row(event.y)
        if region == "cell" and rowid:
            if current_hover[0] != rowid:
                if current_hover[0]:
                    tree.item(current_hover[0], tags=tree.item(current_hover[0], "tags")[:-1])
                current_hover[0] = rowid
                tree.item(rowid, tags=tree.item(rowid, "tags") + ("highlight",))

    tree.bind("<Double-1>", on_double_click)
    tree.bind("<Motion>", on_hover)

    tree.pack(fill="both", expand=True, side="left")
    vscroll.pack(fill="y", side="right")
    hscroll.pack(fill="x", side="bottom")

    ttk.Button(root, text="Apply Filter", command=apply_filter).pack(pady=4)

    refresh(rows)
    root.mainloop()


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("keywords", nargs="*", help="Override keyword list")
    ap.add_argument("--delay", type=float, default=1.0)
    ap.add_argument("--debug", action="store_true")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")

    kws = args.keywords or DEFAULT_KEYWORDS
    logging.info("Crawling %d keywords → GUI", len(kws))
    raw = list(crawl(kws, args.delay))
    filtered = [j for j in raw if j["employer"].lower() in APPROVED_EMPLOYERS]
    logging.info("Done. Showing %d/%d filtered rows", len(filtered), len(raw))
    show_gui(filtered)

if __name__ == "__main__":
    main()
