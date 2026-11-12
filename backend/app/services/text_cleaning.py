"""Clean HTML/PDF text extractor preserving section boundaries and token bounds."""

import re
from typing import Optional
from bs4 import BeautifulSoup, Comment

MAX_CONTENT_CHARS = 12000  # Approx 3,000 tokens for local LLM safety


def clean_html_text(html: str, max_chars: int = MAX_CONTENT_CHARS) -> str:
    """Clean HTML to extract readable text while preserving section boundaries."""
    if not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")

    # Strip noisy elements
    for element in soup(["script", "style", "noscript", "svg", "nav", "footer", "header", "aside"]):
        element.decompose()

    for comment in soup.find_all(string=lambda s: isinstance(s, Comment)):
        comment.extract()

    # Replace block-level tags with newlines
    for tag in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "p", "div", "section", "article", "li", "tr"]):
        tag.insert_before("\n")
        tag.insert_after("\n")

    text = soup.get_text()
    # Normalize excessive blank lines and spaces
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    clean_lines = []
    prev_blank = False
    for line in lines:
        if line:
            clean_lines.append(line)
            prev_blank = False
        elif not prev_blank:
            clean_lines.append("")
            prev_blank = True

    cleaned = "\n".join(clean_lines).strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars] + "\n[Content truncated for length bound]"
    return cleaned
