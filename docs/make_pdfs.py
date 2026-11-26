"""Make docs/MVP.pdf, docs/VERSION2.pdf and docs/CONTENT.pdf from the Markdown, in the CIM Lasustech look.

    venv\\Scripts\\python.exe docs\\make_pdfs.py

Needs the "markdown" package (pip install markdown) and Google Chrome, which prints the pages to PDF.
"""
import os
import subprocess
import sys

import markdown

HERE = os.path.dirname(os.path.abspath(__file__))
CHROME = next((p for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                           r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                           "/usr/bin/google-chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
               if os.path.exists(p)), None)

STYLE = """
@page { size: A4; margin: 18mm 16mm 18mm; }
* { box-sizing: border-box; }
body { font-family: "Segoe UI", system-ui, -apple-system, Arial, sans-serif; color: #1d1416; font-size: 10.5pt; line-height: 1.55; margin: 0; }
.cover { background: #2a0610; color: #fff; padding: 26px 28px; border-radius: 14px; margin-bottom: 22px; }
.cover small { display: block; color: #ecd39a; font-weight: 700; letter-spacing: .14em; text-transform: uppercase; font-size: 8.5pt; margin-bottom: 8px; }
h1 { font-size: 22pt; line-height: 1.15; margin: 0; letter-spacing: -.02em; }
h1 + p em { color: #ecd39a; }
.cover p { margin: 10px 0 0; color: rgba(255,255,255,.85); }
h2 { font-size: 14.5pt; color: #7a1730; margin: 24px 0 8px; padding-bottom: 4px; border-bottom: 2px solid #e2b867; page-break-after: avoid; }
h3 { font-size: 11.5pt; margin: 16px 0 6px; color: #2a0610; page-break-after: avoid; }
p, li { margin: 6px 0; }
ul, ol { padding-left: 20px; }
hr { border: 0; border-top: 1px solid #eadfd8; margin: 18px 0; }
table { width: 100%; border-collapse: collapse; margin: 10px 0 14px; font-size: 9.2pt; page-break-inside: auto; }
tr { page-break-inside: avoid; }
th { background: #f7efe9; color: #2a0610; text-align: left; }
th, td { border: 1px solid #eadfd8; padding: 6px 8px; vertical-align: top; }
code { background: #f7efe9; padding: 1px 5px; border-radius: 4px; font-size: 9pt; }
strong { color: #2a0610; }
.foot { margin-top: 26px; font-size: 8.5pt; color: #8a7f80; text-align: center; }
"""


def build(name):
    src = open(os.path.join(HERE, name + ".md"), encoding="utf-8").read()
    body = markdown.markdown(src, extensions=["tables"])
    # The title and the line under it become a maroon cover band.
    head, _, rest = body.partition("</h1>")
    intro, sep, rest2 = rest.partition("</p>")
    cover = f'<div class="cover"><small>CIM Lasustech · Campus Invasion Movement</small>{head}</h1>{intro}{sep}</div>'
    html = (f'<!doctype html><html><head><meta charset="utf-8"><title>{name}</title><style>{STYLE}</style></head><body>'
            f'{cover}{rest2}<p class="foot">CIM Lasustech · a viral discipleship-making movement · LASUSTECH</p></body></html>')
    page = os.path.join(HERE, name + ".print.html")
    open(page, "w", encoding="utf-8").write(html)
    pdf = os.path.join(HERE, name + ".pdf")
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={pdf}",
                    "file:///" + page.replace(os.sep, "/")], check=True, capture_output=True, timeout=120)
    os.remove(page)
    print("Made", pdf)


if __name__ == "__main__":
    if not CHROME:
        sys.exit("Google Chrome wasn't found: it's what prints the PDF.")
    for n in ("MVP", "VERSION2", "CONTENT"):
        build(n)
