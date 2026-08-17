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
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, f"Top Tech News - {date.today().strftime('%B %d, %Y')}", ln=True)
    pdf.set_font("Helvetica", size=11)
    pdf.ln(4)

    for i, story in enumerate(stories, start=1):
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", "B", 12)
        pdf.multi_cell(0, 7, clean_text(f"{i}. {story['title']}"))

        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", size=10)
        pdf.set_text_color(0, 0, 200)
        pdf.multi_cell(0, 6, clean_text(story["url"]))
        pdf.set_text_color(0, 0, 0)

        pdf.set_x(pdf.l_margin)
        pdf.cell(0, 6, f"Score: {story['score']} | Comments: {story['comments']}", ln=True)
        pdf.ln(3)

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
