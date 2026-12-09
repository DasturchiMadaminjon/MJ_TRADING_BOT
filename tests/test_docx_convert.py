import os
import sys
import subprocess

def test_convert_resume():
    docx_path = r"D:\resume\Madaminjon_Jo'rayev_resume — копия.docx"
    pdf_path = r"D:\resume\Madaminjon_Jo'rayev_resume — копия.pdf"
    
    assert os.path.exists(docx_path), f"Source file does not exist at {docx_path}"
    
    # Try using win32com first
    try:
        import win32com.client
        word = win32com.client.Dispatch("Word.Application")
        word.Visible = False
        try:
            doc = word.Documents.Open(docx_path)
            doc.SaveAs(pdf_path, FileFormat=17) # 17 is wdFormatPDF
            doc.Close()
            print("Successfully converted using win32com client.")
        finally:
            try:
                word.Quit()
            except Exception:
                pass
    except Exception as e:
        print(f"win32com conversion failed, attempting docx2pdf fallback: {e}")
        # Programmatically install docx2pdf in virtual env if not present
        try:
            subprocess.check_call([sys.executable, "-m", "pip", "install", "docx2pdf"])
            from docx2pdf import convert
            convert(docx_path, pdf_path)
            print("Successfully converted using docx2pdf fallback.")
        except Exception as e2:
            pytest.fail(f"All conversion methods failed. Error: {e2}")

    # Verify the output
    assert os.path.exists(pdf_path), "Output PDF file was not created."
    assert os.path.getsize(pdf_path) > 0, "Output PDF file is empty."
    print(f"Verification successful: PDF size is {os.path.getsize(pdf_path)} bytes.")
