#!/usr/bin/env python3
"""Export PDF pages to PNG images."""
import fitz
import os
import sys

pdf_path = sys.argv[1] if len(sys.argv) > 1 else "books/DM2024.pdf"
output_dir = "data/pages"

os.makedirs(output_dir, exist_ok=True)

pdf = fitz.open(pdf_path)
page_count = len(pdf)
for i in range(page_count):
    page = pdf[i]
    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
    out = os.path.join(output_dir, f"page_{i+1:04d}.png")
    pix.save(out)
pdf.close()
print(f"Exported {page_count} pages to {output_dir}")
