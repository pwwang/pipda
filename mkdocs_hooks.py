"""MkDocs hooks for the pipda documentation build."""
import re

_ID_RE = re.compile(r"""\bid=["']([^"']+)["']""")


def on_page_content(html, page, **kwargs):
    """Register the anchor ids that mkapi only emits at render time.

    mkapi builds object bodies from Jinja templates in its own
    ``on_page_content`` hook, so the ``id="pipda.mod.Obj.member"`` anchors it
    adds are absent from the Markdown that MkDocs scans for
    ``page.present_anchor_ids``. Unioning in the ids of the final HTML keeps
    anchor validation accurate rather than switching it off.
    """
    if page.present_anchor_ids is not None:
        page.present_anchor_ids.update(_ID_RE.findall(html))
    return html
