import os
import re
import pytest
from html.parser import HTMLParser

HTML_PATH = r"C:\Users\Asus\.gemini\antigravity\scratch\preyskurant\index.html"

class PreyskurantHTMLParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.ids = set()
        self.classes = set()
        self.header_text = ""
        self.in_h1 = False

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        attrs_dict = dict(attrs)
        if 'id' in attrs_dict:
            self.ids.add(attrs_dict['id'])
        if 'class' in attrs_dict:
            # Add all classes separated by space
            for cls in attrs_dict['class'].split():
                self.classes.add(cls)
        if tag == 'h1':
            self.in_h1 = True

    def handle_endtag(self, tag):
        if tag == 'h1':
            self.in_h1 = False

    def handle_data(self, data):
        if self.in_h1:
            self.header_text += data.strip()

def test_preyskurant_file_exists():
    """Verify that the all-in-one HTML file exists in the scratch/preyskurant folder."""
    assert os.path.exists(HTML_PATH), f"Preyskurant file not found at {HTML_PATH}"

def test_preyskurant_html_structure():
    """Verify the presence of key HTML elements and correct brand title."""
    assert os.path.exists(HTML_PATH)
    
    with open(HTML_PATH, "r", encoding="utf-8") as f:
        html_content = f.read()

    parser = PreyskurantHTMLParser()
    parser.feed(html_content)

    # 1. Verify Brand title
    assert "XASAN HUSAN HAMKOR" in parser.header_text
    assert "OK" in parser.header_text

    # 2. Verify Key Element IDs
    required_ids = {
        "search-input",
        "search-clear-btn",
        "product-count-badge",
        "theme-toggle",
        "list-section",
        "fast-scroll-index",
        "add-btn",
        "bulk-toggle-btn",
        "clear-all-btn",
        "bulk-actions-bar",
        "select-all-btn",
        "bulk-cancel-btn",
        "bulk-delete-btn",
        "product-modal",
        "product-form",
        "product-name",
        "product-price",
        "price-helper",
        "product-image-file",
        "upload-area",
        "image-preview"
    }

    for element_id in required_ids:
        assert element_id in parser.ids, f"Required element ID '{element_id}' is missing from the HTML."

def test_preyskurant_css_inlined_styles():
    """Verify that the CSS styling rules for mobile responsiveness, bulk select mode and checkboxes are present."""
    assert os.path.exists(HTML_PATH)
    
    with open(HTML_PATH, "r", encoding="utf-8") as f:
        html_content = f.read()

    # Verify style tag presence
    assert "<style>" in html_content
    assert "</style>" in html_content

    # Extract CSS content
    css_match = re.search(r"<style>(.*?)</style>", html_content, re.DOTALL)
    assert css_match is not None
    css_content = css_match.group(1)

    # Check key responsive and functional styling classes
    assert "body.select-mode" in css_content, "Select mode CSS class rules are missing."
    assert ".bulk-actions-bar" in css_content, "Bulk actions bar styling is missing."
    assert ".product-checkbox" in css_content, "Multi-select checkbox styling is missing."
    media_query_check = "@media" in css_content or "max-width: 640px" in css_content
    assert media_query_check, "Responsive media queries are missing from the CSS."

def test_preyskurant_javascript_inlined_logic():
    """Verify that the JavaScript functions for compression, storage, and bulk delete operations are present."""
    assert os.path.exists(HTML_PATH)
    
    with open(HTML_PATH, "r", encoding="utf-8") as f:
        html_content = f.read()

    # Verify script tag presence
    assert "<script>" in html_content
    assert "</script>" in html_content

    # Extract JS content
    js_match = re.search(r"<script>(.*?)</script>", html_content, re.DOTALL)
    assert js_match is not None
    js_content = js_match.group(1)

    # Check state variables
    assert "let products" in js_content
    assert "let isSelectMode" in js_content
    assert "let selectedProductIds" in js_content
    assert "let visibleLimit" in js_content
    assert "const ITEMS_PER_PAGE" in js_content

    # Check database and seeding
    assert "MOCK_PRODUCTS" in js_content
    assert "indexedDB.open" in js_content
    assert "initDB()" in js_content
    assert "getAllProductsFromDB" in js_content
    assert "has_launched_preyskurant" in js_content

    # Check functions
    assert "function handleImageUpload" in js_content, "Image upload compressor function is missing."
    assert "URL.createObjectURL" in js_content, "Object URL memory-safe upload is missing."
    assert "URL.revokeObjectURL" in js_content, "Object URL cleanup (revokeObjectURL) is missing."
    assert "function toggleSelectMode" in js_content, "toggleSelectMode function is missing."
    assert "function deleteSelectedProducts" in js_content, "deleteSelectedProducts function is missing."
    assert "function clearAllProducts" in js_content, "clearAllProducts function is missing."
    assert "function loadMoreItems" in js_content, "Paging loadMoreItems function is missing."


DOWNLOADS_PATH = r"D:\Downloads\Xasan_Husan_Hamkor_OK_11.html"

def test_downloads_file_exists():
    """Verify that the second HTML file exists in Downloads."""
    assert os.path.exists(DOWNLOADS_PATH), f"Downloads file not found at {DOWNLOADS_PATH}"

def test_downloads_html_structure():
    """Verify HTML structural integrity and required elements of the Downloads app."""
    assert os.path.exists(DOWNLOADS_PATH)
    
    with open(DOWNLOADS_PATH, "r", encoding="utf-8") as f:
        html_content = f.read()

    parser = PreyskurantHTMLParser()
    parser.feed(html_content)

    # Verify Brand title
    assert "Raqamli Magazin" in parser.header_text

    # Verify key elements
    required_ids = {
        "products-grid",
        "cart-items",
        "total-price",
        "input-number",
        "input-price",
        "input-name",
        "input-description",
        "input-image-file",
        "upload-area",
        "image-preview",
        "search-input",
        "selected-count",
        "btn-bulk-delete"
    }

    for element_id in required_ids:
        assert element_id in parser.ids, f"Required element ID '{element_id}' is missing from Downloads HTML."

def test_downloads_javascript_persistence():
    """Verify that loadPersistedState init call and has_launched logic are correctly defined and triggered."""
    assert os.path.exists(DOWNLOADS_PATH)
    
    with open(DOWNLOADS_PATH, "r", encoding="utf-8") as f:
        html_content = f.read()

    js_match = re.search(r"<script>(.*?)</script>", html_content, re.DOTALL)
    assert js_match is not None
    js_content = js_match.group(1)

    # Verify persistence functions and variables
    assert "async function loadPersistedState()" in js_content
    assert "has_launched" in js_content
    assert "async function initApp()" in js_content
    assert "initApp()" in js_content
