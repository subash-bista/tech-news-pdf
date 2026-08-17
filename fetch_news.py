"""
Fetches top tech stories from Hacker News, builds a PDF, and emails it.
Run with: python fetch_news.py
"""

import os
import smtplib
import requests
from datetime import date
from email.message import EmailMessage
from fpdf import FPDF

NUM_STORIES = 15
HN_TOP_URL = "https://hacker-news.firebaseio.com/v0/topstories.json"
HN_ITEM_URL = "https://hacker-news.firebaseio.com/v0/item/{}.json"


def get_top_stories(n=NUM_STORIES):
    ids = requests.get(HN_TOP_URL, timeout=10).json()[:n]
    stories = []
    for story_id in ids:
        item = requests.get(HN_ITEM_URL.format(story_id), timeout=10).json()
        if not item:
            continue
        stories.append({
            "title": item.get("title", "Untitled"),
            "url": item.get("url", f"https://news.ycombinator.com/item?id={story_id}"),
            "score": item.get("score", 0),
            "comments": item.get("descendants", 0),
        })
    return stories


def clean_text(text):
    """Replace characters the built-in PDF font can't render with ASCII equivalents."""
    replacements = {
        "\u2014": "-", "\u2013": "-",  # em dash, en dash
        "\u2018": "'", "\u2019": "'",  # curly single quotes
        "\u201c": '"', "\u201d": '"',  # curly double quotes
        "\u2026": "...",               # ellipsis
    }
    for bad, good in replacements.items():
        text = text.replace(bad, good)
    return text.encode("latin-1", errors="replace").decode("latin-1")


def build_pdf(stories, filename):
    ACCENT = (232, 93, 4)      # warm orange accent
    DARK = (25, 25, 30)        # near-black text
    GRAY = (110, 110, 120)     # muted meta text
    LINK = (30, 80, 200)       # link blue
    CARD_BG = (247, 247, 249)  # light card background

    class NewsPDF(FPDF):
        def footer(self):
            self.set_y(-15)
            self.set_font("Helvetica", "I", 8)
            self.set_text_color(*GRAY)
            self.cell(0, 10, f"Page {self.page_no()}", align="C")

    pdf = NewsPDF()
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.add_page()

    # --- Header banner ---
    pdf.set_fill_color(*ACCENT)
    pdf.rect(0, 0, pdf.w, 32, style="F")
    pdf.set_xy(0, 8)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 20)
    pdf.cell(0, 10, "TOP TECH NEWS", align="C", ln=True)
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 8, date.today().strftime("%A, %B %d, %Y"), align="C", ln=True)
    pdf.set_y(40)

    # --- Story cards ---
    for i, story in enumerate(stories, start=1):
        title = clean_text(story["title"])
        url = clean_text(story["url"])
        meta = f"{story['score']} points   |   {story['comments']} comments"

        # measure how tall this card needs to be before drawing the background
        pdf.set_font("Helvetica", "B", 12)
        title_lines = pdf.multi_cell(0, 6, title, dry_run=True, output="LINES")
        card_h = 8 + len(title_lines) * 6 + 5 + 6 + 5  # padding + title + url + meta + padding

        if pdf.get_y() + card_h > pdf.page_break_trigger:
            pdf.add_page()

        card_top = pdf.get_y()
        pdf.set_fill_color(*CARD_BG)
        pdf.rect(pdf.l_margin, card_top, pdf.w - pdf.l_margin - pdf.r_margin, card_h, style="F")

        # rank badge
        badge_size = 9
        pdf.set_fill_color(*ACCENT)
        pdf.ellipse(pdf.l_margin + 4, card_top + 5, badge_size, badge_size, style="F")
        pdf.set_xy(pdf.l_margin + 4, card_top + 5)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(badge_size, badge_size, str(i), align="C")

        text_x = pdf.l_margin + 18
        text_w = pdf.w - pdf.r_margin - text_x

        pdf.set_xy(text_x, card_top + 5)
        pdf.set_text_color(*DARK)
        pdf.set_font("Helvetica", "B", 12)
        pdf.multi_cell(text_w, 6, title)

        pdf.set_x(text_x)
        pdf.set_font("Helvetica", size=9)
        pdf.set_text_color(*LINK)
        pdf.multi_cell(text_w, 5, url)

        pdf.set_x(text_x)
        pdf.set_font("Helvetica", "I", 9)
        pdf.set_text_color(*GRAY)
        pdf.cell(text_w, 5, meta)

        pdf.set_y(card_top + card_h + 4)

    pdf.output(filename)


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
