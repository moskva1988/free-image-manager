# Free Image Manager

**Prepare photos, then put them into an Excel sheet or a Word report — with a preview that shows the real file.**

[![Build](https://github.com/moskva1988/free-image-manager/actions/workflows/build.yml/badge.svg)](https://github.com/moskva1988/free-image-manager/actions/workflows/build.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS-lightgrey.svg)](https://github.com/moskva1988/free-image-manager/releases)

Free Image Manager is a desktop program for people who fill reports with photos:
inspection reports, catalogues, photo logs. It works without Excel or Word
installed, without macros and without an internet connection.

The work goes from left to right through three tabs. The list of photos is
one for all of them.

| Tab | What it does |
|---|---|
| **Photos** | Resize, crop, set file and EXIF dates, erase a date printed on the picture and stamp a new one, add a picture watermark. |
| **Insert into Excel** | Lay the photos out in a sheet of a new or an existing workbook. |
| **Insert into Word** | Put the photos into a new document or into your own report: into table cells, or under a line of text. |

---

## Photos

- **Resize**: by the long side, by percent, or to an exact width and height.
- **Crop**: 1:1, 4:3, 3:2, 16:9, 3:4, 2:3, 9:16, or your own ratio.
- **Dates**: set the Created and Modified time of the file, and the EXIF
  `DateTimeOriginal` of JPEG and TIFF photos. The Created time can be set on
  Windows only.
- **Erase a printed date**: you choose the place yourself. Press *Select area*
  and drag a rectangle over the date; it gets a dashed frame, and the place is
  filled in from its surroundings (only the digits are repainted, not the
  whole rectangle). Several places per photo are possible, and a cross on a
  frame keeps that place untouched on that photo. *Use the areas I select on
  every photo* applies the places you select to all photos, at the same
  relative position (the same share of the width and of the height). Nothing
  is looked for automatically: a photo with no selected place is left as it is.
- **Date stamp**: 13 formats, colour, font, size, seven positions, opacity,
  margin, shadow or outline.
- **Picture watermark**: a PNG with transparency, with size, opacity, position
  and margin.
- **Preview**: the result, the original, and a loupe, before anything is saved.
  Zoom from *Fit* up to 800 % with the buttons, Ctrl/⌘ + wheel or a pinch; drag
  to move the photo. The sheet and page previews of the other tabs zoom the
  same way.
- The originals are not changed unless you choose *Overwrite originals*.

**Upscale** makes small photos larger before the other steps: plainly (smooth, with mild sharpening) or with the Real-ESRGAN AI, on the whole photo or on an area drawn on it. The AI runs on the computer itself; its small model comes with the program, the large one (67 MB) is downloaded once when asked for. The AI invents detail: check the result before using it as evidence. Real-ESRGAN by Xintao Wang, BSD 3-Clause (see `app/models/LICENSE-Real-ESRGAN.txt`).

## Insert into Excel

- The preview shows **the real sheet to scale**: its column widths, row
  heights and what is already in the cells. The sheet is white in the dark
  theme too, as it is in Excel.
- Drag photos on the preview to move them and to change their order.
- Point at a picture the sheet already has: the buttons in its corner delete
  it or take it out as a file onto the list.
- Number of columns, the starting cell, the photo size, gaps.
- Optional groups of photos, with a heading for each group and a table of
  contents.
- A new workbook, or a sheet of an existing `.xlsx` file — an existing sheet
  or a new one.

## Insert into Word

- The preview shows **the pages of the real document**, with the photos in
  place, before the file is saved.
- **Drop a photo on a table cell** and it goes into that cell. Click it to
  choose how: *Fit cell* (the cell stays as it is), *Fit width* (the row
  grows) or a size of your own; *In line with text*, or *In front of text*,
  where the photo lies over the cell and nothing moves.
- **Drop photos on a line of text** and a block of photos is made under it,
  with as many cells as there are photos. Each block has its own columns
  (1 to 4), captions and lines.
- A placed photo is a thing on the page: a cross in its corner takes it out,
  the squares at its corners change its size, a double click shows it large.
  Drag it to another place — a line shows the spot it will take.
- Beside a selected photo stand **its size on the page in centimetres**, to
  type in, and **its weight in the file**, with the stored size to choose
  (800 to 2400 px, or the original). The weight of all photos in the
  document is shown as well. With *Fix ratio* off, width and height are set
  apart: the photo is cut at the edges to that shape, never stretched.
- The caption of a photo in a block can be written by hand.
- Every photo by itself: its own size, a quarter turn to the left or right,
  and its place across the cell (left, centre, right). With *All photos* on,
  the change goes to every photo of the block at once.
- Nothing goes into a document of your own until you drag it there. The
  photos you have not placed can be put on new pages at the end, if asked.
- **The pictures the document already has** can be handled too: delete one
  (with its caption), take it out as a file onto the list, or *Edit here* —
  it becomes a photo you can resize, turn and move where it stands. A table
  of photos made earlier comes back as a block, all its photos at once.
- *Undo the last save* puts the document back as it was.
- Works with `.docx`. An old `.doc` file is recognised by its content, even
  when its name ends in `.docx`, and the program says what to do. When
  Microsoft Word (Windows) or LibreOffice is installed it offers to convert a
  copy.

The pages are drawn by [rdocx](https://pypi.org/project/rdocx/), not by Word
itself, so a page may differ from Word in small details such as line breaks.

---

## Download

No Python is needed.

1. Open the [Releases page](https://github.com/moskva1988/free-image-manager/releases).
2. Take the file for your system:
   - **Windows**: `FreeImageManager.exe` — one file, nothing to install. The first
     start takes several seconds.
   - **macOS**: `Free-Image-Manager-macOS.dmg` — open it and drag
     *Free Image Manager* onto *Applications*.
3. The macOS program is signed and notarized by Apple: it opens with a
   double click. The Windows program is not signed: SmartScreen may ask —
   *More info → Run anyway*.

## Run from source

Python 3.10 or newer.

```bash
git clone https://github.com/moskva1988/free-image-manager.git
cd free-image-manager
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

| Package | Purpose |
|---|---|
| PyQt5, PyQt-Fluent-Widgets | The window, light and dark themes |
| Pillow, piexif | Photos and their EXIF dates |
| numpy, opencv-contrib-python-headless | Erasing printed dates |
| openpyxl | Excel files |
| python-docx | Word files |
| rdocx | Drawing the pages of a Word document for the preview |
| segno | The QR code in the Support window |
| pywin32 (Windows only) | The Created time of a file; conversion through Microsoft Word |

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

## Build

[`.github/workflows/build.yml`](.github/workflows/build.yml) runs the tests on
Windows and macOS and builds `FreeImageManager.exe` with PyInstaller.
`Free Image Manager.app` is built on a Mac with
[`tools/build_macos.sh`](tools/build_macos.sh), which also signs it with a
Developer ID and has it notarized by Apple; the certificate stays in that
Mac's keychain and is not kept on GitHub. Each built program then checks
itself (`--self-check`): it erases a patch on a picture, writes an Excel file
and a Word file, draws a page and opens its main window without showing it,
so a module lost in packaging is seen at once.

- *Run workflow* on a branch: the Windows program is kept as an artifact of
  the run. Nothing is published.
- A tag `v*`: the Windows program goes into a draft release;
  `tools/build_macos.sh --upload <tag>` adds the macOS one, and the release is
  then published by hand.

## Project structure

```
main.py                    Entry point
app/
  selfcheck.py             The check a packaged build runs on itself
  core/
    library.py             The list of photos shared by the tabs
    imaging.py             Resize, crop, dates, stamps, watermarks
    stamp_eraser.py        Erasing printed dates in the places you select
    batch_processor.py     Saving processed photos
    sheet_view.py          Reading a sheet for the Excel preview
    sheet_layout.py        Where photos go on a sheet
    excel_writer.py        Writing the workbook
    doc_layout.py          Where photos go in a document
    word_writer.py         Building and writing the document
    doc_render.py          Pages, cells and paragraphs of a drawn document
    doc_convert.py         Recognising and converting old .doc files
    support_offer.py       When the Support reminder may be shown
  ui/
    main_window.py         Header, tabs, theme
    photos_tab.py          Photos
    excel_tab.py           Insert into Excel
    grid_preview.py        The sheet preview
    word_tab.py            Insert into Word
    page_preview.py        The page preview
    support.py             The Support window and reminder
tests/
```

---

## Support the project

Free Image Manager is free. The **Support** button in the header opens a window
with a link and a QR code. The program reminds about it rarely: the first time
not sooner than a week after its first start and after 500 photos, then
after 500 photos more and not more often than once in two weeks, and not more
often than once a month after the Support window was opened. It never needs
the internet and sends nothing anywhere.

See also [DONATE.md](DONATE.md).

## License

Free Image Manager is free for everyone — private persons and organisations
alike — under the [GNU General Public License v3](LICENSE).
Copyright © 2026 moskva1988.

It is built on PyQt5 and PyQt-Fluent-Widgets (both GPL v3), Pillow, OpenCV,
openpyxl, python-docx, rdocx and segno; the AI upscale model is Real-ESRGAN
(BSD 3-Clause, `app/models/LICENSE-Real-ESRGAN.txt`).
