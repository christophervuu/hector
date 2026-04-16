"""
field_mapping.py — Maps extracted JSON field names to CSS selectors on the
target web app.

To update for a real web app:
1. Open the target page in Chrome.
2. Right-click a field → Inspect.
3. Copy the id, name, or a stable CSS selector from the DevTools Elements panel.
4. Replace the selector string for the matching key below.
"""

FIELD_MAPPING = {
    "name":           "#input-name",
    "date":           "#input-date",
    "amount":         "#input-amount",
    "invoice_number": "#input-invoice",
    "address":        "#input-address",
    "email":          "#input-email",
}
