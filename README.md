# PDF Sign Offline – sign, fill and redact PDFs offline on Windows (free, no upload)

**Sign PDFs, fill in text and dates, and permanently black out sensitive information – without uploading your documents anywhere.**

PDF Sign Offline is a small, free and open-source PDF editor for Windows that never sends your documents anywhere. Add your handwritten signature (JPG or PNG) to any PDF, type text where you need it, insert today's date, draw, highlight and **truly redact** confidential data. It runs 100% offline as a single portable `.exe`: no installation, no account, no watermark, no upload.

[![Download for Windows](https://img.shields.io/badge/Download-Windows%20.exe-0078d7?style=for-the-badge&logo=windows)](https://github.com/yiz-wu/PDF-sign-offline/releases/latest/download/PDF-Sign-Offline.exe)

![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-blue)
![Platform: Windows](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-lightgrey)
![Offline](https://img.shields.io/badge/works-100%25%20offline-success)
![Python](https://img.shields.io/badge/made%20with-Python-3776ab)

![PDF Sign Offline: a contract with typed name, date, handwritten signature and redacted bank details](docs/screenshot.png)

---

## Why another PDF tool?

Most "sign PDF online" websites ask you to upload contracts, IDs and bank details to someone else's server, add watermarks, or require a subscription. PDF Sign Offline does the same everyday jobs **locally on your PC**:

- ✍️ **Sign a PDF** with your own signature image – save it once, reuse it with one click
- 🔤 **Add text to a PDF** – names, addresses, notes; choose font, size, color, rotation
- 📅 **Insert today's date** with one click
- ⬛ **Redact a PDF** – the *secure redaction* option really deletes the text and images underneath, so they can't be copied, searched or recovered
- 🖊️ **Draw freehand** and add rectangles, highlights or white-out boxes
- 📄 **Initial every page** – copy a signature or date to all pages at once
- 🔒 **Private by design** – nothing is ever sent over the internet; the original file is never modified

## Download

1. Download **[PDF-Sign-Offline.exe](https://github.com/yiz-wu/PDF-sign-offline/releases/latest/download/PDF-Sign-Offline.exe)** (about 24 MB) from the [Releases page](https://github.com/yiz-wu/PDF-sign-offline/releases).
2. Double-click it. That's it – it's portable, so you can also keep it on a USB stick.

> **Windows SmartScreen** may show "Windows protected your PC" the first time, because the program is new and not code-signed. Click **More info → Run anyway**. The full source code is in this repository, and you can build the `.exe` yourself (see below).

Requirements: Windows 10 or 11 (64-bit). The first start takes a few seconds while the program unpacks.

## Features

| | |
|---|---|
| **Signatures** | Load a JPG/PNG of your signature; the white paper background is made transparent automatically. Signatures are saved in a gallery for next time. Resize and rotate freely. |
| **Text** | Click anywhere to type. Edit text in the side panel and see the result live. Helvetica, Times, Courier (regular and bold), any size, color, rotation and opacity. |
| **Date** | Insert today's date (dd/mm/yyyy) with one click. |
| **Redaction** | Draw a rectangle over confidential data. With **Secure redaction** (on by default) the content underneath is removed from the file when you save, not just covered. |
| **Shapes and drawing** | Rectangles with any fill/border color and opacity (great as highlighter or white-out), freehand pen. |
| **Multiple pages** | Page thumbnails, copy any item to all pages (e.g. initials on every page). |
| **Editing** | Move, resize, rotate (snaps to 0°/90°, Shift for 15° steps), duplicate, multi-select (Ctrl+A, Shift+click, drag a box), unlimited undo/redo. |
| **Comfort** | Drag & drop PDFs and signature images onto the window, zoom with Ctrl+mouse wheel, English and Italian interface. |
| **What you see is what you get** | The preview is drawn with the same engine that writes the PDF. |
| **Safe** | The original PDF is never overwritten: you always save a new file (e.g. `contract_signed.pdf`). |

## How to sign a PDF

1. Open the PDF (**Open**, Ctrl+O, or drag it onto the window).
2. Click **+ Add signature…** and choose a photo or scan of your signature. Answer *Yes* to make the white background transparent.
3. Click the page where the signature goes. Drag to move it, use the corner square to resize and the circle to rotate.
4. Use **Text** and **Date** to fill in your name and today's date.
5. Click **Save** – a new PDF is created next to the original.

Next time, your signature is already in the gallery: one click to place it.

## How to redact a PDF (black out sensitive data)

1. Choose **Rectangle** and drag over the text you want to hide.
2. Keep **Secure redaction** checked in the side panel.
3. **Save**. The covered text and images are permanently removed from the new PDF – they can't be selected, copied or found with search.

> Lines drawn with the pen and rectangles *without* secure redaction only cover content visually.

![Saved PDF: name, date and signature added, bank details redacted](docs/result.png)

## Keyboard shortcuts

| Shortcut | Action |
|---|---|
| Ctrl+O / Ctrl+S | Open / save as new PDF |
| Ctrl+Z / Ctrl+Y | Undo / redo |
| Ctrl+A | Select all items on the page |
| Shift+click | Add to / remove from selection |
| Ctrl+D | Duplicate |
| Delete or Backspace | Delete |
| Arrow keys | Move by 1 pt (Shift: 10 pt) |
| + / − | Make bigger / smaller |
| V · T · R · P | Select · Text · Rectangle · Pen |
| Page Up / Page Down | Previous / next page |
| Ctrl+mouse wheel, Ctrl+0 | Zoom, fit width |
| Esc | Cancel / back to Select |

## FAQ

**Is it really free?** Yes. Free and open source under the AGPL-3.0 license, no ads, no watermark, no limits.

**Are my files uploaded anywhere?** No. The program has no network features at all: your PDFs and signatures stay on your computer. Saved signatures are kept in `%APPDATA%\PDF Sign Offline\signatures`.

**Is redaction really permanent?** With *Secure redaction* enabled, yes: when saving, the text, images and vector graphics under the rectangle are removed from the page content (using MuPDF's redaction engine), not just hidden under a black box.

**Is this a legally binding digital signature?** It places an image of your handwritten signature on the document, like signing a printout and scanning it. It does **not** create a cryptographic digital signature (certificate-based, e.g. PAdES / eIDAS qualified signatures). Whether a handwritten-style signature is enough depends on your document and country.

**Does it work on macOS or Linux?** The `.exe` is for Windows. The source is Python and Tkinter, so it can run elsewhere with small changes (contributions welcome).

**Can I fill in PDF forms?** You can type text anywhere on the page, which works for any form, including scanned ones. Interactive form fields (AcroForms) are not edited directly.

## Build from source

Requires [Python 3.10+](https://www.python.org/) on Windows.

```bat
git clone https://github.com/yiz-wu/PDF-sign-offline.git
cd PDF-sign-offline
run_from_source.bat        :: run the program (creates a virtual environment on first run)
build_exe.bat              :: build dist\PDF-Sign-Offline.exe and self-test it
```

Project layout:

| File | Purpose |
|---|---|
| `pdf_sign_offline.py` | The whole application (Tkinter UI + PDF engine) |
| `make_assets.py` | Generates the icon and the pen cursor |
| `build_exe.py` / `build_exe.bat` | Builds the single-file `.exe` with PyInstaller; compresses the PDF engine with LZMA to keep it small; runs a self-test on the result |
| `requirements.txt` | Python dependencies |

Built with [PyMuPDF](https://github.com/pymupdf/PyMuPDF) (MuPDF), [Pillow](https://python-pillow.org/), [tkinterdnd2](https://github.com/Eliav2/tkinterdnd2) and [PyInstaller](https://pyinstaller.org/).

## Contributing

Bug reports, ideas and pull requests are welcome – please open an [issue](https://github.com/yiz-wu/PDF-sign-offline/issues).

## License

PDF Sign Offline is released under the **[GNU AGPL-3.0](LICENSE)**. It uses PyMuPDF / MuPDF by Artifex, which is also licensed under AGPL-3.0.

## Contact

Yizhou Wu – [yizhouwu955@gmail.com](mailto:yizhouwu955@gmail.com) – [github.com/yiz-wu](https://github.com/yiz-wu)

---

## 🇮🇹 In italiano

**PDF Sign Offline** è un programma gratuito e open source per Windows che permette di **firmare un PDF** con l'immagine della propria firma, **aggiungere testo e data**, disegnare e **oscurare in modo sicuro** i dati riservati (IBAN, codice fiscale, indirizzi). Funziona **offline**, è un unico file `.exe` portatile da avviare con un doppio clic: niente installazione, niente account, nessun caricamento dei documenti su siti esterni.

- **Scarica:** [PDF-Sign-Offline.exe](https://github.com/yiz-wu/PDF-sign-offline/releases/latest/download/PDF-Sign-Offline.exe). Se Windows mostra "Windows ha protetto il PC", clicca *Ulteriori informazioni → Esegui comunque*.
- **Lingua:** scegli *Italiano* nella schermata iniziale (o dal menu *Language*).
- **Firmare un PDF:** apri il PDF, *+ Aggiungi firma…*, scegli la foto o scansione della firma, clicca sulla pagina, poi *Salva*. La firma resta nella raccolta per le volte successive.
- **Oscurare un PDF:** strumento *Rettangolo* sopra il testo da nascondere, con *Oscuramento sicuro* attivo: al salvataggio il contenuto sotto viene eliminato davvero.
- Il PDF originale non viene mai modificato: si salva sempre un nuovo file.

<!--
Keywords: sign pdf, add signature to pdf, pdf signer, sign pdf offline, sign pdf without uploading,
free pdf editor windows, portable pdf editor, add text to pdf, fill pdf, insert date in pdf,
redact pdf, pdf redaction tool, black out text in pdf, remove sensitive information from pdf,
firmare pdf, aggiungere firma a pdf, oscurare pdf, editor pdf gratuito
-->
