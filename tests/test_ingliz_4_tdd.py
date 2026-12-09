import os
import re
from html.parser import HTMLParser

class HTMLVerifier(HTMLParser):
    def __init__(self):
        super().__init__()
        self.elements = []
        self.scripts = []
        self.in_script = False
        self.current_script_content = ""

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        self.elements.append({"tag": tag, "attrs": attrs_dict})
        if tag == "script":
            self.in_script = True
            self.current_script_content = ""

    def handle_data(self, data):
        if self.in_script:
            self.current_script_content += data

    def handle_endtag(self, tag):
        if tag == "script" and self.in_script:
            self.scripts.append(self.current_script_content)
            self.in_script = False

def test_ingliz_4_html_fixed_exists():
    """Verify that the fixed HTML file exists in the scratch folder."""
    fixed_path = r"c:\Users\Asus\.gemini\antigravity\scratch\ingliz_4_fixed.html"
    assert os.path.exists(fixed_path), f"Fixed HTML file not found at: {fixed_path}"

def test_ingliz_4_elements_presence():
    """Verify presence of key HTML elements in the page structure."""
    fixed_path = r"c:\Users\Asus\.gemini\antigravity\scratch\ingliz_4_fixed.html"
    with open(fixed_path, "r", encoding="utf-8") as f:
        html_content = f.read()

    parser = HTMLVerifier()
    parser.feed(html_content)

    # Check for select element for voices
    select_found = False
    for el in parser.elements:
        if el["tag"] == "select" and el["attrs"].get("id") == "voiceSelect":
            select_found = True
            break
    assert select_found, "Element <select id='voiceSelect'> is missing!"

    # Check for textInput textarea
    textarea_found = False
    for el in parser.elements:
        if el["tag"] == "textarea" and el["attrs"].get("id") == "textInput":
            textarea_found = True
            break
    assert textarea_found, "Element <textarea id='textInput'> is missing!"

def test_voice_persistence_logic():
    """Verify that the script includes localStorage persistence for selected voice."""
    fixed_path = r"c:\Users\Asus\.gemini\antigravity\scratch\ingliz_4_fixed.html"
    with open(fixed_path, "r", encoding="utf-8") as f:
        html_content = f.read()

    parser = HTMLVerifier()
    parser.feed(html_content)

    combined_scripts = "\n".join(parser.scripts)
    
    # Assert that it saves/reads the selected voice in localStorage
    assert "selected_voice" in combined_scripts, "Script does not use 'selected_voice' key for localStorage!"
    assert "localStorage.getItem" in combined_scripts, "Script does not read voice selection from localStorage!"
    assert "localStorage.setItem" in combined_scripts, "Script does not save voice selection to localStorage!"

def test_language_code_normalization():
    """Verify that the language code preserves regional accents and replaces underscores."""
    fixed_path = r"c:\Users\Asus\.gemini\antigravity\scratch\ingliz_4_fixed.html"
    with open(fixed_path, "r", encoding="utf-8") as f:
        html_content = f.read()

    parser = HTMLVerifier()
    parser.feed(html_content)

    combined_scripts = "\n".join(parser.scripts)

    # Assert that it replaces underscores to normalize regional languages and has base fallback
    assert ".lang.replace('_', '-')" in combined_scripts, "Script is not using replace('_', '-') to normalize regional languages!"
    assert "baseLang = langCode.split('-')[0]" in combined_scripts, "Script is missing base language split fallback logic!"

def test_transient_download_logic():
    """Verify that downloadBlob helper is declared and used in the render loop."""
    fixed_path = r"c:\Users\Asus\.gemini\antigravity\scratch\ingliz_4_fixed.html"
    with open(fixed_path, "r", encoding="utf-8") as f:
        html_content = f.read()

    parser = HTMLVerifier()
    parser.feed(html_content)

    combined_scripts = "\n".join(parser.scripts)

    # Assert that downloadBlob helper function is declared
    assert "window.downloadBlob" in combined_scripts or "const downloadBlob" in combined_scripts or "function downloadBlob" in combined_scripts, "downloadBlob function is missing!"
    
    # Assert that the render loop calls downloadBlob instead of setting href to downloadUrl
    assert "downloadBlob(" in combined_scripts, "downloadBlob is not called inside the render loop!"
    assert "downloadUrl" not in combined_scripts, "Memory-leaking downloadUrl reference was not cleaned up!"

def test_network_robustness_logic():
    """Verify that fetchWithRetry and pacing delay are implemented."""
    fixed_path = r"c:\Users\Asus\.gemini\antigravity\scratch\ingliz_4_fixed.html"
    with open(fixed_path, "r", encoding="utf-8") as f:
        html_content = f.read()

    parser = HTMLVerifier()
    parser.feed(html_content)

    combined_scripts = "\n".join(parser.scripts)

    # Check for retry and timeout fetch utilities
    assert "fetchWithRetry" in combined_scripts, "fetchWithRetry function is missing!"
    assert "fetchWithTimeout" in combined_scripts, "fetchWithTimeout function is missing!"
    # Check for pacing delay inside chunk loop
    assert "setTimeout" in combined_scripts, "pacing delay using setTimeout is missing!"
