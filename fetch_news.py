"""
Fetches top tech stories from Hacker News, reads each article, summarizes it,
and builds a polished PDF (no links shown) that's emailed to you.
Run with: python fetch_news.py
"""

import os
import re
import smtplib
import requests
import trafilatura
from collections import Counter
from datetime import date
from email.message import EmailMessage
from fpdf import FPDF

NUM_STORIES = 8
FEATURED_COUNT = 2  # how many get the full in-depth paragraph
HN_TOP_URL = "https://hacker-news.firebaseio.com/v0/topstories.json"
HN_ITEM_URL = "https://hacker-news.firebaseio.com/v0/item/{}.json"

STOPWORDS = set("""a an the and or but if then so to of in on for with as at by from is are
was were be been being this that these those it its his her their our your my i you he she
we they not no do does did can could will would should may might just also very more most
other than into over under about after before between out up down said says""".split())


# ---------- Fetch stories ----------

def get_top_stories(n=NUM_STORIES):
    ids = requests.get(HN_TOP_URL, timeout=10).json()[:n]
    stories = []
    for story_id in ids:
        item = requests.get(HN_ITEM_URL.format(story_id), timeout=10).json()
        if not item:
            continue
        stories.append({
            "title": item.get("title", "Untitled"),
            "url": item.get("url"),
            "score": item.get("score", 0),
            "comments": item.get("descendants", 0),
        })
    return stories


def get_article_text(url):
    if not url:
        return None
    try:
        downloaded = trafilatura.fetch_url(url)
        if not downloaded:
            return None
        return trafilatura.extract(downloaded)
    except Exception:
        return None


# ---------- Summarization (no external AI, pure Python) ----------

def summarize(text, num_sentences):
    if not text:
        return None
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    sentences = [s.strip() for s in sentences if len(s.strip()) > 25]
    if len(sentences) <= num_sentences:
        return " ".join(sentences) if sentences else None

    words = re.findall(r"[a-zA-Z']+", text.lower())
    freq = Counter(w for w in words if w not in STOPWORDS and len(w) > 2)
    if not freq:
        return " ".join(sentences[:num_sentences])
    peak = max(freq.values())
    for w in freq:
        freq[w] /= peak

    scored = []
    for i, s in enumerate(sentences):
        sw = re.findall(r"[a-zA-Z']+", s.lower())
        score = sum(freq.get(w, 0) for w in sw) + (len(sentences) - i) * 0.01
        scored.append((score, i, s))

    chosen = sorted(scored, key=lambda x: -x[0])[:num_sentences]
    chosen.sort(key=lambda x: x[1])
    return " ".join(s for _, _, s in chosen)


def build_blurb(story, is_featured):
    text = get_article_text(story["url"])
    n = 6 if is_featured else 2
    summary = summarize(text, n)
    if summary:
        return summary
    # fallback when the article can't be fetched or parsed
    return (f"This story is generating significant discussion on Hacker News "
            f"({story['score']} points, {story['comments']} comments), "
            f"though the full article text couldn't be retrieved automatically.")


def clean_text(text):
    replacements = {
        "\u2014": "-", "\u2013": "-", "\u2018": "'", "\u2019": "'",
        "\u201c": '"', "\u201d": '"', "\u2026": "...",
    }
    for bad, good in replacements.items():
        text = text.replace(bad, good)
    return text.encode("latin-1", errors="replace").decode("latin-1")


# ---------- PDF building ----------

NAVY = (24, 32, 56)
ACCENT = (232, 93, 4)
GOLD = (198, 148, 40)
DARK = (30, 30, 35)
GRAY = (115, 115, 125)
CARD_BG = (247, 247, 250)
LIGHT_LINE = (225, 225, 232)


class NewsPDF(FPDF):
    def footer(self):
        self.set_y(-15)
        self.set_draw_color(*LIGHT_LINE)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(*GRAY)
        self.cell(0, 10, f"Curated from Hacker News  -  Page {self.page_no()}", align="C")


def draw_gradient_header(pdf, height=42):
    steps = height * 2
    for i in range(steps):
        t = i / steps
        r = int(NAVY[0] + (ACCENT[0] - NAVY[0]) * t * 0.6)
        g = int(NAVY[1] + (ACCENT[1] - NAVY[1]) * t * 0.6)
        b = int(NAVY[2] + (ACCENT[2] - NAVY[2]) * t * 0.6)
        pdf.set_fill_color(r, g, b)
        pdf.rect(0, i * (height / steps), pdf.w, (height / steps) + 0.3, style="F")

    pdf.set_xy(0, 10)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 22)
    pdf.cell(0, 10, "TOP TECH NEWS", align="C", ln=True)
    pdf.set_font("Helvetica", "", 11)
    pdf.set_text_color(230, 230, 235)
    pdf.cell(0, 8, date.today().strftime("%A, %B %d, %Y"), align="C", ln=True)
    pdf.set_y(height + 8)


def section_header(pdf, label):
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(*NAVY)
    pdf.cell(0, 8, label.upper(), ln=True)
    pdf.set_draw_color(*GOLD)
    pdf.set_line_width(0.8)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.l_margin + 28, pdf.get_y())
    pdf.set_line_width(0.2)
    pdf.ln(6)


def featured_card(pdf, rank, story, blurb):
    text_w = pdf.w - pdf.l_margin - pdf.r_margin - 6
    pdf.set_font("Helvetica", "B", 13)
    title_lines = pdf.multi_cell(text_w - 6, 6.5, clean_text(story["title"]), dry_run=True, output="LINES")
    pdf.set_font("Helvetica", size=10.5)
    body_lines = pdf.multi_cell(text_w - 6, 5.5, clean_text(blurb), dry_run=True, output="LINES")
    card_h = 10 + len(title_lines) * 6.5 + 4 + len(body_lines) * 5.5 + 8

    if pdf.get_y() + card_h > pdf.page_break_trigger:
        pdf.add_page()
    top = pdf.get_y()

    pdf.set_fill_color(*CARD_BG)
    pdf.rect(pdf.l_margin, top, pdf.w - pdf.l_margin - pdf.r_margin, card_h, style="F")
    pdf.set_fill_color(*ACCENT)
    pdf.rect(pdf.l_margin, top, 3, card_h, style="F")

    x = pdf.l_margin + 8
    w = text_w - 6
    pdf.set_xy(x, top + 5)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(*ACCENT)
    pdf.cell(w, 5, f"FEATURED STORY #{rank}", ln=True)

    pdf.set_x(x)
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(*DARK)
    pdf.multi_cell(w, 6.5, clean_text(story["title"]))

    pdf.set_x(x)
    pdf.ln(1)
    pdf.set_font("Helvetica", size=10.5)
    pdf.set_text_color(60, 60, 68)
    pdf.multi_cell(w, 5.5, clean_text(blurb))

    pdf.set_x(x)
    pdf.set_font("Helvetica", "I", 8.5)
    pdf.set_text_color(*GRAY)
    pdf.cell(w, 5, f"{story['score']} points  -  {story['comments']} comments")

    pdf.set_y(top + card_h + 6)


def compact_row(pdf, rank, story, blurb):
    text_x = pdf.l_margin + 12
    text_w = pdf.w - pdf.r_margin - text_x

    pdf.set_font("Helvetica", "B", 11)
    title_lines = pdf.multi_cell(text_w, 5.5, clean_text(story["title"]), dry_run=True, output="LINES")
    pdf.set_font("Helvetica", size=9.5)
    body_lines = pdf.multi_cell(text_w, 5, clean_text(blurb), dry_run=True, output="LINES")
    row_h = len(title_lines) * 5.5 + len(body_lines) * 5 + 6

    if pdf.get_y() + row_h > pdf.page_break_trigger:
        pdf.add_page()
    top = pdf.get_y()

    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(*GOLD)
    pdf.set_xy(pdf.l_margin, top)
    pdf.cell(10, 5.5, f"{rank:02d}")

    pdf.set_xy(text_x, top)
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(*DARK)
    pdf.multi_cell(text_w, 5.5, clean_text(story["title"]))

    pdf.set_x(text_x)
    pdf.set_font("Helvetica", size=9.5)
    pdf.set_text_color(80, 80, 88)
    pdf.multi_cell(text_w, 5, clean_text(blurb))

    pdf.set_x(text_x)
    pdf.set_font("Helvetica", "I", 8)
    pdf.set_text_color(*GRAY)
    pdf.cell(text_w, 4.5, f"{story['score']} points  -  {story['comments']} comments")

    pdf.set_draw_color(*LIGHT_LINE)
    pdf.line(pdf.l_margin, pdf.get_y() + 3, pdf.w - pdf.r_margin, pdf.get_y() + 3)
    pdf.set_y(top + row_h + 4)


def build_pdf(stories, filename):
    pdf = NewsPDF()
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.add_page()
    draw_gradient_header(pdf)

    featured = stories[:FEATURED_COUNT]
    rest = stories[FEATURED_COUNT:]

    section_header(pdf, "Editor's Picks")
    for i, story in enumerate(featured, start=1):
        blurb = build_blurb(story, is_featured=True)
        featured_card(pdf, i, story, blurb)

    pdf.ln(2)
    section_header(pdf, "More Headlines")
    for i, story in enumerate(rest, start=FEATURED_COUNT + 1):
        blurb = build_blurb(story, is_featured=False)
        compact_row(pdf, i, story, blurb)

    pdf.output(filename)


# ---------- Email ----------

def send_email(pdf_path):
    sender = os.environ["EMAIL_FROM"]
    password = os.environ["EMAIL_APP_PASSWORD"]
    recipient = os.environ["EMAIL_TO"]

    msg = EmailMessage()
    msg["Subject"] = f"Top Tech News - {date.today().strftime('%B %d, %Y')}"
    msg["From"] = sender
    msg["To"] = recipient
    msg.set_content("Attached: your top tech news digest.")

    with open(pdf_path, "rb") as f:
        msg.add_attachment(
            f.read(), maintype="application", subtype="pdf",
            filename=os.path.basename(pdf_path)
        )

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(sender, password)
        smtp.send_message(msg)


if __name__ == "__main__":
    stories = get_top_stories()
    filename = f"tech_news_{date.today().isoformat()}.pdf"
    build_pdf(stories, filename)
    send_email(filename)
    print(f"Done. Sent {filename} to {os.environ.get('EMAIL_TO')}")
