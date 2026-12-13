"""Bilim bazasi qamrovi: kitob talablari kalit so'zlari bazada bormi (halol tekshiruv)."""

from utils.kb_check import REQUIREMENTS, check_kb, main


def make_kb(tmp_path, text, name="01.txt"):
    folder = tmp_path / "bilim_bazasi"
    folder.mkdir()
    (folder / name).write_text(text, encoding="utf-8")
    return str(folder)


class TestRequirementsTable:
    def test_ids_are_unique_and_keywords_present(self):
        ids = [r["id"] for r in REQUIREMENTS]
        assert len(ids) == len(set(ids)) and len(ids) >= 15
        for req in REQUIREMENTS:
            assert req["name"] and req["any_of"]
            assert req["source"] in ("kitob", "intizom")

    def test_no_secret_looking_values(self):
        blob = str(REQUIREMENTS).lower()
        assert "token" not in blob and "api_key" not in blob


class TestCheckKb:
    def test_found_keyword_is_counted_case_insensitively(self, tmp_path):
        folder = make_kb(tmp_path, "bos BOS Bos va CHoCH haqida")
        res = {r["id"]: r for r in check_kb(folder)}
        bos = next(r for r in REQUIREMENTS if "BOS" in r["any_of"])["id"]
        assert res[bos]["found"] == 3 and res[bos]["ok"] is True

    def test_missing_keyword_is_reported_not_faked(self, tmp_path):
        folder = make_kb(tmp_path, "faqat salomlashuv")
        results = check_kb(folder)
        assert results and all(r["ok"] is False and r["found"] == 0 for r in results)

    def test_word_boundaries_for_short_tokens(self, tmp_path):
        folder = make_kb(tmp_path, "ABOSX tobosh")
        bos = next(r for r in REQUIREMENTS if "BOS" in r["any_of"])["id"]
        res = {r["id"]: r for r in check_kb(folder)}
        assert res[bos]["found"] == 0

    def test_only_txt_files_are_read(self, tmp_path):
        folder = make_kb(tmp_path, "BOS", name="x.pdf")
        assert all(r["found"] == 0 for r in check_kb(folder))

    def test_missing_folder_returns_none(self, tmp_path):
        assert check_kb(str(tmp_path / "yoq")) is None

    def test_unreadable_file_does_not_crash(self, tmp_path):
        folder = tmp_path / "bilim_bazasi"
        folder.mkdir()
        (folder / "bad.txt").write_bytes(b"\xff\xfe\x00BOS \xff")
        assert check_kb(str(folder)) is not None


class TestMain:
    def test_exit_code_zero_and_summary(self, tmp_path):
        lines = []
        folder = make_kb(tmp_path, "BOS CHoCH FVG")
        assert main([folder], out=lines.append) == 0
        text = "\n".join(lines)
        assert "KB qamrovi" in text and "topilmadi" in text

    def test_missing_folder_is_a_clear_message_with_code_1(self, tmp_path):
        lines = []
        assert main([str(tmp_path / "yoq")], out=lines.append) == 1
        assert "topilmadi" in "\n".join(lines).lower()

    def test_default_folder_argument_is_bilim_bazasi(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        lines = []
        assert main([], out=lines.append) == 1
        assert "bilim_bazasi" in "\n".join(lines)

    def test_intizom_rules_are_marked_as_not_from_books(self, tmp_path):
        lines = []
        folder = make_kb(tmp_path, "salom")
        main([folder], out=lines.append)
        assert any("intizom" in line for line in lines)
