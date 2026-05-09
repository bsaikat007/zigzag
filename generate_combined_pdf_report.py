#!/usr/bin/env python3

from pathlib import Path
from datetime import datetime

import numpy as np
from PIL import Image

import rasterio

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    PageBreak,
    Table,
    TableStyle,
    Image as RLImage
)
from reportlab.lib.styles import getSampleStyleSheet

# ---------------------------------------------------
# INPUT FOLDERS
# ---------------------------------------------------

FOLDERS = [
    Path("/home/sai/Desktop/2/BEST_OUTPUT"),
    Path("/home/sai/Desktop/3/BEST_OUTPUT"),
    Path("/home/sai/Desktop/4/BEST_OUTPUT"),
]

OUTPUT = Path("/home/sai/Desktop/3/BEST_OUTPUT")
OUTPUT.mkdir(parents=True, exist_ok=True)

PDF = OUTPUT / "CSIDMapper_Combined_Report.pdf"

styles = getSampleStyleSheet()

# ---------------------------------------------------
# FIND FILES
# ---------------------------------------------------

def latest_contains(folder, words):
    files = []

    for p in folder.rglob("*"):
        if not p.is_file():
            continue

        name = p.name.lower()

        if any(w in name for w in words):
            files.append(p)

    if not files:
        return None

    return max(files, key=lambda x: x.stat().st_mtime)

# ---------------------------------------------------
# PREVIEW CREATOR
# ---------------------------------------------------

def create_preview(tif_path, out_path):

    with rasterio.open(tif_path) as src:

        if src.count >= 3:
            arr = src.read([1,2,3])
            arr = np.transpose(arr, (1,2,0))
        else:
            b = src.read(1)
            arr = np.dstack([b,b,b])

    arr = arr.astype(np.float32)

    valid = arr[arr > 0]

    if valid.size > 0:
        lo, hi = np.percentile(valid, [2,98])
    else:
        lo, hi = 0, 255

    arr = np.clip((arr - lo) * 255 / max(hi-lo,1), 0,255).astype(np.uint8)

    img = Image.fromarray(arr)
    img.thumbnail((1600,1600))

    img.save(out_path, quality=95)

# ---------------------------------------------------
# MAIN REPORT
# ---------------------------------------------------

doc = SimpleDocTemplate(
    str(PDF),
    pagesize=A4,
    rightMargin=1.5*cm,
    leftMargin=1.5*cm,
    topMargin=1.5*cm,
    bottomMargin=1.5*cm
)

story = []

# ---------------------------------------------------
# COVER PAGE
# ---------------------------------------------------

title = """
<font size=24><b>CSIDMapper Combined Report</b></font>
<br/><br/>
<font size=14>Drone Mapping Deliverables</font>
"""

story.append(Paragraph(title, styles["Title"]))
story.append(Spacer(1,1*cm))

story.append(Paragraph(
    f"<b>Generated:</b> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
    styles["BodyText"]
))

story.append(Spacer(1,1*cm))

# ---------------------------------------------------
# PROCESS EACH FOLDER
# ---------------------------------------------------

for idx, folder in enumerate(FOLDERS, 1):

    story.append(Paragraph(
        f"<font size=18><b>PROJECT {idx}</b></font>",
        styles["Heading1"]
    ))

    story.append(Spacer(1,0.4*cm))

    story.append(Paragraph(
        f"<b>Folder:</b> {folder}",
        styles["BodyText"]
    ))

    ortho = latest_contains(folder, ["ortho", "orthomosaic"])
    dsm = latest_contains(folder, ["dsm"])
    dem = latest_contains(folder, ["dem"])
    dtm = latest_contains(folder, ["dtm"])
    kmz = latest_contains(folder, ["kmz"])
    contour = latest_contains(folder, ["contour"])
    hill = latest_contains(folder, ["hillshade"])

    rows = [
        ["Deliverable", "Status"],
        ["Orthomosaic", "FOUND" if ortho else "MISSING"],
        ["DSM", "FOUND" if dsm else "MISSING"],
        ["DEM", "FOUND" if dem else "MISSING"],
        ["DTM", "FOUND" if dtm else "MISSING"],
        ["KMZ", "FOUND" if kmz else "MISSING"],
        ["Contours", "FOUND" if contour else "MISSING"],
        ["Hillshade", "FOUND" if hill else "MISSING"],
    ]

    t = Table(rows, colWidths=[8*cm,6*cm])

    t.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,0),colors.darkblue),
        ("TEXTCOLOR",(0,0),(-1,0),colors.white),
        ("GRID",(0,0),(-1,-1),0.5,colors.grey),
        ("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),
        ("ROWBACKGROUNDS",(0,1),(-1,-1),[
            colors.whitesmoke,
            colors.lightgrey
        ])
    ]))

    story.append(t)
    story.append(Spacer(1,0.5*cm))

    # ---------------------------------------------------
    # ADD PREVIEW IMAGES
    # ---------------------------------------------------

    previews = []

    for label, tif in [
        ("Orthomosaic", ortho),
        ("DSM", dsm),
        ("DEM", dem),
        ("DTM", dtm),
    ]:

        if tif and tif.exists():

            out_img = folder / f"_preview_{label}.jpg"

            try:
                create_preview(tif, out_img)

                previews.append(
                    Paragraph(f"<b>{label}</b>", styles["Heading3"])
                )

                previews.append(
                    RLImage(str(out_img), width=15*cm, height=9*cm)
                )

                previews.append(Spacer(1,0.5*cm))

            except Exception as e:
                previews.append(
                    Paragraph(f"{label} preview failed: {e}", styles["BodyText"])
                )

    story.extend(previews)

    story.append(PageBreak())

# ---------------------------------------------------
# FINAL DELIVERABLE TABLE
# ---------------------------------------------------

story.append(Paragraph(
    "<font size=18><b>ALL OUTPUT FILES</b></font>",
    styles["Heading1"]
))

all_rows = [["File","Folder","Size MB"]]

for folder in FOLDERS:

    if not folder.exists():
        continue

    for p in folder.rglob("*"):

        if p.is_file():

            size = round(p.stat().st_size / (1024*1024), 2)

            all_rows.append([
                p.name,
                folder.name,
                str(size)
            ])

table = Table(all_rows[:120], colWidths=[9*cm,3*cm,3*cm])

table.setStyle(TableStyle([
    ("BACKGROUND",(0,0),(-1,0),colors.darkblue),
    ("TEXTCOLOR",(0,0),(-1,0),colors.white),
    ("GRID",(0,0),(-1,-1),0.4,colors.grey),
    ("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),
    ("FONTSIZE",(0,0),(-1,-1),8),
]))

story.append(table)

# ---------------------------------------------------
# BUILD PDF
# ---------------------------------------------------

doc.build(story)

print("\n✅ COMBINED PDF REPORT CREATED:")
print(PDF)
