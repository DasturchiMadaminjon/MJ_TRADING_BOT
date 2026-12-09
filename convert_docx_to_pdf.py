import os
import sys
import subprocess

def install_and_import(package):
    try:
        import win32com.client
    except ImportError:
        print(f"Installing {package}...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", package])

# Ensure pywin32 is installed and imported
try:
    import win32com.client
except ImportError:
    try:
        install_and_import("pywin32")
        import win32com.client
    except Exception as e:
        print(f"Failed to install or import pywin32: {e}")
        # Try docx2pdf as alternative
        try:
            print("Trying docx2pdf as alternative...")
            subprocess.check_call([sys.executable, "-m", "pip", "install", "docx2pdf"])
            from docx2pdf import convert
            # docx2pdf also uses win32com under the hood on Windows
        except Exception as e2:
            print(f"Failed to install docx2pdf: {e2}")
            sys.exit(1)

def convert_docx_to_pdf(docx_path, pdf_path):
    docx_path = os.path.abspath(docx_path)
    pdf_path = os.path.abspath(pdf_path)
    
    print(f"Converting '{docx_path}' to '{pdf_path}'...")
    
    # Try using win32com.client directly first
    try:
        import win32com.client
        word = win32com.client.Dispatch("Word.Application")
        word.Visible = False
        try:
            doc = word.Documents.Open(docx_path)
            # FileFormat=17 is PDF
            doc.SaveAs(pdf_path, FileFormat=17)
            doc.Close()
            print("Successfully converted using win32com.")
            return True
        except Exception as e:
            print(f"win32com direct conversion failed: {e}")
        finally:
            try:
                word.Quit()
            except Exception:
                pass
    except Exception as e:
        print(f"Could not load win32com: {e}")
        
    # Try using docx2pdf
    try:
        from docx2pdf import convert
        convert(docx_path, pdf_path)
        print("Successfully converted using docx2pdf.")
        return True
    except Exception as e:
        print(f"docx2pdf conversion failed: {e}")
        
    return False

if __name__ == "__main__":
    docx_file = r"D:\resume\Madaminjon_Jo'rayev_resume — копия.docx"
    pdf_file = r"D:\resume\Madaminjon_Jo'rayev_resume — копия.pdf"
    
    if len(sys.argv) > 2:
        docx_file = sys.argv[1]
        pdf_file = sys.argv[2]
        
    success = convert_docx_to_pdf(docx_file, pdf_file)
    if success:
        if os.path.exists(pdf_file) and os.path.getsize(pdf_file) > 0:
            print(f"Verification successful: PDF exists and size is {os.path.getsize(pdf_file)} bytes.")
            sys.exit(0)
        else:
            print("Verification failed: PDF does not exist or is empty.")
            sys.exit(1)
    else:
        print("Conversion failed.")
        sys.exit(1)
