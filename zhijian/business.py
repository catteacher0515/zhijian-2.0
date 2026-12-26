"""Render the original answer without permitting model-supplied HTML or images."""

import re

from markdown_it import MarkdownIt
from markupsafe import Markup

md = MarkdownIt("commonmark", {"html": False}).enable("table").disable("image")


def sections(body):
    parts = re.split(
        r"(?m)^(?=#{1,4} +[^\n]{0,18}(?:个人启发|对我|给做|给一位|个人建议|给 Python))",
        body,
        maxsplit=1,
    )
    return tuple(
        Markup(md.render(s)) for s in [parts[0], parts[1] if len(parts) > 1 else ""]
    )
