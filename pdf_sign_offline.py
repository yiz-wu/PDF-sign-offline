"""PDF Sign Offline - adds text, signatures (JPEG/PNG), dates, rectangles and freehand lines to a PDF.
Interfaccia in inglese (predefinita) o italiano: menu Language / Lingua.

Struttura:
  - motore: Item, draw_on_page, write_pdf (lo stesso codice disegna l'anteprima e il PDF finale)
  - App: interfaccia Tkinter
Il PDF originale non viene mai modificato: si salva sempre in un nuovo file.
"""

import copy
import glob
import shutil
import io
import json
import math
import os
import sys
import time
import webbrowser
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk



def _unpack_engine():
    """Nell'exe il motore PDF è compresso con LZMA (molto più compatto dello zlib di PyInstaller):
    lo si scompatta nella cartella temporanea dell'exe prima di importarlo."""
    base = getattr(sys, "_MEIPASS", None)
    if not base:
        return
    import lzma
    import shutil
    for name in ("mupdfcpp64.dll", "_mupdf.pyd"):
        dst = os.path.join(base, "pymupdf", name)
        if os.path.exists(dst + ".xz") and not os.path.exists(dst):
            with lzma.open(dst + ".xz") as src, open(dst, "wb") as out:
                shutil.copyfileobj(src, out, 1 << 20)


_unpack_engine()
import pymupdf as fitz  # noqa: E402
from PIL import Image, ImageTk

try:                                   # trascinamento file nella finestra (facoltativo)
    from tkinterdnd2 import DND_FILES, TkinterDnD
except Exception:
    TkinterDnD = None

APP_TITLE = "PDF Sign Offline"
APP_VERSION = "1.0.0"
APP_URL = "https://github.com/yiz-wu/PDF-sign-offline"
AUTHOR_EMAIL = "yizhouwu955@gmail.com"
AUTHOR_GITHUB = "https://github.com/yiz-wu"
_APPDATA = os.environ.get("APPDATA") or os.path.expanduser("~")
APP_DIR = os.path.join(_APPDATA, "PDF Sign Offline")
SIG_DIR = os.path.join(APP_DIR, "signatures")
CFG_PATH = os.path.join(APP_DIR, "settings.json")
OLD_APP_DIR = os.path.join(_APPDATA, "PDF Firma")      # nome usato dalle prime versioni
RES_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))   # icona e cursore

PAGE_MARGIN = 20      # px attorno alla pagina sul canvas
HANDLE = 6            # mezza larghezza (px) delle maniglie
ROT_DIST = 28         # px fra il bordo e la maniglia di rotazione
LINE_H = 1.2          # interlinea del testo (x dimensione carattere)
SEL_COLOR = "#0078d7"
SWATCHES = ["#000000", "#ffffff", "#d32f2f", "#1565c0", "#2e7d32", "#fdd835"]

DEFAULT_STYLE = {
    "text": {"size": 12.0, "color": "#000000", "font": "helv", "opacity": 1.0},
    "image": {"opacity": 1.0},
    "rect": {"fill": "#000000", "stroke": None, "width": 1.0, "opacity": 1.0, "secure": True},
    "pen": {"color": "#000000", "width": 3.0, "opacity": 1.0},
}


# ===================================================================== utilità
def rgb(hexcol):
    return tuple(int(hexcol[i:i + 2], 16) / 255 for i in (1, 3, 5))


def rot_vec(dx, dy, angle):
    """Ruota un vettore di 'angle' gradi in senso antiorario (come lo si vede a schermo)."""
    a = math.radians(angle)
    c, s = math.cos(a), math.sin(a)
    return dx * c + dy * s, -dx * s + dy * c


def norm_angle(a):
    a = (a + 180) % 360 - 180
    return 180.0 if a == -180 else a


def parse_float(s):
    try:
        return float(str(s).replace(",", "."))
    except ValueError:
        return None


_fonts = {}


def get_font(name):
    if name not in _fonts:
        _fonts[name] = fitz.Font(name)
    return _fonts[name]


def migrate_old_data():
    """Le prime versioni si chiamavano «PDF Firma»: copia firme e impostazioni nella nuova cartella."""
    if os.path.isdir(OLD_APP_DIR) and not os.path.exists(APP_DIR):
        try:
            os.makedirs(SIG_DIR, exist_ok=True)
            for f in glob.glob(os.path.join(OLD_APP_DIR, "firme", "*.png")):
                shutil.copy2(f, SIG_DIR)
            old_cfg = os.path.join(OLD_APP_DIR, "impostazioni.json")
            if os.path.exists(old_cfg):
                shutil.copy2(old_cfg, CFG_PATH)
        except OSError:
            pass


def load_cfg():
    migrate_old_data()
    try:
        with open(CFG_PATH, encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception:
        cfg = {}
    cfg.setdefault("last_dir", os.path.expanduser("~"))
    cfg.setdefault("sig_widths", {})
    style = copy.deepcopy(DEFAULT_STYLE)
    for k, v in cfg.get("style", {}).items():
        if k in style:
            style[k].update({kk: vv for kk, vv in v.items() if kk in style[k]})
    cfg["style"] = style
    return cfg


def save_cfg(cfg):
    try:
        os.makedirs(APP_DIR, exist_ok=True)
        with open(CFG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception:
        pass


# ===================================================================== elementi
class Item:
    """Elemento aggiunto al PDF. Coordinate in punti PDF, origine in alto a sinistra
    della pagina così come è visualizzata. (x, y, w, h) è il riquadro NON ruotato;
    la rotazione (gradi, antiorario) avviene attorno al suo centro."""

    def __init__(self, kind, page=0, x=0.0, y=0.0, style=None):
        self.kind, self.page, self.x, self.y = kind, page, x, y
        self.w = self.h = 0.0
        self.angle = 0.0
        self.opacity = 1.0
        self.text, self.size, self.color, self.font = "", 12.0, "#000000", "helv"   # testo / penna
        self.image, self.sig = None, None                                            # firma
        self.fill, self.stroke, self.width, self.secure = "#000000", None, 1.0, False  # rettangolo / penna
        self.pts = []            # penna: punti relativi a (x, y)
        self.cid = None          # id sul canvas
        self.tkimg = None
        if style:
            for k, v in style.items():
                setattr(self, k, v)

    def clone(self):
        c = copy.copy(self)
        c.pts = list(self.pts)
        c.cid = c.tkimg = None
        return c

    def style(self):
        return {k: getattr(self, k) for k in DEFAULT_STYLE[self.kind]}

    @property
    def rotatable(self):
        return self.kind in ("text", "image")

    def layout(self):
        """Ricalcola il riquadro del testo con le metriche del font PDF."""
        if self.kind != "text":
            return
        f = get_font(self.font)
        lines = self.text.split("\n")
        self.w = max([f.text_length(l, fontsize=self.size) for l in lines] + [self.size * 0.3])
        self.h = (f.ascender - f.descender) * self.size + (len(lines) - 1) * LINE_H * self.size

    def center(self):
        return self.x + self.w / 2, self.y + self.h / 2

    def corners(self):
        """Angoli del riquadro ruotato: alto-sx, alto-dx, basso-dx, basso-sx."""
        cx, cy = self.center()
        hw, hh = self.w / 2, self.h / 2
        out = []
        for dx, dy in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)):
            rx, ry = rot_vec(dx, dy, self.angle)
            out.append((cx + rx, cy + ry))
        return out

    def outer_rect(self):
        """Riquadro allineato agli assi che contiene l'elemento ruotato (senza spessori)."""
        if self.rotatable:
            xs, ys = zip(*self.corners())
            return fitz.Rect(min(xs), min(ys), max(xs), max(ys))
        return fitz.Rect(self.x, self.y, self.x + self.w, self.y + self.h)

    def bbox(self):
        """Area occupata a video, spessori compresi."""
        r = self.outer_rect()
        pad = 1.0
        if self.kind == "pen" or (self.kind == "rect" and self.stroke):
            pad += self.width / 2
        return fitz.Rect(r.x0 - pad, r.y0 - pad, r.x1 + pad, r.y1 + pad)

    def contains(self, px, py, tol):
        if self.kind == "pen":
            pts = [(self.x + dx, self.y + dy) for dx, dy in self.pts]
            lim = self.width / 2 + tol
            if len(pts) == 1:
                return math.dist(pts[0], (px, py)) <= lim
            return any(seg_dist(px, py, a, b) <= lim for a, b in zip(pts, pts[1:]))
        cx, cy = self.center()
        ux, uy = rot_vec(px - cx, py - cy, -self.angle)
        return abs(ux) <= self.w / 2 + tol and abs(uy) <= self.h / 2 + tol

    def matrix(self):
        """Rotazione attorno al centro, in coordinate di visualizzazione."""
        cx, cy = self.center()
        return fitz.Matrix(1, 0, 0, 1, -cx, -cy) * fitz.Matrix(-self.angle) * fitz.Matrix(1, 0, 0, 1, cx, cy)

    def reanchor(self, a):
        """Riposiziona in modo che l'angolo alto-sinistro (ruotato) cada nel punto a."""
        rx, ry = rot_vec(self.w / 2, self.h / 2, self.angle)
        self.x, self.y = a[0] + rx - self.w / 2, a[1] + ry - self.h / 2


def seg_dist(px, py, a, b):
    (ax, ay), (bx, by) = a, b
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0 if L == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L))
    return math.dist((px, py), (ax + t * dx, ay + t * dy))


def image_variant(img, angle, opacity, size=None, fast=False):
    if size:
        img = img.resize(size, Image.BILINEAR if fast else Image.LANCZOS)
    if angle % 360:
        img = img.rotate(angle, expand=True, resample=Image.BILINEAR if fast else Image.BICUBIC)
    if opacity < 1:
        img = img.copy()
        img.putalpha(img.getchannel("A").point(lambda v: int(v * opacity)))
    return img


def draw_on_page(page, it, m, rot=0):
    """Disegna l'elemento sulla pagina. m porta le coordinate di visualizzazione
    in quelle della pagina; rot è la rotazione della pagina (solo per le immagini)."""
    op = it.opacity
    if it.kind == "text":
        t = it.matrix() * m
        # morph lavora con l'asse y verso l'alto: si ribalta la parte lineare
        lin = fitz.Matrix(t.a, -t.b, -t.c, t.d, 0, 0)
        q = fitz.Point(it.x, it.y + get_font(it.font).ascender * it.size) * t
        page.insert_text(q, it.text, fontsize=it.size, fontname=it.font, color=rgb(it.color),
                         lineheight=LINE_H, fill_opacity=op, stroke_opacity=op, morph=(q, lin))
    elif it.kind == "image":
        buf = io.BytesIO()
        image_variant(it.image, it.angle, op).save(buf, format="PNG")
        page.insert_image(it.outer_rect() * m, stream=buf.getvalue(), keep_proportion=False, rotate=rot)
    elif it.kind == "rect":
        if not (it.fill or it.stroke):
            return
        page.draw_rect(fitz.Rect(it.x, it.y, it.x + it.w, it.y + it.h) * m,
                       color=rgb(it.stroke) if it.stroke else None,
                       fill=rgb(it.fill) if it.fill else None,
                       width=it.width if it.stroke else 0, fill_opacity=op, stroke_opacity=op)
    elif it.kind == "pen":
        pts = [fitz.Point(it.x + dx, it.y + dy) * m for dx, dy in it.pts]
        if len(pts) == 1:
            pts.append(pts[0] + (0.01, 0))
        sh = page.new_shape()
        sh.draw_polyline(pts)
        sh.finish(color=rgb(it.color), width=it.width, lineCap=1, lineJoin=1, closePath=False,
                  stroke_opacity=op)
        sh.commit()


def render_vector(it, zoom):
    """Anteprima esatta: disegna l'elemento su una pagina temporanea e la rasterizza."""
    b = it.bbox()
    doc = fitz.open()
    page = doc.new_page(width=max(b.width, 1), height=max(b.height, 1))
    draw_on_page(page, it, fitz.Matrix(1, 0, 0, 1, -b.x0, -b.y0))
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=True)
    doc.close()
    return tk.PhotoImage(data=pix.tobytes("png")), b


def write_pdf(src_path, password, items, out_path):
    doc = fitz.open(src_path)
    if doc.needs_pass:
        doc.authenticate(password or "")
    for pno in sorted({it.page for it in items}):
        page = doc[pno]
        m = page.derotation_matrix
        its = [it for it in items if it.page == pno]
        secure = [it for it in its if it.kind == "rect" and it.secure]
        for it in secure:   # elimina davvero testo, immagini e grafica sotto il rettangolo
            page.add_redact_annot(fitz.Rect(it.x, it.y, it.x + it.w, it.y + it.h) * m, fill=False)
        if secure:
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS,
                                  graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED)
        for it in its:
            draw_on_page(page, it, m, page.rotation)
    doc.save(out_path, garbage=3, deflate=True)
    doc.close()


def whiten_to_alpha(img, threshold=200):
    """Rende trasparenti i pixel chiari (lo sfondo della carta), sfumando i bordi."""
    alpha = img.convert("L").point(
        lambda v: 255 if v <= threshold else max(0, int(255 * (255 - v) / (255 - threshold))))
    out = img.copy()
    out.putalpha(alpha)
    return out


def crop_to_content(img):
    bbox = img.getchannel("A").getbbox()
    return img.crop(bbox) if bbox else img


# ===================================================================== testi (inglese / italiano)
STR = {
    # menu
    "m_file": ("File", "File"), "m_edit": ("Edit", "Modifica"), "m_view": ("View", "Visualizza"),
    "m_lang": ("Language", "Lingua"), "m_help": ("Help", "Aiuto"),
    "open": ("Open…", "Apri…"), "save_as": ("Save as…", "Salva con nome…"), "exit": ("Exit", "Esci"),
    "undo": ("Undo", "Annulla"), "redo": ("Redo", "Ripeti"),
    "select_all": ("Select all on this page", "Seleziona tutto nella pagina"),
    "duplicate": ("Duplicate", "Duplica"), "delete": ("Delete", "Elimina"),
    "copy_all": ("Copy to all pages", "Copia su tutte le pagine"),
    "zoom_in": ("Zoom in", "Ingrandisci"), "zoom_out": ("Zoom out", "Riduci"), "fit": ("Fit width", "Adatta alla larghezza"),
    "shortcuts": ("Keyboard shortcuts", "Scorciatoie da tastiera"), "about": ("About", "Informazioni"),
    # barra strumenti
    "b_open": ("Open", "Apri"), "b_save": ("Save", "Salva"),
    "t_select": ("Select", "Seleziona"), "t_text": ("Text", "Testo"), "t_date": ("Date", "Data"),
    "t_sign": ("Signature", "Firma"), "t_rect": ("Rectangle", "Rettangolo"), "t_pen": ("Pen", "Penna"),
    "tip_open": ("Open a PDF  (Ctrl+O)", "Apri un PDF  (Ctrl+O)"),
    "tip_save": ("Save as a new PDF; the original is not changed  (Ctrl+S)",
                 "Salva come nuovo PDF; l'originale non cambia  (Ctrl+S)"),
    "tip_select": ("Select and move items  (V)", "Seleziona e sposta gli elementi  (V)"),
    "tip_text": ("Add text  (T)", "Aggiungi un testo  (T)"),
    "tip_date": ("Insert today's date", "Inserisci la data di oggi"),
    "tip_sign": ("Insert a saved signature", "Inserisci una firma salvata"),
    "tip_rect": ("Draw a rectangle, e.g. to hide content  (R)", "Disegna un rettangolo, es. per nascondere  (R)"),
    "tip_pen": ("Draw freehand  (P)", "Disegna a mano libera  (P)"),
    "tip_undo": ("Undo  (Ctrl+Z)", "Annulla  (Ctrl+Z)"), "tip_redo": ("Redo  (Ctrl+Y)", "Ripeti  (Ctrl+Y)"),
    "tip_prev": ("Previous page  (Page Up)", "Pagina precedente  (Pag↑)"),
    "tip_next": ("Next page  (Page Down)", "Pagina successiva  (Pag↓)"),
    "tip_zout": ("Zoom out  (Ctrl+−)", "Riduci  (Ctrl+−)"), "tip_zin": ("Zoom in  (Ctrl++)", "Ingrandisci  (Ctrl++)"),
    "tip_fit": ("Fit width  (Ctrl+0)", "Adatta alla larghezza  (Ctrl+0)"),
    # benvenuto e pannelli
    "welcome_title": ("Sign and annotate your PDFs", "Firma e annota i tuoi PDF"),
    "welcome_btn": ("Open a PDF…", "Apri un PDF…"),
    "welcome_drop": ("or drag a PDF file here", "oppure trascina qui un file PDF"),
    "tab_sigs": ("Signatures", "Firme"), "tab_pages": ("Pages", "Pagine"),
    "contact": ("Contact", "Contatti"),
    "add_sig": ("+ Add signature…", "+ Aggiungi firma…"), "add_sig_menu": ("Add a new signature…", "Aggiungi una nuova firma…"),
    "sig_hint": ("Click a signature, then click on the page.", "Clicca una firma, poi clicca sulla pagina."),
    "no_sigs": ("No saved signatures yet.", "Nessuna firma salvata."),
    "sig_insert": ("Insert on page", "Inserisci nella pagina"),
    "sig_delete": ("Remove from the list", "Elimina dalla raccolta"),
    "sig_delete_q": ("Remove this signature from the list?\n(PDFs you already saved won't change)",
                     "Eliminare questa firma dalla raccolta?\n(i PDF già salvati non cambiano)"),
    # dialoghi
    "choose_sig": ("Choose the signature image", "Scegli l'immagine della firma"),
    "images": ("Images", "Immagini"), "all_files": ("All files", "Tutti i file"),
    "whiten_q": ("Make the white background of the signature transparent?\n"
                 "(recommended for photos or scans on white paper)",
                 "Rendere trasparente lo sfondo bianco della firma?\n"
                 "(consigliato per foto o scansioni su carta bianca)"),
    "img_err": ("Cannot open the image:\n{e}", "Impossibile aprire l'immagine:\n{e}"),
    "pdf_err": ("Cannot open the file:\n{e}", "Impossibile aprire il file:\n{e}"),
    "pw_q": ("This PDF is protected. Password:", "Il PDF è protetto. Password:"),
    "pw_bad": ("Wrong password.", "Password errata."),
    "open_first": ("Open a PDF first.", "Apri prima un PDF."),
    "open_title": ("Open PDF", "Apri PDF"), "save_title": ("Save PDF", "Salva PDF"),
    "same_name": ("Choose a name different from the original file.", "Scegli un nome diverso dal file originale."),
    "save_err": ("Error while saving:\n{e}", "Errore nel salvataggio:\n{e}"),
    "saved": ("Saved: {p}", "Salvato: {p}"),
    "open_saved_q": ("PDF saved. Open it now?", "PDF salvato. Vuoi aprirlo?"),
    "suffix": ("_signed", "_firmato"),
    "discard_q": ("There are unsaved changes. Continue without saving?",
                  "Ci sono modifiche non salvate. Continuare senza salvare?"),
    # suggerimenti in basso
    "h_pending": ("Click on the page to place it  ·  Esc to cancel", "Clicca sulla pagina per posizionarlo  ·  Esc per annullare"),
    "h_text": ("Click where you want to write  ·  Esc to stop", "Clicca dove vuoi scrivere  ·  Esc per smettere"),
    "h_rect": ("Drag to draw a rectangle  ·  Esc to stop", "Trascina per disegnare un rettangolo  ·  Esc per smettere"),
    "h_pen": ("Hold the left button and draw  ·  Esc to stop", "Tieni premuto il tasto sinistro e disegna  ·  Esc per smettere"),
    "h_one": ("Drag to move  ·  square: resize  ·  circle: rotate", "Trascina per spostare  ·  quadratino: ridimensiona  ·  cerchio: ruota"),
    "h_one_norot": ("Drag to move  ·  square: resize", "Trascina per spostare  ·  quadratino: ridimensiona"),
    "h_pen_sel": ("Drag to move", "Trascina per spostare"),
    "h_multi": ("{n} items selected  ·  drag to move them together", "{n} elementi selezionati  ·  trascinali per spostarli insieme"),
    "h_idle": ("Click an item to select it, or choose a tool above", "Clicca un elemento per selezionarlo, o scegli uno strumento in alto"),
    "h_rotation": ("Rotation: {a}°", "Rotazione: {a}°"),
    "h_copied": ("Copied to {n} other pages  ·  Ctrl+Z to undo", "Copiato su altre {n} pagine  ·  Ctrl+Z per annullare"),
    # pannello proprietà
    "k_text": ("Text", "Testo"), "k_image": ("Signature", "Firma"), "k_rect": ("Rectangle", "Rettangolo"),
    "k_pen": ("Freehand line", "Linea a mano libera"),
    "next_style": ("Style for new items", "Stile dei prossimi elementi"),
    "multi_title": ("{n} items selected", "{n} elementi selezionati"),
    "p_text": ("Text (updates as you type)", "Testo (si aggiorna mentre scrivi)"),
    "p_font": ("Font", "Carattere"), "p_size": ("Size", "Dimensione"), "p_color": ("Color", "Colore"),
    "p_rotation": ("Rotation (°)", "Rotazione (°)"), "p_opacity": ("Opacity", "Opacità"),
    "p_width_mm": ("Width (mm)", "Larghezza (mm)"), "p_fill": ("Fill", "Riempimento"), "p_border": ("Border", "Bordo"),
    "p_border_w": ("Border width", "Spessore bordo"), "p_thickness": ("Thickness", "Spessore"),
    "p_secure": ("Secure redaction", "Oscuramento sicuro"),
    "p_secure_help": ("When saving, really removes the text and images under the rectangle: they can no "
                      "longer be copied or found by search. Without this option the content is only covered.",
                      "Al salvataggio elimina davvero testo e immagini sotto il rettangolo: non si potranno "
                      "più copiare né ritrovare con la ricerca. Senza questa opzione il contenuto è solo coperto."),
    "p_pen_help": ("Lines only cover visually: the text underneath stays in the PDF. To really hide it, "
                   "use a Rectangle with “Secure redaction”.",
                   "Le linee coprono solo alla vista: il testo sotto resta nel PDF. Per nascondere davvero "
                   "usa un Rettangolo con «Oscuramento sicuro»."),
    "f_helv": ("Helvetica", "Helvetica"), "f_hebo": ("Helvetica bold", "Helvetica grassetto"),
    "f_tiro": ("Times", "Times"), "f_tibo": ("Times bold", "Times grassetto"), "f_cour": ("Courier", "Courier"),
    "shortcuts_text": (
        "Ctrl+O\tOpen a PDF\n"
        "Ctrl+S\tSave as a new PDF\n"
        "Ctrl+Z / Ctrl+Y\tUndo / Redo\n"
        "Ctrl+A\tSelect all items on the page\n"
        "Shift+click\tAdd to / remove from selection\n"
        "Ctrl+D\tDuplicate\n"
        "Delete or Backspace\tDelete\n"
        "Arrows\tMove by 1 pt (Shift: 10 pt)\n"
        "+ / −\tBigger / smaller\n"
        "Shift while rotating\tSteps of 15°\n"
        "V  T  R  P\tSelect, Text, Rectangle, Pen\n"
        "Page Up / Page Down\tPrevious / next page\n"
        "Ctrl+wheel, Ctrl+0\tZoom, fit width\n"
        "Esc\tCancel / back to Select",
        "Ctrl+O\tApri un PDF\n"
        "Ctrl+S\tSalva come nuovo PDF\n"
        "Ctrl+Z / Ctrl+Y\tAnnulla / Ripeti\n"
        "Ctrl+A\tSeleziona tutto nella pagina\n"
        "Maiusc+clic\tAggiungi / togli dalla selezione\n"
        "Ctrl+D\tDuplica\n"
        "Canc o Backspace\tElimina\n"
        "Frecce\tSposta di 1 pt (Maiusc: 10 pt)\n"
        "+ / −\tIngrandisci / rimpicciolisci\n"
        "Maiusc mentre ruoti\tScatti di 15°\n"
        "V  T  R  P\tSeleziona, Testo, Rettangolo, Penna\n"
        "Pag↑ / Pag↓\tPagina precedente / successiva\n"
        "Ctrl+rotella, Ctrl+0\tZoom, adatta alla larghezza\n"
        "Esc\tAnnulla / torna a Seleziona"),
    "about_text": ("PDF Sign Offline {v}\n\nAdd signatures, text, dates, rectangles and drawings to PDF files, "
                   "and redact sensitive content. Works offline: your files never leave your computer.\n"
                   "The original file is never modified: changes are saved to a new PDF.\n\n"
                   "Free and open source (AGPL-3.0)\n{url}",
                   "PDF Sign Offline {v}\n\nAggiunge firme, testi, date, rettangoli e disegni ai PDF "
                   "e oscura i contenuti riservati. Funziona offline: i file non lasciano mai il tuo computer.\n"
                   "Il file originale non viene mai modificato: le modifiche vanno in un nuovo PDF.\n\n"
                   "Gratuito e open source (AGPL-3.0)\n{url}"),
}
FONT_CODES = ["helv", "hebo", "tiro", "tibo", "cour"]
LANGS = {"en": 0, "it": 1}


class Tooltip:
    def __init__(self, widget, text_fn):
        self.w, self.text_fn, self.tip, self.job = widget, text_fn, None, None
        widget.bind("<Enter>", self.schedule, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")

    def schedule(self, e=None):
        self.hide()
        self.job = self.w.after(550, self.show)

    def show(self):
        x = self.w.winfo_rootx() + 4
        y = self.w.winfo_rooty() + self.w.winfo_height() + 4
        self.tip = tw = tk.Toplevel(self.w)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        tk.Label(tw, text=self.text_fn(), bg="#ffffe1", relief="solid", bd=1, padx=6, pady=2,
                 font=("Segoe UI", 9)).pack()

    def hide(self, e=None):
        if self.job:
            self.w.after_cancel(self.job)
            self.job = None
        if self.tip:
            self.tip.destroy()
            self.tip = None


# ===================================================================== applicazione
class App:
    THUMB_W = 100

    def __init__(self, root):
        self.root = root
        self.cfg = load_cfg()
        self.cfg.setdefault("lang", "en")
        self.style = self.cfg["style"]
        self.doc = self.path = self.password = None
        self.page_no = 0
        self.zoom = 1.3
        self.items = []
        self.selected = None         # elemento selezionato (selezione singola)
        self.multi = []              # selezione multipla (Ctrl+A, Maiusc+clic, riquadro)
        self.pending = None          # elemento che segue il mouse in attesa del clic
        self.drag = None
        self.undo_stack, self.redo_stack, self.last_group = [], [], None
        self.dirty = False
        self.page_img = None
        self.sig_thumbs, self.sig_menu_imgs = [], []
        self.thumb_imgs, self.thumb_pos, self._thumb_job = [], [], None
        self._building = False
        self.tool = tk.StringVar(value="select")
        self.lang_var = tk.StringVar(value=self.cfg["lang"])
        self.pen_cursor = "crosshair"
        try:                     # matita con la punta in alto a sinistra (creata da make_assets.py)
            spec = ("@" + os.path.join(RES_DIR, "pen.cur").replace("\\", "/"),)
            tk.Label(root).configure(cursor=spec)          # verifica che Tk lo accetti
            self.pen_cursor = spec
        except Exception:
            pass

        root.title(APP_TITLE)
        root.geometry("1280x860")
        root.minsize(900, 600)
        self.tool.trace_add("write", lambda *a: self.on_tool_change())
        self.build_ui()

    def tr(self, key, **kw):
        s = STR[key][LANGS.get(self.cfg["lang"], 0)]
        return s.format(**kw) if kw else s

    # ----------------------------------------------------------------- interfaccia
    def build_ui(self):
        r = self.root
        for w in r.winfo_children():
            w.destroy()
        tr = self.tr
        style = ttk.Style()
        style.configure("Tool.TButton", padding=(10, 4))
        style.configure("Tool.Toolbutton", padding=(10, 4))
        style.configure("Hint.TLabel", foreground="#666")
        style.configure("Title.TLabel", font=("Segoe UI", 10, "bold"))
        style.configure("Icon.TButton", font=("Segoe UI Symbol", 12), padding=(4, 0))

        # --- menu
        mb = tk.Menu(r)
        m = tk.Menu(mb, tearoff=0)
        m.add_command(label=tr("open"), accelerator="Ctrl+O", command=self.open_pdf)
        m.add_command(label=tr("save_as"), accelerator="Ctrl+S", command=self.save_pdf)
        m.add_separator()
        m.add_command(label=tr("exit"), command=self.on_close)
        mb.add_cascade(label=tr("m_file"), menu=m)
        m = tk.Menu(mb, tearoff=0)
        m.add_command(label=tr("undo"), accelerator="Ctrl+Z", command=self.undo)
        m.add_command(label=tr("redo"), accelerator="Ctrl+Y", command=self.redo)
        m.add_separator()
        m.add_command(label=tr("select_all"), accelerator="Ctrl+A", command=self.select_all)
        m.add_command(label=tr("duplicate"), accelerator="Ctrl+D", command=self.duplicate)
        m.add_command(label=tr("copy_all"), command=self.copy_to_all_pages)
        m.add_command(label=tr("delete"), accelerator="Del", command=self.delete_selected)
        mb.add_cascade(label=tr("m_edit"), menu=m)
        m = tk.Menu(mb, tearoff=0)
        m.add_command(label=tr("zoom_in"), accelerator="Ctrl++", command=lambda: self.set_zoom(self.zoom * 1.2))
        m.add_command(label=tr("zoom_out"), accelerator="Ctrl+−", command=lambda: self.set_zoom(self.zoom / 1.2))
        m.add_command(label=tr("fit"), accelerator="Ctrl+0", command=self.fit_width)
        mb.add_cascade(label=tr("m_view"), menu=m)
        m = tk.Menu(mb, tearoff=0)
        m.add_radiobutton(label="English", value="en", variable=self.lang_var, command=self.change_language)
        m.add_radiobutton(label="Italiano", value="it", variable=self.lang_var, command=self.change_language)
        mb.add_cascade(label=tr("m_lang"), menu=m)
        m = tk.Menu(mb, tearoff=0)
        m.add_command(label=tr("shortcuts"), command=self.show_shortcuts)
        m.add_command(label=tr("about"), command=lambda: messagebox.showinfo(APP_TITLE, tr("about_text", v=APP_VERSION, url=APP_URL)))
        mb.add_cascade(label=tr("m_help"), menu=m)
        r.configure(menu=mb)

        # --- barra strumenti essenziale
        bar = ttk.Frame(r, padding=(6, 5))
        bar.pack(side="top", fill="x")
        ttk.Separator(r).pack(side="top", fill="x")

        def button(parent, key, cmd, tip, side="left", style_="Tool.TButton"):
            b = ttk.Button(parent, text=tr(key), command=cmd, style=style_)
            b.pack(side=side, padx=2)
            Tooltip(b, lambda: tr(tip))
            return b

        button(bar, "b_open", self.open_pdf, "tip_open")
        button(bar, "b_save", self.save_pdf, "tip_save")
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=10)
        for key, val, tip in (("t_select", "select", "tip_select"), ("t_text", "text", "tip_text")):
            b = ttk.Radiobutton(bar, text=tr(key), value=val, variable=self.tool, style="Tool.Toolbutton")
            b.pack(side="left", padx=1)
            Tooltip(b, lambda tip=tip: tr(tip))
        button(bar, "t_date", self.add_date, "tip_date", style_="Tool.Toolbutton")
        self.sign_btn = button(bar, "t_sign", self.signature_dropdown, "tip_sign", style_="Tool.Toolbutton")
        for key, val, tip in (("t_rect", "rect", "tip_rect"), ("t_pen", "pen", "tip_pen")):
            b = ttk.Radiobutton(bar, text=tr(key), value=val, variable=self.tool, style="Tool.Toolbutton")
            b.pack(side="left", padx=1)
            Tooltip(b, lambda tip=tip: tr(tip))
        self.redo_btn = ttk.Button(bar, text="↷", width=3, command=self.redo, style="Icon.TButton")
        self.redo_btn.pack(side="right", padx=1)
        Tooltip(self.redo_btn, lambda: tr("tip_redo"))
        self.undo_btn = ttk.Button(bar, text="↶", width=3, command=self.undo, style="Icon.TButton")
        self.undo_btn.pack(side="right", padx=1)
        Tooltip(self.undo_btn, lambda: tr("tip_undo"))

        # --- barra in basso: suggerimento a sinistra, pagine e zoom a destra
        bottom = ttk.Frame(r, padding=(6, 2))
        bottom.pack(side="bottom", fill="x")
        ttk.Separator(r).pack(side="bottom", fill="x")
        self.status = ttk.Label(bottom, style="Hint.TLabel")
        self.status.pack(side="left")
        self.nav = nav = ttk.Frame(bottom)

        def small(text, cmd, tip):
            b = ttk.Button(nav, text=text, width=3, command=cmd)
            b.pack(side="left", padx=1)
            Tooltip(b, lambda: tr(tip))

        small("◀", lambda: self.goto(self.page_no - 1), "tip_prev")
        self.page_lbl = ttk.Label(nav, width=8, anchor="center")
        self.page_lbl.pack(side="left")
        small("▶", lambda: self.goto(self.page_no + 1), "tip_next")
        ttk.Separator(nav, orient="vertical").pack(side="left", fill="y", padx=8)
        small("−", lambda: self.set_zoom(self.zoom / 1.2), "tip_zout")
        self.zoom_lbl = ttk.Label(nav, width=6, anchor="center")
        self.zoom_lbl.pack(side="left")
        small("+", lambda: self.set_zoom(self.zoom * 1.2), "tip_zin")
        small("↔", self.fit_width, "tip_fit")

        # --- corpo: barra laterale | pagina | proprietà (solo quando servono)
        self.body = body = ttk.Frame(r)
        body.pack(fill="both", expand=True)
        side = ttk.Frame(body, width=210)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        ttk.Separator(body, orient="vertical").pack(side="left", fill="y")
        # contatti dell'autore, in basso sotto la galleria delle firme
        contact = ttk.Frame(side, padding=(10, 6, 10, 10))
        contact.pack(side="bottom", fill="x")
        ttk.Separator(side).pack(side="bottom", fill="x", padx=6)
        ttk.Label(contact, text=tr("contact"), style="Hint.TLabel").pack(anchor="w")
        for text, url in ((AUTHOR_EMAIL, "mailto:" + AUTHOR_EMAIL),
                          ("github.com/yiz-wu", AUTHOR_GITHUB)):
            link = tk.Label(contact, text=text, fg="#0b62c4", cursor="hand2", font=("Segoe UI", 9, "underline"))
            link.pack(anchor="w")
            link.bind("<Button-1>", lambda e, u=url: webbrowser.open(u))
        self.nb = ttk.Notebook(side)
        self.nb.pack(fill="both", expand=True, padx=4, pady=4)

        # scheda firme
        sigs = ttk.Frame(self.nb, padding=6)
        self.nb.add(sigs, text=tr("tab_sigs"))
        ttk.Button(sigs, text=tr("add_sig"), command=self.new_signature).pack(fill="x")
        ttk.Label(sigs, text=tr("sig_hint"), wraplength=180, style="Hint.TLabel").pack(anchor="w", pady=(4, 6))
        lf = ttk.Frame(sigs)
        lf.pack(fill="both", expand=True)
        self.lib_canvas = tk.Canvas(lf, highlightthickness=0, bg="#f5f5f5", width=170)
        lsb = ttk.Scrollbar(lf, orient="vertical", command=self.lib_canvas.yview)
        self.lib_canvas.configure(yscrollcommand=lsb.set)
        lsb.pack(side="right", fill="y")
        self.lib_canvas.pack(side="left", fill="both", expand=True)
        self.lib_inner = tk.Frame(self.lib_canvas, bg="#f5f5f5")
        self.lib_canvas.create_window(0, 0, window=self.lib_inner, anchor="nw")
        self.lib_inner.bind("<Configure>", lambda e: self.lib_canvas.configure(scrollregion=self.lib_canvas.bbox("all")))
        self.lib_canvas.bind("<MouseWheel>", lambda e: self.lib_canvas.yview_scroll(-e.delta // 120, "units"))

        # scheda pagine
        pages = ttk.Frame(self.nb)
        self.nb.add(pages, text=tr("tab_pages"))
        self.thumbs = tk.Canvas(pages, highlightthickness=0, bg="#ececec")
        tsb = ttk.Scrollbar(pages, orient="vertical", command=self.thumbs.yview)
        self.thumbs.configure(yscrollcommand=tsb.set)
        tsb.pack(side="right", fill="y")
        self.thumbs.pack(side="left", fill="both", expand=True)
        self.thumbs.bind("<Button-1>", self.on_thumb_click)
        self.thumbs.bind("<MouseWheel>", lambda e: self.thumbs.yview_scroll(-e.delta // 120, "units"))
        self.thumbs.bind("<Configure>", lambda e: self.refresh_thumb_marks(scroll=False))

        # pagina
        self.mid = mid = ttk.Frame(body)
        mid.pack(side="left", fill="both", expand=True)
        self.canvas = c = tk.Canvas(mid, bg="#8a8a8a", highlightthickness=0)
        vs = ttk.Scrollbar(mid, orient="vertical", command=c.yview)
        hs = ttk.Scrollbar(mid, orient="horizontal", command=c.xview)
        c.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        vs.pack(side="right", fill="y")
        hs.pack(side="bottom", fill="x")
        c.pack(side="left", fill="both", expand=True)

        # proprietà (a destra, nascosto finché non serve)
        self.props_wrap = ttk.Frame(body, width=315)
        self.props_wrap.pack_propagate(False)
        ttk.Separator(self.props_wrap, orient="vertical").pack(side="left", fill="y")
        self.props = ttk.Frame(self.props_wrap, padding=10)
        self.props.pack(side="left", fill="both", expand=True)

        c.bind("<ButtonPress-1>", self.on_press)
        c.bind("<B1-Motion>", self.on_drag)
        c.bind("<ButtonRelease-1>", self.on_release)
        c.bind("<Double-Button-1>", self.on_double)
        c.bind("<Motion>", self.on_motion)
        c.bind("<Configure>", lambda e: None if self.doc else self.render())
        c.bind("<MouseWheel>", lambda e: c.yview_scroll(-e.delta // 120, "units"))
        c.bind("<Shift-MouseWheel>", lambda e: c.xview_scroll(-e.delta // 120, "units"))
        c.bind("<Control-MouseWheel>", lambda e: self.set_zoom(self.zoom * (1.1 if e.delta > 0 else 1 / 1.1)))

        # scorciatoie
        r.bind("<Control-o>", lambda e: self.open_pdf())
        r.bind("<Control-s>", lambda e: self.save_pdf())
        r.bind("<Control-z>", lambda e: self.undo())
        r.bind("<Control-y>", lambda e: self.redo())
        r.bind("<Control-Z>", lambda e: self.redo())
        r.bind("<Control-a>", self.guard(self.select_all))
        r.bind("<Control-d>", self.guard(self.duplicate))
        r.bind("<Control-plus>", lambda e: self.set_zoom(self.zoom * 1.2))
        r.bind("<Control-equal>", lambda e: self.set_zoom(self.zoom * 1.2))
        r.bind("<Control-minus>", lambda e: self.set_zoom(self.zoom / 1.2))
        r.bind("<Control-0>", lambda e: self.fit_width())
        for k in ("<Delete>", "<BackSpace>"):
            r.bind(k, self.guard(self.delete_selected))
        r.bind("<Escape>", lambda e: self.escape())
        r.bind("<Prior>", self.guard(lambda: self.goto(self.page_no - 1)))
        r.bind("<Next>", self.guard(lambda: self.goto(self.page_no + 1)))
        for k in ("<plus>", "<KP_Add>"):
            r.bind(k, self.guard(lambda: self.scale_selected(1.1)))
        for k in ("<minus>", "<KP_Subtract>"):
            r.bind(k, self.guard(lambda: self.scale_selected(1 / 1.1)))
        for key, (dx, dy) in {"Left": (-1, 0), "Right": (1, 0), "Up": (0, -1), "Down": (0, 1)}.items():
            r.bind(f"<{key}>", self.guard(lambda dx=dx, dy=dy: self.nudge(dx, dy)))
            r.bind(f"<Shift-{key}>", self.guard(lambda dx=dx, dy=dy: self.nudge(dx * 10, dy * 10)))
        for key, val in (("v", "select"), ("t", "text"), ("r", "rect"), ("p", "pen")):
            r.bind(f"<{key}>", self.guard(lambda val=val: self.tool.set(val)))
        r.protocol("WM_DELETE_WINDOW", self.on_close)
        if TkinterDnD and hasattr(r, "drop_target_register"):
            r.drop_target_register(DND_FILES)
            r.dnd_bind("<<Drop>>", self.on_drop)

        self.refresh_library()
        if self.doc:
            self.build_thumbs()
        self.render()
        self.show_props()

    def change_language(self):
        self.cfg["lang"] = self.lang_var.get()
        save_cfg(self.cfg)
        self.build_ui()

    def show_shortcuts(self):
        w = tk.Toplevel(self.root)
        w.title(self.tr("shortcuts"))
        w.transient(self.root)
        w.resizable(False, False)
        f = ttk.Frame(w, padding=16)
        f.pack()
        for i, line in enumerate(self.tr("shortcuts_text").split("\n")):
            k, v = line.split("\t")
            ttk.Label(f, text=k, font=("Segoe UI", 9, "bold")).grid(row=i, column=0, sticky="w", padx=(0, 16), pady=1)
            ttk.Label(f, text=v).grid(row=i, column=1, sticky="w", pady=1)
        ttk.Button(f, text="OK", command=w.destroy).grid(row=i + 1, column=1, sticky="e", pady=(12, 0))
        w.bind("<Escape>", lambda e: w.destroy())

    def guard(self, fn):
        """Scorciatoia attiva solo se non si sta scrivendo in un campo."""
        def handler(e):
            if isinstance(self.root.focus_get(), (tk.Entry, tk.Text, ttk.Entry, tk.Spinbox)):
                return None
            fn()
            return "break"
        return handler

    def on_drop(self, e):
        files = self.root.tk.splitlist(e.data)
        pdfs = [f for f in files if f.lower().endswith(".pdf")]
        imgs = [f for f in files if f.lower().endswith((".png", ".jpg", ".jpeg"))]
        if pdfs:
            self.root.after(10, lambda: self.open_pdf(pdfs[0]))
        elif imgs:
            self.root.after(10, lambda: self.new_signature(imgs[0]))
        return e.action

    def update_status(self, msg=None):
        if msg is None:
            tool = self.tool.get()
            sel = self.sel_items()
            if not self.doc:
                msg = ""
            elif self.pending:
                msg = self.tr("h_pending")
            elif tool in ("text", "rect", "pen"):
                msg = self.tr("h_" + tool)
            elif len(sel) > 1:
                msg = self.tr("h_multi", n=len(sel))
            elif sel:
                msg = self.tr({"pen": "h_pen_sel", "rect": "h_one_norot"}.get(sel[0].kind, "h_one"))
            else:
                msg = self.tr("h_idle")
        self.status.configure(text=msg)
        if self.doc and not self.nav.winfo_ismapped():
            self.nav.pack(side="right")
        elif not self.doc and self.nav.winfo_ismapped():
            self.nav.pack_forget()
        self.page_lbl.configure(text=f"{self.page_no + 1} / {len(self.doc)}" if self.doc else "–")
        self.zoom_lbl.configure(text=f"{round(self.zoom * 100)}%" if self.doc else "")
        self.undo_btn.state(["!disabled" if self.undo_stack else "disabled"])
        self.redo_btn.state(["!disabled" if self.redo_stack else "disabled"])

    # ----------------------------------------------------------------- selezione
    def sel_items(self):
        return list(self.multi) if self.multi else ([self.selected] if self.selected else [])

    def set_selection(self, items):
        items = [it for it in items if it in self.items]
        old = self.sel_items()
        if len(items) == 1:
            self.selected, self.multi = items[0], []
        elif items:
            self.selected, self.multi = None, items
        else:
            self.selected, self.multi = None, []
        if old != self.sel_items():
            self.last_group = None
            self.show_props()
        self.draw_selection()
        self.update_status()

    def select(self, it):
        self.set_selection([it] if it else [])

    def select_all(self):
        if self.doc:
            self.tool.set("select")
            self.set_selection([it for it in self.items if it.page == self.page_no])

    # ----------------------------------------------------------------- annulla / ripeti
    def snapshot(self):
        return [it.clone() for it in self.items], [self.items.index(it) for it in self.sel_items()]

    def checkpoint(self, group=None, snap=None):
        """Salva lo stato prima di una modifica. Modifiche consecutive con lo stesso
        'group' (es. scrittura in un campo) diventano un solo passo di annullamento."""
        if group is not None and group == self.last_group:
            return
        self.undo_stack.append(snap or self.snapshot())
        del self.undo_stack[:-200]
        self.redo_stack.clear()
        self.last_group = group
        self.dirty = True
        self.update_status()

    def _restore(self, snap):
        items, sel = snap
        self.items = [it.clone() for it in items]
        chosen = [self.items[i] for i in sel]
        self.selected, self.multi = (chosen[0], []) if len(chosen) == 1 else (None, chosen)
        if chosen and chosen[0].page != self.page_no:
            self.page_no = chosen[0].page
        self.last_group = None
        self.dirty = True
        self.render()
        self.show_props()

    def undo(self):
        if self.undo_stack:
            self.redo_stack.append(self.snapshot())
            self._restore(self.undo_stack.pop())

    def redo(self):
        if self.redo_stack:
            self.undo_stack.append(self.snapshot())
            self._restore(self.redo_stack.pop())

    # ----------------------------------------------------------------- file
    def open_pdf(self, path=None):
        if not self.confirm_discard():
            return
        if not path:
            path = filedialog.askopenfilename(title=self.tr("open_title"), initialdir=self.cfg["last_dir"],
                                              filetypes=[("PDF", "*.pdf"), (self.tr("all_files"), "*.*")])
        if not path:
            return
        password = None
        try:
            doc = fitz.open(path)
            if doc.needs_pass:
                password = simpledialog.askstring(APP_TITLE, self.tr("pw_q"), show="*", parent=self.root)
                if not password or not doc.authenticate(password):
                    messagebox.showerror(APP_TITLE, self.tr("pw_bad"))
                    return
        except Exception as ex:
            messagebox.showerror(APP_TITLE, self.tr("pdf_err", e=ex))
            return
        self.doc, self.path, self.password = doc, path, password
        self.cfg["last_dir"] = os.path.dirname(path)
        self.items, self.selected, self.multi, self.pending = [], None, [], None
        self.undo_stack, self.redo_stack, self.last_group, self.dirty = [], [], None, False
        self.root.title(f"{APP_TITLE} – {os.path.basename(path)}")
        self.page_no = 0
        self.root.update_idletasks()
        self.build_thumbs()
        self.fit_width()
        self.show_props()

    def save_pdf(self):
        if not self.doc:
            return
        base = os.path.splitext(os.path.basename(self.path))[0]
        out = filedialog.asksaveasfilename(
            title=self.tr("save_title"), defaultextension=".pdf", filetypes=[("PDF", "*.pdf")],
            initialdir=os.path.dirname(self.path), initialfile=base + self.tr("suffix") + ".pdf")
        if not out:
            return
        if os.path.abspath(out).lower() == os.path.abspath(self.path).lower():
            messagebox.showerror(APP_TITLE, self.tr("same_name"))
            return
        try:
            write_pdf(self.path, self.password, self.items, out)
        except Exception as ex:
            messagebox.showerror(APP_TITLE, self.tr("save_err", e=ex))
            return
        for it in self.items:
            if it.kind == "image" and it.sig:
                self.cfg["sig_widths"][it.sig] = round(it.w, 1)
        save_cfg(self.cfg)
        self.dirty = False
        self.update_status(self.tr("saved", p=out))
        if messagebox.askyesno(APP_TITLE, self.tr("open_saved_q")):
            os.startfile(out)

    def confirm_discard(self):
        return not (self.dirty and self.items) or messagebox.askyesno(APP_TITLE, self.tr("discard_q"))

    def on_close(self):
        if self.confirm_discard():
            save_cfg(self.cfg)
            self.root.destroy()

    # ----------------------------------------------------------------- raccolta firme
    def sig_files(self):
        return sorted(glob.glob(os.path.join(SIG_DIR, "*.png")), key=os.path.getmtime, reverse=True)

    @staticmethod
    def sig_thumb(path, w, h):
        img = Image.open(path).convert("RGBA")
        img.thumbnail((w - 8, h - 8))
        bg = Image.new("RGBA", (w, h), "white")
        bg.alpha_composite(img, ((w - img.width) // 2, (h - img.height) // 2))
        return ImageTk.PhotoImage(bg)

    def refresh_library(self):
        for w in self.lib_inner.winfo_children():
            w.destroy()
        self.sig_thumbs = []
        files = self.sig_files()
        if not files:
            tk.Label(self.lib_inner, text=self.tr("no_sigs"), bg="#f5f5f5", fg="#777").pack(padx=6, pady=6, anchor="w")
        for path in files:
            try:
                ph = self.sig_thumb(path, 150, 60)
            except Exception:
                continue
            self.sig_thumbs.append(ph)
            lbl = tk.Label(self.lib_inner, image=ph, bg="white", bd=1, relief="solid", cursor="hand2")
            lbl.pack(padx=4, pady=3)
            lbl.bind("<Button-1>", lambda e, p=path: self.use_signature(p))
            lbl.bind("<Button-3>", lambda e, p=path: self.signature_menu(e, p))
            lbl.bind("<MouseWheel>", lambda e: self.lib_canvas.yview_scroll(-e.delta // 120, "units"))

    def signature_dropdown(self):
        """Pulsante Firma: menu con le firme salvate (o carica la prima)."""
        files = self.sig_files()
        if not files:
            self.new_signature()
            return
        m = tk.Menu(self.root, tearoff=0)
        self.sig_menu_imgs = []
        for path in files[:12]:
            try:
                ph = self.sig_thumb(path, 150, 54)
            except Exception:
                continue
            self.sig_menu_imgs.append(ph)
            m.add_command(image=ph, command=lambda p=path: self.use_signature(p))
        m.add_separator()
        m.add_command(label=self.tr("add_sig_menu"), command=self.new_signature)
        b = self.sign_btn
        m.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())

    def signature_menu(self, e, path):
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label=self.tr("sig_insert"), command=lambda: self.use_signature(path))
        m.add_command(label=self.tr("sig_delete"), command=lambda: self.delete_signature(path))
        m.tk_popup(e.x_root, e.y_root)

    def delete_signature(self, path):
        if messagebox.askyesno(APP_TITLE, self.tr("sig_delete_q")):
            try:
                os.remove(path)
            except OSError as ex:
                messagebox.showerror(APP_TITLE, str(ex))
            self.refresh_library()

    def new_signature(self, path=None):
        path = path or filedialog.askopenfilename(
            title=self.tr("choose_sig"), initialdir=self.cfg["last_dir"],
            filetypes=[(self.tr("images"), "*.png *.jpg *.jpeg"), (self.tr("all_files"), "*.*")])
        if not path:
            return
        try:
            img = Image.open(path)
            img.load()
        except Exception as ex:
            messagebox.showerror(APP_TITLE, self.tr("img_err", e=ex))
            return
        has_alpha = img.mode in ("RGBA", "LA") or "transparency" in img.info
        img = img.convert("RGBA")
        if not has_alpha and messagebox.askyesno(APP_TITLE, self.tr("whiten_q")):
            img = whiten_to_alpha(img)
        img = crop_to_content(img)
        if max(img.size) > 2000:                       # basta e avanza per una firma
            img.thumbnail((2000, 2000), Image.LANCZOS)
        os.makedirs(SIG_DIR, exist_ok=True)
        stem = "".join(ch for ch in os.path.splitext(os.path.basename(path))[0] if ch.isalnum() or ch in "-_")
        dest = os.path.join(SIG_DIR, f"{stem or 'signature'}_{time.strftime('%Y%m%d_%H%M%S')}.png")
        img.save(dest)
        self.refresh_library()
        self.nb.select(0)
        if self.doc:
            self.use_signature(dest)

    def use_signature(self, path):
        if not self.doc:
            messagebox.showinfo(APP_TITLE, self.tr("open_first"))
            return
        img = Image.open(path).convert("RGBA")
        it = Item("image", self.page_no, style=self.style["image"])
        it.image, it.sig = img, os.path.basename(path)
        it.w = float(self.cfg["sig_widths"].get(it.sig, 150.0))
        it.h = it.w * img.height / img.width
        self.start_pending(it)

    def start_pending(self, it):
        self.tool.set("select")
        self.select(None)
        self.pending = it
        self.canvas.configure(cursor="crosshair")
        self.update_status()

    def add_date(self):
        if not self.doc:
            return
        it = Item("text", self.page_no, style=self.style["text"])
        it.text = time.strftime("%d/%m/%Y")
        it.layout()
        self.start_pending(it)

    # ----------------------------------------------------------------- miniature
    def build_thumbs(self):
        t = self.thumbs
        t.delete("all")
        if self._thumb_job:
            self.root.after_cancel(self._thumb_job)
            self._thumb_job = None
        self.thumb_imgs, self.thumb_pos = [], []
        y = 10
        for n, page in enumerate(self.doc):   # prima i segnaposto, poi le immagini un po' alla volta
            h = round(self.THUMB_W * page.rect.height / page.rect.width)
            t.create_rectangle(0, y, self.THUMB_W, y + h, fill="white", outline="#bbb", tags="th")
            t.create_text(self.THUMB_W / 2, y + h + 9, text=str(n + 1), fill="#444", font=("Segoe UI", 8), tags="th")
            self.thumb_pos.append((y, y + h))
            y += h + 24
        t.configure(scrollregion=(0, 0, self.THUMB_W, y))
        self._thumb_job = self.root.after(1, self._render_thumbs, 0)

    def _render_thumbs(self, i):
        self._thumb_job = None
        if not self.doc or i >= len(self.doc):
            return
        for n in range(i, min(i + 4, len(self.doc))):
            page = self.doc[n]
            z = self.THUMB_W / page.rect.width
            pix = page.get_pixmap(matrix=fitz.Matrix(z, z), alpha=False)
            img = tk.PhotoImage(data=pix.tobytes("ppm"))
            self.thumb_imgs.append(img)
            self.thumbs.create_image(0, self.thumb_pos[n][0], image=img, anchor="nw", tags="th")
        self.refresh_thumb_marks(scroll=False)
        if i + 4 < len(self.doc):
            self._thumb_job = self.root.after(1, self._render_thumbs, i + 4)

    def refresh_thumb_marks(self, scroll=True):
        t = self.thumbs
        t.delete("hl", "mark")
        if not self.doc or len(self.thumb_pos) != len(self.doc):
            return
        off = max(4, (t.winfo_width() - self.THUMB_W) // 2)   # miniature centrate nella colonna
        t.move("th", off - (t.coords(t.find_withtag("th")[0])[0] if t.find_withtag("th") else off), 0)
        y0, y1 = self.thumb_pos[self.page_no]
        t.create_rectangle(off - 3, y0 - 3, off + self.THUMB_W + 3, y1 + 3, outline=SEL_COLOR, width=3, tags="hl")
        for n in sorted({it.page for it in self.items}):   # pallino blu = pagina con modifiche
            yy = self.thumb_pos[n][0]
            t.create_oval(off + self.THUMB_W - 13, yy + 4, off + self.THUMB_W - 3, yy + 14, fill=SEL_COLOR,
                          outline="white", tags="mark")
        if scroll:
            top, bottom = t.yview()
            total = float(str(t.cget("scrollregion")).split()[3])
            if not (top * total <= y0 and y1 <= bottom * total):
                t.yview_moveto(max(0.0, (y0 - 20) / total))

    def on_thumb_click(self, e):
        y = self.thumbs.canvasy(e.y)
        for n, (y0, y1) in enumerate(self.thumb_pos):
            if y0 - 6 <= y <= y1 + 18:
                self.goto(n)
                return

    # ----------------------------------------------------------------- rendering
    def goto(self, n):
        if not self.doc or not (0 <= n < len(self.doc)):
            return
        self.page_no = n
        self.selected, self.multi = None, []
        self.render()
        self.show_props()
        self.canvas.yview_moveto(0)

    def set_zoom(self, z):
        if not self.doc:
            return
        self.zoom = max(0.25, min(5.0, z))
        self.render()

    def fit_width(self):
        if not self.doc:
            return
        self.root.update_idletasks()
        avail = self.canvas.winfo_width() - 2 * PAGE_MARGIN - 4
        self.set_zoom(avail / self.doc[self.page_no].rect.width if avail > 100 else 1.3)

    def to_canvas(self, x, y):
        return PAGE_MARGIN + x * self.zoom, PAGE_MARGIN + y * self.zoom

    def to_pdf(self, cx, cy):
        return (cx - PAGE_MARGIN) / self.zoom, (cy - PAGE_MARGIN) / self.zoom

    def event_pdf(self, e):
        return self.to_pdf(self.canvas.canvasx(e.x), self.canvas.canvasy(e.y))

    def render_welcome(self):
        c = self.canvas
        w, h = max(c.winfo_width(), 400), max(c.winfo_height(), 300)
        c.configure(scrollregion=(0, 0, w, h))
        c.xview_moveto(0)
        c.yview_moveto(0)
        f = tk.Frame(c, bg="#8a8a8a")
        tk.Label(f, text=self.tr("welcome_title"), bg="#8a8a8a", fg="white",
                 font=("Segoe UI", 18)).pack(pady=(0, 14))
        ttk.Button(f, text=self.tr("welcome_btn"), command=self.open_pdf, style="Tool.TButton").pack()
        tk.Label(f, text=self.tr("welcome_drop"), bg="#8a8a8a", fg="#eeeeee",
                 font=("Segoe UI", 10)).pack(pady=(10, 0))
        # scelta della lingua, subito visibile
        lf = tk.Frame(f, bg="#8a8a8a")
        lf.pack(pady=(34, 0))
        tk.Label(lf, text="Language / Lingua", bg="#8a8a8a", fg="white",
                 font=("Segoe UI", 9)).pack(pady=(0, 4))
        bf = ttk.Frame(lf)
        bf.pack()
        for label, val in (("English", "en"), ("Italiano", "it")):
            ttk.Radiobutton(bf, text=label, value=val, variable=self.lang_var, style="Tool.Toolbutton",
                            command=self.change_language).pack(side="left")
        c.create_window(w / 2, h / 2, window=f, anchor="center")

    def render(self):
        c = self.canvas
        c.delete("all")
        for it in self.items:          # gli id del canvas precedente non valgono più
            it.cid = None
        if not self.doc:
            self.render_welcome()
            self.update_status()
            return
        pix = self.doc[self.page_no].get_pixmap(matrix=fitz.Matrix(self.zoom, self.zoom), alpha=False)
        self.page_img = tk.PhotoImage(data=pix.tobytes("ppm"))
        c.create_rectangle(PAGE_MARGIN + 3, PAGE_MARGIN + 3, PAGE_MARGIN + pix.width + 3,
                           PAGE_MARGIN + pix.height + 3, fill="#5a5a5a", outline="")
        c.create_image(PAGE_MARGIN, PAGE_MARGIN, image=self.page_img, anchor="nw", tags="page")
        c.configure(scrollregion=(0, 0, pix.width + 2 * PAGE_MARGIN, pix.height + 2 * PAGE_MARGIN))
        self.refresh_thumb_marks()
        for it in self.items:
            if it.page == self.page_no:
                self.draw_item(it)
        self.draw_selection()
        self.update_status()

    def draw_item(self, it, fast=False):
        c = self.canvas
        if it.cid:
            c.delete(it.cid)
        if it.kind == "image":
            base = getattr(it, "_base", None)
            if base is None or base[0] is not it.image:
                small = it.image.copy()
                small.thumbnail((1200, 1200))
                it._base = base = (it.image, small)
            size = (max(1, round(it.w * self.zoom)), max(1, round(it.h * self.zoom)))
            it.tkimg = ImageTk.PhotoImage(image_variant(base[1], it.angle, it.opacity, size, fast))
            b = it.outer_rect()
        else:
            it.tkimg, b = render_vector(it, self.zoom)
        it.cid = c.create_image(*self.to_canvas(b.x0, b.y0), image=it.tkimg, anchor="nw", tags="item")
        # mantiene l'ordine di sovrapposizione degli elementi
        if it in self.items:
            after = [o.cid for o in self.items[self.items.index(it) + 1:] if o.cid and c.type(o.cid)]
            if after:
                c.tag_lower(it.cid, after[0])
        c.tag_raise("sel")

    def draw_selection(self):
        c = self.canvas
        c.delete("sel")
        sel = [it for it in self.sel_items() if it.page == self.page_no and it.cid]
        for it in sel:
            if it.rotatable:
                pts = it.corners()
            else:
                r = fitz.Rect(it.x, it.y, it.x + it.w, it.y + it.h) if it.kind == "rect" else it.bbox()
                pts = [(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)]
            cp = [self.to_canvas(*p) for p in pts]
            c.create_polygon(*[v for p in cp for v in p], outline=SEL_COLOR, fill="", dash=(4, 2),
                             width=2, tags="sel")
        if len(sel) != 1 or self.multi:
            return
        it = sel[0]
        if it.kind != "pen":
            hx, hy = cp[2]
            c.create_rectangle(hx - HANDLE, hy - HANDLE, hx + HANDLE, hy + HANDLE, fill="white",
                               outline=SEL_COLOR, width=2, tags=("sel", "h_resize"))
        if it.rotatable:
            cx, cy = it.center()
            dx, dy = rot_vec(0, -it.h / 2 - ROT_DIST / self.zoom, it.angle)
            rx, ry = self.to_canvas(cx + dx, cy + dy)
            tx, ty = (cp[0][0] + cp[1][0]) / 2, (cp[0][1] + cp[1][1]) / 2
            c.create_line(tx, ty, rx, ry, fill=SEL_COLOR, width=2, tags="sel")
            c.create_oval(rx - HANDLE, ry - HANDLE, rx + HANDLE, ry + HANDLE, fill="white",
                          outline=SEL_COLOR, width=2, tags=("sel", "h_rotate"))

    def redraw(self, it, fast=False):
        self.draw_item(it, fast)
        self.draw_selection()

    # ----------------------------------------------------------------- azioni
    def escape(self):
        if self.pending:
            self.pending = None
            self.canvas.delete("ghost")
        elif self.tool.get() != "select":
            self.tool.set("select")
        else:
            self.select(None)
        self.canvas.configure(cursor="")
        self.update_status()

    def on_tool_change(self):
        self.pending = None
        self.canvas.delete("ghost")
        self.canvas.configure(cursor={"text": "xterm", "rect": "crosshair", "pen": self.pen_cursor}
                              .get(self.tool.get(), ""))
        if self.tool.get() != "select":
            self.selected, self.multi = None, []
            self.draw_selection()
        self.show_props()
        self.update_status()

    def add_items(self, new):
        self.checkpoint()
        self.items.extend(new)
        for it in new:
            if it.page == self.page_no:
                self.draw_item(it)
        self.refresh_thumb_marks()
        self.selected, self.multi = None, []
        self.set_selection(new)

    def add_item(self, it):
        self.add_items([it])

    def delete_selected(self):
        sel = self.sel_items()
        if sel:
            self.checkpoint()
            for it in sel:
                if it.cid:
                    self.canvas.delete(it.cid)
                self.items.remove(it)
            self.refresh_thumb_marks()
            self.set_selection([])

    def duplicate(self):
        sel = self.sel_items()
        if sel:
            new = []
            for it in sel:
                c = it.clone()
                c.x += 12
                c.y += 12
                new.append(c)
            self.add_items(new)

    def copy_to_all_pages(self):
        sel = self.sel_items()
        if not sel or not self.doc or len(self.doc) < 2:
            return
        self.checkpoint()
        n = 0
        for pno in range(len(self.doc)):
            if pno != self.page_no:
                for it in sel:
                    c = it.clone()
                    c.page = pno
                    self.items.append(c)
                n += 1
        self.refresh_thumb_marks()
        self.update_status(self.tr("h_copied", n=n))

    def nudge(self, dx, dy):
        sel = self.sel_items()
        if sel:
            self.checkpoint(group=("nudge", tuple(map(id, sel))))
            for it in sel:
                it.x += dx
                it.y += dy
                self.draw_item(it)
            self.draw_selection()

    def scale_item(self, it, f):
        if it.kind == "text":
            a = it.corners()[0]
            it.size = max(2.0, min(400.0, round(it.size * f, 1)))
            it.layout()
            it.reanchor(a)
        elif it.kind == "image":
            a = it.corners()[0]
            f = max(f, 5 / it.w, 5 / it.h)
            it.w, it.h = it.w * f, it.h * f
            it.reanchor(a)
        elif it.kind == "rect":
            it.w, it.h = max(2.0, it.w * f), max(2.0, it.h * f)
        elif it.kind == "pen":
            it.pts = [(x * f, y * f) for x, y in it.pts]
            it.w, it.h, it.width = it.w * f, it.h * f, max(0.3, it.width * f)

    def scale_selected(self, f):
        sel = self.sel_items()
        if sel:
            self.checkpoint(group=("scale", tuple(map(id, sel))))
            for it in sel:
                self.scale_item(it, f)
                self.draw_item(it)
            self.draw_selection()
            self.show_props()

    # ----------------------------------------------------------------- mouse
    def handle_at(self, cx, cy):
        for tag in ("h_resize", "h_rotate"):
            b = self.canvas.bbox(tag)
            if b and b[0] - 3 <= cx <= b[2] + 3 and b[1] - 3 <= cy <= b[3] + 3:
                return tag
        return None

    def item_at(self, px, py):
        tol = 3 / self.zoom
        for it in reversed(self.items):
            if it.page == self.page_no and it.contains(px, py, tol):
                return it
        return None

    def on_motion(self, e):
        c = self.canvas
        cx, cy = c.canvasx(e.x), c.canvasy(e.y)
        px, py = self.to_pdf(cx, cy)
        if self.pending:
            p = self.pending
            c.delete("ghost")
            size = (max(1, round(p.w * self.zoom)), max(1, round(p.h * self.zoom)))
            if getattr(self, "_ghost_size", None) != (id(p), size):
                if p.kind == "image":
                    self._ghost_img = ImageTk.PhotoImage(image_variant(p.image, 0, 0.6, size, fast=True))
                else:
                    self._ghost_img = render_vector(p, self.zoom)[0]
                self._ghost_size = (id(p), size)
            c.create_image(cx, cy, image=self._ghost_img, anchor="center", tags="ghost")
            return
        if not self.doc or self.tool.get() != "select" or self.drag:
            return
        h = self.handle_at(cx, cy)
        if h == "h_resize":
            cur = "size_nw_se"
        elif h == "h_rotate":
            cur = "exchange"
        elif self.item_at(px, py):
            cur = "fleur"
        else:
            cur = ""
        if c.cget("cursor") != cur:
            c.configure(cursor=cur)

    def on_press(self, e):
        if not self.doc:
            return
        c = self.canvas
        c.focus_set()
        cx, cy = c.canvasx(e.x), c.canvasy(e.y)
        px, py = self.to_pdf(cx, cy)
        tool = self.tool.get()
        additive = bool(e.state & 0x0005)                     # Maiusc o Ctrl

        if self.pending:
            it, self.pending = self.pending, None
            c.delete("ghost")
            c.configure(cursor="")
            it.page, it.x, it.y = self.page_no, px - it.w / 2, py - it.h / 2
            self.add_item(it)
            return
        if tool == "text":
            it = Item("text", self.page_no, px, py, style=self.style["text"])
            it.text = self.tr("t_text")
            it.layout()
            it.y -= it.h / 2
            self.tool.set("select")
            self.add_item(it)
            self.focus_text_field()
            return
        if tool == "rect":
            self.drag = {"mode": "rect", "p0": (px, py)}
            s = self.style["rect"]
            c.create_rectangle(cx, cy, cx, cy, outline=s["stroke"] or SEL_COLOR, fill=s["fill"] or "",
                               stipple="gray50" if s["fill"] else "", tags="ghost")
            return
        if tool == "pen":
            s = self.style["pen"]
            self.drag = {"mode": "pen", "pts": [(px, py)]}
            c.create_line(cx, cy, cx + 0.1, cy, fill=s["color"], width=max(1, s["width"] * self.zoom),
                          capstyle="round", joinstyle="round", tags="ghost")
            return

        h = self.handle_at(cx, cy) if self.selected and not additive else None
        if h:
            it = self.selected
            d = {"snap": self.snapshot(), "moved": False}
            if h == "h_rotate":
                ox, oy = it.center()
                d.update(mode="rotate", a0=it.angle, m0=math.degrees(math.atan2(oy - py, px - ox)))
            elif it.kind == "rect":
                d.update(mode="resize_rect")
            else:
                cs = it.corners()
                d.update(mode="resize", a=cs[0], d0=max(math.dist(cs[2], cs[0]), 1e-3),
                         w=it.w, h=it.h, size=it.size)
            self.drag = d
            return
        it = self.item_at(px, py)
        sel = self.sel_items()
        if it is None:
            if not additive:
                self.set_selection([])
            self.drag = {"mode": "marquee", "p0": (px, py), "base": sel if additive else []}
            c.create_rectangle(cx, cy, cx, cy, outline=SEL_COLOR, dash=(3, 3), tags="ghost")
            return
        if additive:
            sel = [s for s in sel if s is not it] if it in sel else sel + [it]
            self.set_selection(sel)
            if it not in sel:
                return
        elif it not in sel:
            self.set_selection([it])
        self.drag = {"mode": "move", "last": (px, py), "snap": self.snapshot(), "moved": False}

    def on_drag(self, e):
        d = self.drag
        if not d:
            return
        c = self.canvas
        px, py = self.event_pdf(e)
        mode = d["mode"]
        if mode in ("rect", "marquee"):
            x0, y0 = self.to_canvas(*d["p0"])
            x1, y1 = self.to_canvas(px, py)
            c.coords("ghost", x0, y0, x1, y1)
            return
        if mode == "pen":
            lx, ly = d["pts"][-1]
            if math.dist((lx, ly), (px, py)) * self.zoom >= 1.5:
                d["pts"].append((px, py))
                c.coords("ghost", *[v for p in d["pts"] for v in self.to_canvas(*p)])
            return

        if not d["moved"]:
            self.checkpoint(snap=d["snap"])
            d["moved"] = True
        if mode == "move":
            dx, dy = px - d["last"][0], py - d["last"][1]
            for it in self.sel_items():
                if it.cid:
                    c.move(it.cid, dx * self.zoom, dy * self.zoom)
                it.x += dx
                it.y += dy
            c.move("sel", dx * self.zoom, dy * self.zoom)
            d["last"] = (px, py)
            return
        it = self.selected
        if mode == "resize_rect":
            it.w, it.h = max(2.0, px - it.x), max(2.0, py - it.y)
        elif mode == "resize":
            f = max(math.dist((px, py), d["a"]) / d["d0"], 0.02)
            if it.kind == "text":
                it.size = max(2.0, min(400.0, round(d["size"] * f, 1)))
                it.layout()
            else:
                f = max(f, 5 / d["w"], 5 / d["h"])
                it.w, it.h = d["w"] * f, d["h"] * f
            it.reanchor(d["a"])
        elif mode == "rotate":
            ox, oy = it.center()
            a = d["a0"] + math.degrees(math.atan2(oy - py, px - ox)) - d["m0"]
            if e.state & 0x0001:                              # Maiusc
                a = round(a / 15) * 15
            elif abs(a - round(a / 90) * 90) < 4:             # aggancio a 0/90/180/270
                a = round(a / 90) * 90
            it.angle = norm_angle(round(a, 1))
            self.update_status(self.tr("h_rotation", a=f"{it.angle:g}"))
        self.redraw(it, fast=True)

    def on_release(self, e):
        d, self.drag = self.drag, None
        if not d:
            return
        c = self.canvas
        mode = d["mode"]
        if mode == "marquee":
            c.delete("ghost")
            (x0, y0), (x1, y1) = d["p0"], self.event_pdf(e)
            box = fitz.Rect(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
            if box.width * self.zoom > 3 and box.height * self.zoom > 3:
                hit = [it for it in self.items if it.page == self.page_no and it.bbox().intersects(box)]
                self.set_selection(d["base"] + [it for it in hit if it not in d["base"]])
            return
        if mode == "rect":
            c.delete("ghost")
            (x0, y0), (x1, y1) = d["p0"], self.event_pdf(e)
            if abs(x1 - x0) * self.zoom > 3 and abs(y1 - y0) * self.zoom > 3:
                it = Item("rect", self.page_no, min(x0, x1), min(y0, y1), style=self.style["rect"])
                it.w, it.h = abs(x1 - x0), abs(y1 - y0)
                self.add_item(it)
            return
        if mode == "pen":
            c.delete("ghost")
            pts = d["pts"]
            mx, my = min(p[0] for p in pts), min(p[1] for p in pts)
            it = Item("pen", self.page_no, mx, my, style=self.style["pen"])
            it.pts = [(x - mx, y - my) for x, y in pts]
            it.w, it.h = max(p[0] for p in it.pts), max(p[1] for p in it.pts)
            self.add_item(it)
            return
        if d.get("moved") and mode != "move":
            self.redraw(self.selected)                        # ridisegna in alta qualità
            self.show_props()
        self.update_status()

    def on_double(self, e):
        it = self.item_at(*self.event_pdf(e))
        if it and it.kind == "text":
            self.select(it)
            self.focus_text_field()

    # ----------------------------------------------------------------- pannello proprietà
    def focus_text_field(self):
        w = getattr(self, "text_field", None)
        if w and w.winfo_exists():
            w.focus_set()
            w.tag_add("sel", "1.0", "end-1c")

    def show_props(self):
        self._building = True
        for w in self.props.winfo_children():
            w.destroy()
        self.text_field = None
        p, tr = self.props, self.tr
        sel = self.sel_items()
        it = sel[0] if len(sel) == 1 else None
        tool = self.tool.get()
        kind = it.kind if it else (tool if tool in ("text", "rect", "pen") and not sel else None)

        if not self.doc or (kind is None and not sel):
            self.props_wrap.pack_forget()
            self._building = False
            return
        if not self.props_wrap.winfo_ismapped():
            self.props_wrap.pack(side="right", fill="y", before=self.mid)

        def actions(parent):
            bf = ttk.Frame(parent)
            bf.pack(fill="x", pady=(14, 0))
            ttk.Button(bf, text=tr("duplicate"), command=self.duplicate).pack(side="left")
            ttk.Button(bf, text=tr("delete"), command=self.delete_selected).pack(side="left", padx=4)
            if len(self.doc) > 1:
                ttk.Button(parent, text=tr("copy_all"), command=self.copy_to_all_pages).pack(anchor="w", pady=(6, 0))

        if len(sel) > 1:
            ttk.Label(p, text=tr("multi_title", n=len(sel)), style="Title.TLabel").pack(anchor="w")
            actions(p)
            self._building = False
            return

        ttk.Label(p, text=tr("k_" + kind), style="Title.TLabel").pack(anchor="w")
        if not it:
            ttk.Label(p, text=tr("next_style"), style="Hint.TLabel").pack(anchor="w")
        ttk.Frame(p, height=8).pack()

        def get(k):
            return getattr(it, k) if it else self.style[kind][k]

        def setv(k, v, redraw=True):
            if self._building:
                return
            if k in self.style[kind]:
                self.style[kind][k] = v                      # i prossimi elementi useranno lo stesso stile
            if not it:
                return
            self.checkpoint(group=(k, id(it)))
            if k == "w" and it.kind == "image":          # larghezza: mantiene le proporzioni
                self.scale_item(it, v / it.w)
            elif it.rotatable and k in ("size", "font", "text"):
                a = it.corners()[0]
                setattr(it, k, v)
                it.layout()
                it.reanchor(a)
            else:
                setattr(it, k, v)
            if redraw:
                self.redraw(it)

        def row(label):
            f = ttk.Frame(p)
            f.pack(fill="x", pady=3)
            ttk.Label(f, text=label, width=14).pack(side="left")
            return f

        def number(label, k, lo, hi, step, conv=lambda v: v, back=lambda v: v, fmt="{:g}"):
            f = row(label)
            var = tk.StringVar(value=fmt.format(conv(get(k))))
            ttk.Spinbox(f, from_=lo, to=hi, increment=step, textvariable=var, width=8).pack(side="left")

            def changed(*a):
                v = parse_float(var.get())
                if v is not None and lo <= v <= hi:
                    setv(k, back(v))
            var.trace_add("write", changed)

        def color(label, k, allow_none=False):
            f = row(label)
            cur = get(k)
            on = tk.BooleanVar(value=cur is not None)
            btn = tk.Button(f, width=3, relief="groove", bg=cur or self.style[kind].get(k) or "#000000")

            def apply(col):
                btn.configure(bg=col)
                if allow_none:
                    on.set(True)
                setv(k, col)

            btn.configure(command=lambda: (lambda c_: c_ and apply(c_))(
                colorchooser.askcolor(btn.cget("bg"), parent=self.root)[1]))
            if allow_none:
                ttk.Checkbutton(f, variable=on, command=lambda: setv(k, btn.cget("bg") if on.get() else None)
                                ).pack(side="left")
            btn.pack(side="left", padx=(0, 4))
            for sw in SWATCHES:
                s = tk.Label(f, bg=sw, width=2, relief="solid", bd=1, cursor="hand2")
                s.pack(side="left", padx=1)
                s.bind("<Button-1>", lambda e, sw=sw: apply(sw))

        def opacity():
            f = row(tr("p_opacity"))
            lbl = ttk.Label(f, width=5)
            sc = ttk.Scale(f, from_=10, to=100, length=85)
            sc.set(get("opacity") * 100)
            lbl.configure(text=f"{round(get('opacity') * 100)}%")

            def changed(v):
                v = round(float(v))
                lbl.configure(text=f"{v}%")
                setv("opacity", v / 100)
            sc.configure(command=changed)
            sc.pack(side="left")
            lbl.pack(side="left", padx=4)

        def rotation():
            if it:
                number(tr("p_rotation"), "angle", -180, 180, 5)

        def note(key):
            ttk.Label(p, wraplength=280, style="Hint.TLabel", justify="left", text=tr(key)).pack(anchor="w")

        if kind == "text":
            if it:
                ttk.Label(p, text=tr("p_text")).pack(anchor="w")
                t = tk.Text(p, height=4, width=30, font=("Segoe UI", 10), wrap="word", undo=False,
                            relief="solid", bd=1)
                t.insert("1.0", it.text)
                t.pack(fill="x", pady=(2, 8))
                t.bind("<KeyRelease>", lambda e: setv("text", t.get("1.0", "end-1c"))
                       if t.get("1.0", "end-1c") != it.text else None)
                self.text_field = t
            f = row(tr("p_font"))
            labels = [tr("f_" + code) for code in FONT_CODES]
            fv = tk.StringVar(value=tr("f_" + get("font")) if get("font") in FONT_CODES else labels[0])
            cb = ttk.Combobox(f, textvariable=fv, values=labels, state="readonly", width=17)
            cb.pack(side="left")
            cb.bind("<<ComboboxSelected>>", lambda e: setv("font", FONT_CODES[labels.index(fv.get())]))
            number(tr("p_size"), "size", 2, 400, 1)
            color(tr("p_color"), "color")
            rotation()
            opacity()
        elif kind == "image":
            number(tr("p_width_mm"), "w", 2, 600, 5, conv=lambda v: v * 25.4 / 72,
                   back=lambda v: v * 72 / 25.4, fmt="{:.0f}")
            rotation()
            opacity()
        elif kind == "rect":
            color(tr("p_fill"), "fill", allow_none=True)
            color(tr("p_border"), "stroke", allow_none=True)
            number(tr("p_border_w"), "width", 0.2, 50, 0.5)
            opacity()
            sv = tk.BooleanVar(value=get("secure"))
            ttk.Checkbutton(p, text=tr("p_secure"), variable=sv,
                            command=lambda: setv("secure", sv.get(), redraw=False)).pack(anchor="w", pady=(10, 2))
            note("p_secure_help")
        elif kind == "pen":
            color(tr("p_color"), "color")
            number(tr("p_thickness"), "width", 0.3, 60, 1)
            opacity()
            ttk.Frame(p, height=8).pack()
            note("p_pen_help")
        if it:
            actions(p)
        self._building = False


def selftest(report):
    """Usata da build_exe.py per verificare l'exe appena creato: salva un PDF di prova con
    tutti i tipi di elemento e controlla cursore e trascinamento. Scrive l'esito in 'report'."""
    lines, ok = [], True
    try:
        tmp = os.path.dirname(os.path.abspath(report))
        src, out = os.path.join(tmp, "selftest_in.pdf"), os.path.join(tmp, "selftest_out.pdf")
        doc = fitz.open()
        for rot in (0, 90):
            pg = doc.new_page()
            pg.insert_text((72, 100), "SECRET 123", fontsize=14)
            pg.set_rotation(rot)
        doc.save(src)
        sig = Image.new("RGBA", (300, 100), (0, 0, 0, 0))
        sig.paste((20, 40, 160, 255), (10, 40, 290, 60))
        items = []
        for pno in (0, 1):
            t = Item("text", pno, 100, 200, style=DEFAULT_STYLE["text"])
            t.text, t.angle = "Prova àèìòù", 30
            t.layout()
            im = Item("image", pno, 100, 300, style={"opacity": 0.8})
            im.image, im.w, im.h, im.angle = sig, 150, 50, -15
            hit = doc[pno].search_for("SECRET 123")[0] * doc[pno].rotation_matrix   # come appare a video
            rc = Item("rect", pno, hit.x0 - 2, hit.y0 - 2, style=DEFAULT_STYLE["rect"])
            rc.w, rc.h = hit.width + 4, hit.height + 4
            pen = Item("pen", pno, 300, 300, style=DEFAULT_STYLE["pen"])
            pen.pts, pen.w, pen.h = [(0, 0), (40, 30), (80, 0)], 80, 30
            items += [t, im, rc, pen]
        write_pdf(src, None, items, out)
        res = fitz.open(out)
        text = "".join(pg.get_text() for pg in res)
        checks = {
            "testo inserito": text.count("Prova") == 2,
            "oscuramento sicuro": "SECRET" not in text,
            "immagini inserite": sum(len(pg.get_images()) for pg in res) == 2,
        }
        res.close()
        root = TkinterDnD.Tk() if TkinterDnD else tk.Tk()
        root.withdraw()
        app = App(root)
        checks["trascinamento file"] = TkinterDnD is not None
        checks["cursore penna"] = app.pen_cursor != "crosshair"
        checks["anteprima"] = render_vector(items[0], 1.0)[0].width() > 0
        root.destroy()
        for k, v in checks.items():
            lines.append(f"{'OK ' if v else 'KO '} {k}")
            ok = ok and v
        for f in (src, out):
            os.remove(f)
    except Exception as ex:
        import traceback
        lines.append("ERRORE " + "".join(traceback.format_exception(ex)))
        ok = False
    with open(report, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return ok


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--selftest":
        sys.exit(0 if selftest(sys.argv[2]) else 1)
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)     # testo nitido su schermi ad alta risoluzione
    except Exception:
        pass
    root = TkinterDnD.Tk() if TkinterDnD else tk.Tk()
    try:
        root.iconbitmap(default=os.path.join(RES_DIR, "icon.ico"))
    except Exception:
        pass
    app = App(root)
    try:
        root.state("zoomed")          # a tutto schermo: la barra in basso resta sempre visibile
    except tk.TclError:
        pass
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        root.after(200, lambda: app.open_pdf(sys.argv[1]))
    root.mainloop()


if __name__ == "__main__":
    main()
