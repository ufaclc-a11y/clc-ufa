"""
publish_photos.py — одно окно: разметить новые фото и одной кнопкой отправить их на сайт.

Категоризатор — ТОТ ЖЕ, что в photo_tagger.py: сгруппированные теги в 3 колонки,
можно добавлять (＋) и удалять (×) категории. Списки берутся прямо из photo_tagger.py
(CATEGORY_GROUPS), добавленные категории хранятся в photo_tags.json — общие для обоих окон.

Как пользоваться:
  1. Положи новые фото в папку  NewPhoto/  (рядом со скриптом).
  2. Запусти publish_photos.cmd (или `python publish_photos.py`).
  3. Для каждого фото отметь категории галочками (можно несколько).
  4. Нажми «🚀 Опубликовать на сайт».

Что делает кнопка «Опубликовать»:
  • сохраняет только выбранную пачку и разметку в NewPhoto/.publisher;
  • добавляет её поверх свежего main в независимой временной копии;
  • не меняет локальные код, манифест, индекс, ветку и коммиты;
  • ждёт успешный deploy.yml для точного SHA и проверяет живые фото/категории;
  • лишь затем архивирует неизменённые оригиналы и снимает разметку пачки.
При ошибке повторяет ту же пачку по квитанции. См. docs/photo-publisher.md.
"""
import os, sys, json, shutil, subprocess, threading
import tkinter as tk
from tkinter import messagebox
from PIL import Image, ImageTk, ImageOps

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from photo_tagger import CATEGORY_GROUPS          # тот же набор категорий, что в тэггере
from portfolio_maps import SKIP_TAGS, categories_for, custom_categories, unmapped
import safe_photo_publisher as safe_publisher

# ─── Пути ────────────────────────────────────────────────────────────────────
ROOT         = os.path.dirname(os.path.abspath(__file__))
# Папки с фото. На рабочих компьютерах (Windows) это диск O:; на других системах
# и в тестах — NewPhoto рядом со скриптом. Можно переопределить переменными
# окружения CLC_NEW_PHOTOS_DIR и CLC_PUBLISHED_DIR.
_O_NEW  = r"O:\Полезная информация\Новые фото\Неопубликованные"
_O_DONE = r"O:\Полезная информация\Новые фото\Опубликованные"
NEWDIR  = os.environ.get("CLC_NEW_PHOTOS_DIR") or (
    _O_NEW if os.name == "nt" and os.path.isdir(os.path.dirname(_O_NEW)) else os.path.join(ROOT, "NewPhoto"))
PUBLISHED_DIR = os.environ.get("CLC_PUBLISHED_DIR") or (
    _O_DONE if NEWDIR == _O_NEW else None)       # None → NEWDIR/_published
TAGS_FILE    = os.path.join(ROOT, "photo_tags.json")     # отсюда берём extra_cats (общие с тэггером)
ASSIGN_FILE  = os.path.join(NEWDIR, ".assignments.json")
EXTS         = (".jpg", ".jpeg", ".png", ".webp", ".jfif")

# ─── Цвета ───────────────────────────────────────────────────────────────────
ORANGE = "#FF6B00"
GREEN  = "#1f9d3a"; GREEN_D = "#16802e"
BG = "#111"; BG2 = "#0d0d0d"; PANEL = "#0a0a0a"; CARD = "#1e1e1e"

# базовые (неудаляемые) категории
BASE_CATS = {c for _, cats in CATEGORY_GROUPS for c in cats}


# ─── Оптимизация фото под быструю загрузку страниц ───────────────────────────
MAX_SIDE     = 1920     # длинная сторона (как в scripts/compress-images.mjs)
JPEG_QUALITY = 82       # качество JPEG (визуально без потерь, но заметно легче)

def _has_real_transparency(img):
    """PNG/RGBA с реально прозрачными пикселями (а не полностью непрозрачным альфа)."""
    if img.mode == "P":
        return "transparency" in img.info
    if img.mode in ("RGBA", "LA"):
        try:
            return img.getchannel("A").getextrema()[0] < 255
        except Exception:
            return True
    return False

def output_ext(src):
    """Расширение публикуемого файла: фото → .jpg, с прозрачностью → сохраняем формат."""
    try:
        with Image.open(src) as im:
            if _has_real_transparency(im):
                return os.path.splitext(src)[1].lower() or ".png"
    except Exception:
        return os.path.splitext(src)[1].lower() or ".jpg"
    return ".jpg"

def optimize_image(src, dst):
    """Ресайз до MAX_SIDE + пережатие. Фото → JPEG, прозрачные → PNG. Поворот по EXIF.
    Если оптимизация не уменьшила файл (и формат тот же) — оставляем оригинал.
    Возвращает (размер_до, размер_после) в байтах."""
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)          # применяем поворот из EXIF
        if max(im.size) > MAX_SIDE:
            im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        if dst.lower().endswith(".png"):
            im.save(dst, "PNG", optimize=True)
        elif dst.lower().endswith(".webp"):
            im.save(dst, "WEBP", quality=JPEG_QUALITY, method=5)
        else:
            im.convert("RGB").save(dst, "JPEG", quality=JPEG_QUALITY,
                                   optimize=True, progressive=True)
    # если формат тот же и меньше не стало — вернём оригинал (не портим то, что уже лёгкое)
    if (os.path.splitext(src)[1].lower() == os.path.splitext(dst)[1].lower()
            and os.path.getsize(dst) >= os.path.getsize(src)):
        shutil.copy2(src, dst)
    return os.path.getsize(src), os.path.getsize(dst)


# ─── Данные ──────────────────────────────────────────────────────────────────
def scan_photos():
    os.makedirs(NEWDIR, exist_ok=True)
    return [f for f in sorted(os.listdir(NEWDIR))
            if os.path.isfile(os.path.join(NEWDIR, f))
            and f.lower().endswith(EXTS) and not f.startswith(".")]


def load_assignments():
    if os.path.exists(ASSIGN_FILE):
        with open(ASSIGN_FILE, encoding="utf-8") as stream:
            return json.load(stream)
    return {}


def save_assignments(assign):
    os.makedirs(NEWDIR, exist_ok=True)
    safe_publisher.atomic_json(ASSIGN_FILE, assign)


def load_extra():
    if os.path.exists(TAGS_FILE):
        try:
            with open(TAGS_FILE, encoding='utf-8') as stream:
                return json.load(stream).get('extra_cats', {})
        except Exception:
            return {}
    return {}


def save_extra(extra):
    data = {}
    if os.path.exists(TAGS_FILE):
        with open(TAGS_FILE, encoding='utf-8') as stream:
            data = json.load(stream)  # malformed owner data must never be overwritten
    data['extra_cats'] = extra
    safe_publisher.atomic_json(TAGS_FILE, data)


# ─── Приложение ──────────────────────────────────────────────────────────────
class PublishApp:
    def __init__(self, root):
        self.root = root
        root.title("🚀 CLC — Публикация фото на сайт")
        root.configure(bg=BG)
        root.geometry("1480x900")
        root.minsize(1100, 720)

        self.extra      = load_extra()
        self.photos     = scan_photos()
        self.assign     = load_assignments()  # retain old/unknown tags for recoverable retries
        self.idx        = 0
        self.img_ref    = None
        self.check_vars = {}     # tag -> BooleanVar
        self.busy       = False

        self._build_ui()
        self._bind_keys()
        self._show_photo()

    # ── UI ───────────────────────────────────────────────────────────────────
    def _build_ui(self):
        from tkinter import ttk
        from portfolio_manager_ui import PortfolioTab
        self.notebook = ttk.Notebook(self.root)
        self.root.rowconfigure(0, weight=1)
        self.root.columnconfigure(0, weight=1)
        self.notebook.grid(row=0, column=0, sticky='nsew')
        self.new_tab = tk.Frame(self.notebook, bg=BG)
        site = tk.Frame(self.notebook, bg=BG)
        self.notebook.add(self.new_tab, text='Новые фото')
        self.notebook.add(site, text='Фото на сайте')
        self.site_tab = PortfolioTab(self, site, ROOT)
        top = tk.Frame(self.new_tab, bg=BG2, pady=8)
        top.pack(fill="x")
        self.lbl_progress = tk.Label(top, text="", bg=BG2, fg=ORANGE,
                                     font=("Consolas", 14, "bold"))
        top.columnconfigure(0, weight=1)
        top.columnconfigure(1, weight=1)
        self.lbl_progress.grid(row=0, column=0, sticky="w", padx=16)
        self.lbl_file = tk.Label(top, text="", bg=BG2, fg="#666", font=("Consolas", 11))
        self.lbl_file.configure(wraplength=450, anchor="w", justify="left")
        self.lbl_file.grid(row=0, column=1, sticky="ew", padx=4)
        self._flat_btn(top, "📁  Открыть папку с новыми фото", self.open_folder).grid(row=1, column=1, sticky="e", padx=8)
        self._flat_btn(top, "🔄  Обновить список", self.refresh).grid(row=1, column=0, sticky="w", padx=16)

        main = tk.Frame(self.new_tab, bg=BG)
        main.pack(fill="both", expand=True, padx=10, pady=8)

        # Левая колонка: фото + навигация
        left = tk.Frame(main, bg=BG, width=500)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        self.img_label = tk.Label(left, bg=PANEL, fg="#555", font=("Arial", 13))
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.img_label.grid(row=0, column=0, sticky="nsew")
        nav = tk.Frame(left, bg=BG, pady=8)
        nav.grid(row=1, column=0, sticky="ew")
        self._nav_btn(nav, "◀  Назад", self.prev_photo).pack(side="left", padx=4)
        self._nav_btn(nav, "Пропустить", self.skip_photo, bg="#1a1a1a", fg="#777").pack(side="left", padx=4)
        self._nav_btn(nav, "Дальше  ▶", self.next_photo).pack(side="right", padx=4)

        # Правая колонка: категории (как в photo_tagger)
        right = tk.Frame(main, bg=BG)
        right.pack(side="right", fill="both", expand=True, padx=(12, 0))
        tk.Label(right, text="КАТЕГОРИИ", bg=BG, fg=ORANGE,
                 font=("Consolas", 12, "bold")).grid(row=0, column=0, sticky="w")
        tk.Label(right, text="Можно выбрать несколько  •  ＋ добавить, × удалить категорию",
                 bg=BG, fg="#666", font=("Arial", 10), wraplength=530, justify="left").grid(row=1, column=0, sticky="w", pady=(0, 8))

        cat_wrap = tk.Frame(right, bg=BG)
        right.rowconfigure(2, weight=1)
        right.columnconfigure(0, weight=1)
        cat_wrap.grid(row=2, column=0, sticky="nsew")
        self.cat_canvas = tk.Canvas(cat_wrap, bg=BG, highlightthickness=0)
        sb = tk.Scrollbar(cat_wrap, orient="vertical", command=self.cat_canvas.yview)
        self.cat_inner = tk.Frame(self.cat_canvas, bg=BG)
        self.cat_inner.bind("<Configure>", lambda e: self.cat_canvas.configure(
            scrollregion=self.cat_canvas.bbox("all")))
        self.cat_window = self.cat_canvas.create_window((0, 0), window=self.cat_inner, anchor="nw")
        self.cat_canvas.bind('<Configure>', self._layout_category_columns)
        self.cat_canvas.configure(yscrollcommand=sb.set)
        self.cat_canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.cat_canvas.bind_all("<MouseWheel>", lambda e: self.site_tab.wheel(e) if self._on_site_tab()
                                 else self.cat_canvas.yview_scroll(-1 * (e.delta // 120), "units"))

        tk.Button(right, text="＋  Добавить категорию", command=self.add_category,
                  bg=BG, fg=ORANGE, relief="flat", font=("Arial", 11), cursor="hand2",
                  pady=8, activebackground="#1a1a1a").grid(row=3, column=0, sticky="ew", pady=(8, 0))
        self.lbl_selected = tk.Label(right, text="", bg=BG, fg=ORANGE, font=("Arial", 10),
                                     wraplength=620, justify="left", anchor="w")
        self.lbl_selected.grid(row=4, column=0, sticky="ew", pady=(6, 0))

        # Низ: публикация + лог
        bottom = tk.Frame(self.root, bg=BG2)
        bottom.grid(row=1, column=0, sticky="ew")
        bar = tk.Frame(bottom, bg=BG2, pady=10)
        bar.pack(fill="x")
        self.lbl_status = tk.Label(bar, text="", bg=BG2, fg="#888",
                                   font=("Consolas", 11), anchor="w")
        self.lbl_status.pack(side="left", padx=16, fill="x", expand=True)
        self.btn_publish = tk.Button(
            bar, text="🚀  ОПУБЛИКОВАТЬ НА САЙТ", command=self.publish,
            bg=GREEN, fg="white", relief="flat", font=("Arial", 14, "bold"),
            cursor="hand2", padx=28, pady=12, bd=0,
            activebackground=GREEN_D, activeforeground="white")
        self.btn_publish.pack(side="right", padx=16)

        self.logwrap = logwrap = tk.Frame(bottom, bg=BG2)
        logwrap.pack(fill="x", padx=16, pady=(0, 10))
        self.log = tk.Text(logwrap, height=6, bg=PANEL, fg="#bbb", font=("Consolas", 9),
                           relief="flat", bd=0, wrap="word", state="disabled")
        logsb = tk.Scrollbar(logwrap, command=self.log.yview)
        self.log.configure(yscrollcommand=logsb.set)
        self.log.pack(side="left", fill="both", expand=True)
        logsb.pack(side="right", fill="y")

        self._render_categories()
        self.notebook.bind('<<NotebookTabChanged>>', lambda e: self._tab_changed())

    def _on_site_tab(self):
        return self.notebook.index('current') == 1

    def _tab_changed(self):
        """Кнопка новых фото и журнал на вкладке сайта не нужны: место отдаём фотографиям."""
        site = self._on_site_tab()
        if site:
            self.btn_publish.pack_forget()
            self.logwrap.pack_forget()
            self.site_tab.opened()
        else:
            self.btn_publish.pack(side="right", padx=16)
            self.logwrap.pack(fill="x", padx=16, pady=(0, 10))

    def _flat_btn(self, parent, text, cmd):
        return tk.Button(parent, text=text, command=cmd, bg="#1a1a1a", fg=ORANGE,
                         relief="flat", font=("Arial", 10), cursor="hand2",
                         padx=12, pady=5, bd=0,
                         activebackground="#2a2a2a", activeforeground=ORANGE)

    def _nav_btn(self, parent, text, cmd, bg=CARD, fg="white"):
        return tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, relief="flat",
                         font=("Arial", 12), cursor="hand2", padx=18, pady=9, bd=0,
                         activebackground="#3a3a3a", activeforeground="white")

    # ── Категории (порт из photo_tagger) ──────────────────────────────────────
    def _layout_category_columns(self, event=None):
        """Keep existing category controls reachable in the vertical scroller."""
        cols = self.cat_inner.winfo_children()
        if not cols:
            return
        width = max(1, self.cat_canvas.winfo_width())
        stacked = width < sum(col.winfo_reqwidth() + 10 for col in cols)
        for index, col in enumerate(cols):
            self.cat_inner.columnconfigure(index, weight=0, uniform='')
            col.grid(row=index if stacked else 0, column=0 if stacked else index,
                     sticky='nsew', padx=(0, 10))
        for index in range(1 if stacked else len(cols)):
            self.cat_inner.columnconfigure(index, weight=1)
        self.cat_canvas.itemconfigure(self.cat_window, width=width)

    def _render_categories(self):
        for w in self.cat_inner.winfo_children():
            w.destroy()
        self.check_vars.clear()

        cols = [tk.Frame(self.cat_inner, bg=BG) for _ in range(3)]
        for i, c in enumerate(cols):
            c.grid(row=0, column=i, sticky="nsew", padx=(0, 10))
            self.cat_inner.columnconfigure(i, weight=1, uniform="cat")

        col_map = {
            "Лазерная резка": cols[0], "Гравировка на металле": cols[0], "Фрезерная резка": cols[0],
            "УФ-печать": cols[1], "Гравировка на неметаллах": cols[1], "Служебные": cols[1],
            "Изделия из фанеры / акрила / дерева": cols[2],
        }

        def delete_extra(group_name, cat_name):
            if self.busy:
                return
            if not messagebox.askyesno("Удалить категорию",
                                       f'Удалить «{cat_name}» из «{group_name}»?', parent=self.root):
                return
            if group_name in self.extra and cat_name in self.extra[group_name]:
                self.extra[group_name].remove(cat_name)
            for gname, cats in CATEGORY_GROUPS:
                if gname == group_name and cat_name in cats:
                    cats.remove(cat_name); break
            # Remove only the optional checkbox, never historical input tags.
            # Those remain visible as unknown input and block unsafe publication.
            save_extra(self.extra); save_assignments(self.assign)
            self._render_categories()
            self._restore_checks()

        def render_group(parent, group_name, cats):
            extra_set = set(self.extra.get(group_name, [])) - BASE_CATS  # штатные уже есть в своём разделе
            combined = list(dict.fromkeys(cats + list(extra_set)))
            if group_name != "Служебные":
                combined = sorted(combined, key=lambda s: s.lower())
            tk.Label(parent, text=group_name.upper(), bg=BG, fg=ORANGE,
                     font=("Consolas", 9, "bold"), anchor="w").pack(fill="x", pady=(12, 3), padx=2)
            for cat in combined:
                is_extra = cat not in BASE_CATS
                row = tk.Frame(parent, bg=BG)
                row.pack(fill="x", pady=1)
                var = tk.BooleanVar()
                self.check_vars[cat] = var
                tk.Checkbutton(row, variable=var, text=cat, bg=BG, fg="#ccc",
                               selectcolor="#2a2a2a", activebackground=BG, activeforeground="white",
                               font=("Arial", 11), cursor="hand2", anchor="w",
                               command=self._on_check).pack(side="left", fill="x", expand=True, padx=4)
                if is_extra:
                    tk.Button(row, text="×", command=lambda g=group_name, c=cat: delete_extra(g, c),
                              bg=BG, fg="#555", relief="flat", font=("Arial", 12, "bold"),
                              cursor="hand2", padx=4, pady=0, bd=0,
                              activebackground=BG, activeforeground="#ff4444").pack(side="right", padx=(0, 4))

        for group_name, cats in CATEGORY_GROUPS:
            render_group(col_map.get(group_name, cols[0]), group_name, cats)

        self._restore_checks()
        self.root.after_idle(self._layout_category_columns)

    def add_category(self):
        groups = [g for g, _ in CATEGORY_GROUPS if g != "Служебные"]
        win = tk.Toplevel(self.root); win.title("Добавить категорию")
        win.configure(bg=BG); win.geometry("420x400"); win.grab_set()
        tk.Label(win, text="Выберите раздел:", bg=BG, fg="white",
                 font=("Arial", 11)).pack(pady=(16, 6))
        gvar = tk.StringVar(value=groups[0])
        for g in groups:
            tk.Radiobutton(win, text=g, variable=gvar, value=g, bg=BG, fg="#ccc",
                           selectcolor="#333", activebackground=BG,
                           font=("Arial", 10)).pack(anchor="w", padx=20)
        tk.Label(win, text="Название категории:", bg=BG, fg="white",
                 font=("Arial", 11)).pack(pady=(14, 4))
        entry = tk.Entry(win, font=("Arial", 12), bg=CARD, fg="white",
                         insertbackground="white", relief="flat", bd=6)
        entry.pack(fill="x", padx=20); entry.focus()

        def confirm():
            name = entry.get().strip(); group = gvar.get()
            if not name:
                return
            try:
                name = next(iter(custom_categories([name]).values()))
            except ValueError as error:
                messagebox.showwarning("Название не подходит", str(error), parent=win); return
            existing = [c for _, cats in CATEGORY_GROUPS for c in cats]
            existing += [c for grp in self.extra.values() for c in grp]
            if name.casefold() in {c.casefold() for c in existing}:
                messagebox.showwarning("Дубль", f'Категория «{name}» уже есть.', parent=win); return
            self.extra.setdefault(group, []).append(name)
            save_extra(self.extra)
            for gname, cats in CATEGORY_GROUPS:
                if gname == group:
                    cats.append(name); cats.sort(key=lambda s: s.lower()); break
            self._render_categories(); self._restore_checks()
            win.destroy()

        tk.Button(win, text="Добавить", command=confirm, bg=ORANGE, fg="white",
                  relief="flat", font=("Arial", 11, "bold"), pady=8,
                  cursor="hand2").pack(fill="x", padx=20, pady=14)
        win.bind("<Return>", lambda e: confirm())

    def _restore_checks(self):
        sel = set(self.assign.get(self._current(), []))
        for cat, var in self.check_vars.items():
            var.set(cat in sel)
        self._update_selected()

    def _selected(self):
        return [cat for cat, var in self.check_vars.items() if var.get()]

    def _on_check(self):
        if self.busy:
            self._restore_checks()
            return
        name = self._current()
        if name:
            # Папка общая: меняем только своё фото, не затирая чужую свежую разметку.
            self.assign = load_assignments()
            # Unknown legacy tags are not rendered as checkboxes, but remain
            # recoverable input. Never silently drop them when editing known tags.
            sel = self._selected() + [tag for tag in self.assign.get(name, []) if tag not in self.check_vars]
            if sel:
                self.assign[name] = sel
            else:
                self.assign.pop(name, None)
            save_assignments(self.assign)
        self._update_selected()
        self._update_progress()
        self._update_publish_btn()

    def _update_selected(self):
        sel = self._selected()
        self.lbl_selected.config(text=("✓ " + "    ✓ ".join(sel)) if sel else "")

    # ── Показ фото ─────────────────────────────────────────────────────────────
    def _current(self):
        return self.photos[self.idx] if self.photos else None

    def _update_progress(self):
        total = len(self.photos)
        done = len(self._ready())
        skipped = sum(1 for f in self.photos if self.assign.get(f)) - done
        cur = self.idx + 1 if total else 0
        self.lbl_progress.config(
            text=f"  {cur} / {total}   •   к публикации: {done}"
                 + (f"   •   пропущено: {skipped}" if skipped else "")
                 + f"   •   без категории: {total - done - skipped}")

    def _show_photo(self):
        name = self._current()
        self._update_progress()
        if not name:
            self.img_label.config(image="",
                                  text="Папка с новыми фото пуста.\n\nПоложи фото и нажми «Обновить список».")
            self.lbl_file.config(text="")
            for var in self.check_vars.values():
                var.set(False)
            self._update_selected(); self._update_publish_btn()
            return
        self.lbl_file.config(text=name)
        self._draw_image(os.path.join(NEWDIR, name))
        self._restore_checks()
        self._update_publish_btn()

    def _draw_image(self, path):
        try:
            img = Image.open(path)
            img.thumbnail((480, 640), Image.LANCZOS)
            self.img_ref = ImageTk.PhotoImage(img)
            self.img_label.config(image=self.img_ref, text="")
        except Exception as e:
            self.img_label.config(image="", text=f"Не открыть фото:\n{e}", fg="#e55")

    def _sync_busy(self):
        # Disable real widgets as well as guarding callbacks. Retain their prior
        # states (notably readonly comboboxes and initially disabled buttons).
        if not hasattr(self.root, 'winfo_children'):
            return
        if self.busy and not getattr(self, '_disabled_widgets', None):
            self._disabled_widgets = []
            def visit(parent):
                for widget in parent.winfo_children():
                    if 'state' in widget.keys():
                        previous = str(widget.cget('state'))
                        self._disabled_widgets.append((widget, previous))
                        widget.configure(state='disabled')
                    visit(widget)
            visit(self.root)
        elif not self.busy:
            for widget, previous in getattr(self, '_disabled_widgets', []):
                if widget.winfo_exists():
                    widget.configure(state=previous)
            self._disabled_widgets = []

    def _update_publish_btn(self):
        self._sync_busy()
        if self.busy:
            if hasattr(self, 'btn_publish'):
                self.btn_publish.config(state='disabled')
            return
        pending = safe_publisher.load_batch(NEWDIR)
        if hasattr(self, 'site_tab'):
            self.site_tab.pending_changed(pending)
        if pending and not pending.get('complete'):
            label = '⏳  ПОВТОРИТЬ ИЗМЕНЕНИЕ / ВОССТАНОВЛЕНИЕ' if pending.get('kind') == 'edit' else '⏳  ПОВТОРИТЬ ПРОВЕРКУ / ПУБЛИКАЦИЮ ПАЧКИ'
            self.btn_publish.config(state='normal', text=label)
            return
        n = len(self._ready())
        if n:
            self.btn_publish.config(state="normal", text=f"🚀  ОПУБЛИКОВАТЬ НА САЙТ  ({n})")
        else:
            self.btn_publish.config(state="disabled", text="🚀  ОПУБЛИКОВАТЬ НА САЙТ")

    # ── Навигация ──────────────────────────────────────────────────────────────
    def next_photo(self):
        if self.busy:
            return
        if self.photos and self.idx < len(self.photos) - 1:
            self.idx += 1; self._show_photo()

    def prev_photo(self):
        if self.busy:
            return
        if self.photos and self.idx > 0:
            self.idx -= 1; self._show_photo()

    def skip_photo(self):
        self.next_photo()

    def _ready(self):
        """Фото к публикации: есть хотя бы один тег, кроме «Пропустить (не в тему)»."""
        return [f for f in self.photos if any(t not in SKIP_TAGS for t in self.assign.get(f, []))]

    def refresh(self):
        if self.busy:
            return
        self.assign = load_assignments()  # папка общая: разметку мог изменить другой компьютер
        self.photos = scan_photos()
        self.idx = min(self.idx, max(0, len(self.photos) - 1))
        self._show_photo()

    def open_folder(self):
        os.makedirs(NEWDIR, exist_ok=True)
        if os.name == "nt":
            os.startfile(NEWDIR)
        else:
            subprocess.Popen(["xdg-open", NEWDIR])

    # ── Лог ─────────────────────────────────────────────────────────────────────
    def _log(self, msg):
        def _():
            self.log.config(state="normal")
            self.log.insert("end", msg + "\n"); self.log.see("end")
            self.log.config(state="disabled")
        self.root.after(0, _)

    def _set_status(self, msg, color="#888"):
        self.root.after(0, lambda: self.lbl_status.config(text=msg, fg=color))

    # ── Публикация ───────────────────────────────────────────────────────────────
    def publish(self):
        if self.busy:
            return
        pending = safe_publisher.load_batch(NEWDIR)
        resuming = pending and not pending.get('complete')
        if resuming and pending.get('kind') == 'edit':
            msg = 'Повторить прошлое сохранение. ' + self._describe_changes(pending)
            if self._confirm_changes(msg):
                self.busy = True
                self._update_publish_btn()
                threading.Thread(target=self._operation_worker, args=(pending,), daemon=True).start()
            return
        ready = self._ready()
        if not ready and not resuming:
            messagebox.showinfo("Нечего публиковать",
                                "Сначала отметь хотя бы у одного фото категорию.")
            return
        created = {}
        if not resuming:
            try:
                for name in ready:
                    created.update(self._new_categories(name, self.assign[name]))
            except ValueError as error:
                messagebox.showerror("Проверьте категории", str(error))
                return
        no_cat = sum(1 for f in self.photos if not self.assign.get(f))
        skipped = len(self.photos) - len(ready) - no_cat
        msg = ("Продолжить сохранённую пачку? Новые фото пока не добавляются."
               if resuming else f"Опубликовать {len(ready)} фото на сайт?\n\n" + "\n".join(ready[:12])
               + (f"\n…и ещё {len(ready) - 12}" if len(ready) > 12 else ""))
        if skipped and not resuming:
            msg += f"\n\n{skipped} фото с отметкой «Пропустить (не в тему)» не публикуются."
        if no_cat and not resuming:
            msg += f"\n\n{no_cat} фото без категории будут пропущены (останутся в папке «Неопубликованные»)."
        if created:
            msg += "\n\nСвои категории — если такого фильтра в портфолио ещё нет, он появится на сайте: " + ", ".join(created.values()) + "."
        msg += "\n\nФото уедут в портфолио, изменения запушатся и сайт пересоберётся."
        if not messagebox.askyesno("Публикация", msg):
            return
        self.busy = True
        self._update_publish_btn()
        self.btn_publish.config(state="disabled", text="⏳  Публикую…")
        self.log.config(state="normal"); self.log.delete("1.0", "end"); self.log.config(state="disabled")
        threading.Thread(target=self._publish_worker, args=(ready,), daemon=True).start()

    def _confirm_changes(self, details):
        """Scrollable, explicit review even for hundreds of selected memberships."""
        from tkinter import ttk
        dialog = tk.Toplevel(self.root)
        dialog.title('Сохранить изменения на сайте?')
        dialog.geometry('1000x700')
        dialog.minsize(640, 400)
        dialog.transient(self.root)
        dialog.grab_set()
        approved = [False]
        dialog.columnconfigure(0, weight=1)
        dialog.rowconfigure(2, weight=1)
        ttk.Label(dialog, text='Проверьте список. До нажатия «Сохранить на сайт» ничего не изменится.').grid(row=0, column=0, padx=14, pady=12)
        ttk.Label(dialog, text='Убранные фото исчезают из портфолио, но физические файлы сохраняются: прямая ссылка (URL) на картинку может открываться. Вернуть фото можно через «Историю изменений».', wraplength=600, justify='left').grid(row=1, column=0, sticky='ew', padx=14, pady=(0, 12))
        body = ttk.Frame(dialog)
        body.grid(row=2, column=0, sticky='nsew', padx=14)
        text = tk.Text(body, wrap='word', font=('Consolas', 11))
        scroll = ttk.Scrollbar(body, command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.insert('1.0', details)
        text.configure(state='disabled')
        text.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')
        controls = ttk.Frame(dialog)
        controls.grid(row=3, column=0, sticky='ew', padx=14, pady=12)
        def confirm():
            approved[0] = True
            dialog.destroy()
        cancel = ttk.Button(controls, text='Отмена', command=dialog.destroy)
        cancel.pack(side='right', padx=8)
        ttk.Button(controls, text='Сохранить на сайт', command=confirm).pack(side='right')
        cancel.focus_set()
        dialog.bind('<Escape>', lambda event: dialog.destroy())
        self.root.wait_window(dialog)
        return approved[0]

    def _describe_changes(self, operation):
        label = self.site_tab.label if hasattr(self, 'site_tab') else str
        lines = ['Изменится фото: ' + str(len(operation['changes']))]
        for name, change in operation['changes'].items():
            before = ', '.join(map(label, (change['before'] or {}).get('categories', []))) or 'нет на сайте'
            after = ', '.join(map(label, (change['after'] or {}).get('categories', []))) or 'УБРАТЬ С САЙТА'
            lines.append(name + '\n  было:   ' + before + '\n  станет: ' + after)
        lines.append('Файлы фото не удаляются. Прямой URL картинки может остаться доступным, '
                     'поэтому для конфиденциальных фото этого недостаточно.')
        return '\n\n'.join(lines)

    def _submit_operation(self, operation):
        if self.busy:
            return
        try:
            pending = safe_publisher.load_batch(NEWDIR)
            if pending and not pending.get('complete'):
                messagebox.showinfo('Сначала завершите пачку', 'Прошлая публикация не завершена. Нажмите кнопку повтора: для новых фото она внизу вкладки «Новые фото», для категорий — вверху вкладки «Фото на сайте».')
                return
            if not self._confirm_changes(self._describe_changes(operation)):
                return
            if pending:
                safe_publisher.atomic_json(os.path.join(NEWDIR, '.publisher', 'last-completed.json'), pending)
            safe_publisher.save_batch(NEWDIR, operation)
            self.busy = True
            self._update_publish_btn()
            threading.Thread(target=self._operation_worker, args=(operation,), daemon=True).start()
        except Exception as error:
            self._publication_failed(str(error))

    def cancel_pending_operation(self):
        if self.busy:
            return
        if not messagebox.askyesno('Отменить неподтверждённое изменение',
                'Отменить прошлое изменение категорий?\n'
                'Если оно уже успело уйти на сайт, отмена не сработает: тогда нажмите «Повторить».'):
            return
        self.busy = True
        self._update_publish_btn()
        threading.Thread(target=self._cancel_operation_worker, daemon=True).start()

    def _cancel_operation_worker(self):
        import portfolio_manager as manager
        try:
            manager.cancel_operation(ROOT, NEWDIR)
            def finished():
                self.busy = False
                self._update_publish_btn()
                if hasattr(self, 'site_tab'):
                    self.site_tab.refresh()
                self._set_status('Прошлое изменение отменено, на сайте ничего не поменялось.', ORANGE)
            self.root.after(0, finished)
        except Exception as error:
            self._publication_failed(str(error))

    def _operation_worker(self, operation):
        """Same durable publication gates as uploads, without touching input files."""
        try:
            self._set_status('Отправляю изменения…', ORANGE)
            sha = safe_publisher.publish_batch(ROOT, NEWDIR, operation, log=self._log)
            self._log('main принял SHA ' + sha + '; жду точный deploy.yml.')
            self._set_status('Изменения отправлены, сайт обновляется. Обычно это несколько минут, окно не закрывайте.', ORANGE)
            run = safe_publisher.wait_for_deploy(sha)
            operation['workflow_run_id'] = run['id']
            safe_publisher.save_batch(NEWDIR, operation)
            safe_publisher.verify_live(operation)
            operation['verified'] = True
            operation['complete'] = True
            safe_publisher.save_batch(NEWDIR, operation)
            def finished():
                self.busy = False
                self._update_publish_btn()
                self._set_status('Готово: изменения уже на сайте.', GREEN)
                if hasattr(self, 'site_tab'):
                    self.site_tab.operation_finished(operation)
                messagebox.showinfo('Готово', 'Изменения уже на сайте.')
            self.root.after(0, finished)
        except Exception as error:
            self._publication_failed(str(error))

    def _new_categories(self, name, tags):
        """Теги этого фото, которым нужен свой фильтр на сайте: {id: подпись}."""
        bad = unmapped(tags)
        if not bad:
            return {}
        offered = {c for _, cats in CATEGORY_GROUPS for c in cats}
        offered.update(c for cats in self.extra.values() for c in cats)
        gone = [t for t in bad if t not in offered]
        if gone:  # галочку уже удалили — не создаём категорию по старой разметке
            raise ValueError(f"{name}: теги без категории: {', '.join(gone)}. Исправьте разметку.")
        return custom_categories(bad)

    def _publish_worker(self, ready):
        try:
            self._set_status("Готовлю или восстанавливаю выбранную пачку…", ORANGE)
            selected, created = [], {}
            pending = safe_publisher.load_batch(NEWDIR)
            if not pending or pending.get('complete'):
                for name in ready:
                    tags = list(self.assign.get(name, []))
                    own = self._new_categories(name, tags)
                    created.update(own)
                    cats = list(dict.fromkeys([*categories_for(tags), *own]))
                    if cats:
                        selected.append((name, cats, tags))
            batch = safe_publisher.prepare_batch(
                NEWDIR, selected,
                lambda src, dst: optimize_image(str(src), str(dst)), output_ext)
            if created:
                batch['new_categories'] = created
                safe_publisher.save_batch(NEWDIR, batch)
            self._set_status("Отправляю выбранную пачку из чистой копии main…", ORANGE)
            sha = safe_publisher.publish_batch(ROOT, NEWDIR, batch, log=self._log)
            self._log(f"main принял SHA {sha}. Это ещё не подтверждение сайта.")
            self._set_status("Жду успешный deploy.yml именно этого SHA (до 20 минут)…", ORANGE)
            run = safe_publisher.wait_for_deploy(sha)
            batch['workflow_run_id'] = run['id']
            safe_publisher.save_batch(NEWDIR, batch)
            self._set_status("Проверяю изображения и категории на clc-ufa.ru…", ORANGE)
            safe_publisher.verify_live(batch)
            batch['verified'] = True
            safe_publisher.save_batch(NEWDIR, batch)
            self.root.after(0, lambda: self._finish_ui(batch, pushed=True))
        except Exception as error:
            self._publication_failed(str(error))

    def _publication_failed(self, detail):
        self._log("✖ Публикация не подтверждена: " + detail)
        try:
            pending = safe_publisher.load_batch(NEWDIR)
        except Exception:
            pending = None
        edit = bool(pending) and pending.get('kind') == 'edit' and not pending.get('complete')
        self._set_status("Сохранение не подтвердилось. Кнопки «Повторить» и «Отменить его» — вверху вкладки «Фото на сайте»." if edit else
                         "Не подтверждено. Оригиналы и разметка сохранены; повторите публикацию.", "#e9a000")
        def failed():
            self.busy = False
            self._update_publish_btn()
            if edit:
                messagebox.showerror("Сохранение не подтвердилось",
                    "Изменения могли уже уйти на сайт, но проверить это не получилось.\n\n"
                    "Нажмите «Повторить» вверху вкладки «Фото на сайте»: повтор безопасен, ничего не задвоится. "
                    "Если не помогает — «Отменить его».\n\nПодробности: " + detail)
                return
            messagebox.showerror("Публикация не подтверждена",
                detail + "\n\nPush мог уже пройти. Оригиналы, разметка и квитанция сохранены. "
                "Нажмите «Опубликовать» ещё раз: продолжится та же пачка без новых дублей. "
                "Не удаляйте папку .publisher в папке с новыми фото.")
        self.root.after(0, failed)

    def _finish_ui(self, published, pushed):
        if not pushed:
            self.busy = False
            self._update_publish_btn()
            return
        try:
            self.assign = safe_publisher.archive_batch(NEWDIR, published, load_assignments(), PUBLISHED_DIR)
        except Exception as error:
            self._publication_failed(str(error))
            return
        self.busy = False
        self.photos = scan_photos()
        self.idx = 0
        self._show_photo()
        if hasattr(self, 'site_tab'):
            self.site_tab.invalidate('Добавлены новые фото. Список обновится при открытии вкладки.')
        self._set_status("Готово: deploy и живые категории проверены; оригиналы перенесены в папку «Опубликованные».", GREEN)
        messagebox.showinfo("Опубликовано", "Успешный deploy и фото в категориях clc-ufa.ru проверены.\n"
                           "Оригиналы перенесены в папку «Опубликованные».")


    # ── Клавиши ──────────────────────────────────────────────────────────────
    def _close(self):
        if self.busy:
            messagebox.showinfo('Операция выполняется', 'Дождитесь результата. При сбое квитанция позволит повторить операцию.')
            return
        site = getattr(self, 'site_tab', None)
        if site and site.draft and not messagebox.askyesno('Есть несохранённые правки',
                f'Категории {len(site.draft)} фото изменены, но не сохранены на сайт.\nЗакрыть и потерять правки?'):
            return
        if site:
            site.draft.items.clear()
        if site and getattr(site, '_thumbnail_running', False):
            site.invalidate('Дожидаюсь завершения текущего запроса миниатюры перед закрытием…')
            self.root.after(100, self._close)
            return
        self.root.destroy()

    def _bind_keys(self):
        self.root.protocol('WM_DELETE_WINDOW', self._close)
        # Эти клавиши относятся к новым фото: на вкладке сайта они не должны листать их или закрывать окно.
        for key, action in (("<Right>", self.next_photo), ("<Return>", self.next_photo), ("<Left>", self.prev_photo),
                            ("<space>", self.skip_photo), ("<Escape>", self._close)):
            self.root.bind(key, lambda e, act=action: None if self._on_site_tab() else act())


# ─── Запуск ──────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    with safe_publisher.publisher_lock(NEWDIR):
        root = tk.Tk()
        PublishApp(root)
        root.mainloop()
