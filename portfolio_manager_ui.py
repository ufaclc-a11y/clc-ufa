"""Вкладка «Фото на сайте»: сетка фото, категории справа, правки копятся и сохраняются одной кнопкой.

No network or GUI creation at import time.
"""
import hashlib
import io
import os
import tempfile
import threading
import time
import tkinter as tk
from collections import OrderedDict
from pathlib import Path
from tkinter import ttk, messagebox
from urllib.parse import quote

from PIL import Image, ImageOps, ImageTk

import portfolio_manager as manager
import safe_photo_publisher as safe
from portfolio_maps import ALL_PREFIX

SITE = 'https://clc-ufa.ru'
ALL = 'Все категории'
ORANGE, GREEN, RED = '#FF6B00', '#1f9d3a', '#c0392b'
BG, BG2, PANEL, CARD = '#111', '#0d0d0d', '#0a0a0a', '#1e1e1e'
TEXT, MUTED = '#eee', '#999'
FONT, SMALL = ('Arial', 10), ('Arial', 9)

THUMB = 176              # сторона квадратного фото в карточке
CARD_W, CARD_H = THUMB + 12, THUMB + 62
GAP = 10
PREVIEW = (390, 170)     # фото в правой панели
STORED = 420             # размер миниатюры в кеше на диске
WORKERS = 4


def thumbnail_cache_dir():
    return Path(os.environ.get('LOCALAPPDATA') or tempfile.gettempdir()) / 'clc-photo-thumbnails'


class PortfolioTab:
    MEMORY = 240         # миниатюр в памяти

    def __init__(self, owner, frame, root_path):
        self.owner, self.frame, self.root_path = owner, frame, root_path
        self.snapshot = None
        self.draft = manager.Draft()
        self.selected = set()
        self.names = []              # найденные фото в порядке показа
        self.anchor = None           # последнее нажатое фото: для Shift и большого просмотра
        self.only_changed = False
        self.generation = 0
        self.live_hashes = {}        # что сейчас лежит на сайте
        self.cards = {}              # показанные сейчас карточки: фото -> номер места
        self.columns = 1
        self.cache_dir = thumbnail_cache_dir()
        self.thumbnails = OrderedDict()  # фото -> (sha, PNG-байты миниатюры, PhotoImage карточки)
        self._queue, self._workers, self._lock = [], 0, threading.Lock()
        self._failed = set()
        self._category_ids = {ALL: None}
        self._search_job = None
        self.status = tk.StringVar(value='Список фото загрузится автоматически.')
        self._build()

    # ── Окно ──────────────────────────────────────────────────────────────────
    def _button(self, parent, text, command, bg='#2a2a2a', fg='white', **options):
        return tk.Button(parent, text=text, command=command, bg=bg, fg=fg, relief='flat', bd=0, font=FONT,
                         cursor='hand2', padx=10, pady=5, activebackground='#3a3a3a', activeforeground='white',
                         disabledforeground='#777', highlightthickness=1, highlightbackground=BG,
                         highlightcolor=ORANGE, **options)

    def _build(self):
        frame = self.frame
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(3, weight=1)

        top = tk.Frame(frame, bg=BG)
        top.grid(row=0, column=0, columnspan=2, sticky='ew', padx=12, pady=(10, 4))
        tk.Label(top, text='Найти:', bg=BG, fg=MUTED, font=FONT).pack(side='left')
        self.search = tk.StringVar()
        self.search_box = tk.Entry(top, textvariable=self.search, width=22, font=('Arial', 11), bg=CARD, fg='white',
                                   insertbackground='white', relief='flat', highlightthickness=1,
                                   highlightbackground='#444', highlightcolor=ORANGE, disabledbackground=CARD)
        self.search_box.pack(side='left', padx=(6, 12), ipady=4)
        self.search.trace_add('write', lambda *_: self._search_later())
        self.category = tk.StringVar(value=ALL)
        self.category_box = ttk.Combobox(top, textvariable=self.category, values=[ALL], state='readonly',
                                         width=32, height=35, font=FONT)
        self.category_box.pack(side='left', ipady=3)
        self.category_box.bind('<<ComboboxSelected>>', lambda event: self._filter())
        self.found_label = tk.Label(top, bg=BG, fg=MUTED, font=FONT)
        self.found_label.pack(side='left', padx=12)
        self._button(top, '🔄  Обновить', self.refresh).pack(side='right')
        self._button(top, '🕘  История изменений…', self._history_dialog).pack(side='right', padx=8)

        tk.Label(frame, textvariable=self.status, bg=BG, fg=MUTED, font=SMALL, anchor='w').grid(
            row=1, column=0, columnspan=2, sticky='ew', padx=12)

        # Незавершённое прошлое изменение: видно только тогда, когда оно есть.
        self.pending_bar = tk.Frame(frame, bg='#3a2a00')
        self.pending_label = tk.Label(self.pending_bar, bg='#3a2a00', fg='#ffd27a', font=FONT, anchor='w', justify='left')
        self.pending_label.pack(side='left', padx=10, pady=6)
        self.pending_cancel = self._button(self.pending_bar, 'Отменить его', self.owner.cancel_pending_operation)
        self.pending_retry = self._button(self.pending_bar, 'Повторить', lambda: self.owner.publish(), bg=ORANGE)

        grid = tk.Frame(frame, bg=BG)
        grid.grid(row=3, column=0, sticky='nsew', padx=(12, 6), pady=6)
        self.canvas = tk.Canvas(grid, bg=BG, highlightthickness=0, yscrollincrement=40, takefocus=1)
        scroll = tk.Scrollbar(grid, orient='vertical', command=self._yview)
        self.canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.canvas.pack(side='left', fill='both', expand=True)
        self.canvas.bind('<Configure>', lambda event: self._layout())
        self.canvas.bind('<Button-1>', self._click)
        self.canvas.bind('<Double-Button-1>', self._double_click)
        for key, step in (('<Left>', (-1, 0)), ('<Right>', (1, 0)), ('<Up>', (0, -1)), ('<Down>', (0, 1))):
            self.canvas.bind(key, lambda event, s=step: self._move(*s))
        self.canvas.bind('<Return>', lambda event: self._open_large())
        self.canvas.bind('<Control-a>', lambda event: self._select_found())
        self.canvas.bind('<Escape>', lambda event: self._clear())

        self._build_panel(frame)

        bar = tk.Frame(frame, bg=BG2)
        bar.grid(row=4, column=0, columnspan=2, sticky='ew')
        self.changes_label = tk.Label(bar, bg=BG2, fg=MUTED, font=('Arial', 11), anchor='w')
        self.changes_label.pack(side='left', padx=12, pady=10)
        self.save_button = tk.Button(bar, text='Сохранить на сайт', command=self.save, bg=GREEN, fg='white', relief='flat',
                                     bd=0, font=('Arial', 12, 'bold'), cursor='hand2', padx=20, pady=8,
                                     activebackground='#16802e', activeforeground='white', disabledforeground='#8fb99a')
        self.save_button.pack(side='right', padx=12, pady=6)
        self.discard_button = self._button(bar, 'Отменить все правки', self._discard)
        self.discard_button.pack(side='right')
        self.changed_button = self._button(bar, 'Показать изменённые', self._toggle_changed)
        self.changed_button.pack(side='right', padx=8)
        self._update_panel()

    def _build_panel(self, frame):
        panel = tk.Frame(frame, bg=PANEL, width=430)
        panel.grid(row=3, column=1, sticky='ns', padx=(6, 12), pady=6)
        panel.grid_propagate(False)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(4, weight=1)
        self.title_label = tk.Label(panel, bg=PANEL, fg=TEXT, font=('Arial', 12, 'bold'), anchor='w')
        self.title_label.grid(row=0, column=0, sticky='ew', padx=12, pady=(10, 0))
        self.hint_label = tk.Label(panel, bg=PANEL, fg=MUTED, font=SMALL, anchor='w', justify='left', wraplength=400)
        self.hint_label.grid(row=1, column=0, sticky='ew', padx=12, pady=(2, 6))
        self.preview = tk.Canvas(panel, bg=PANEL, width=PREVIEW[0], height=PREVIEW[1], highlightthickness=0, cursor='hand2')
        self.preview.grid(row=2, column=0, padx=12)
        self.preview.bind('<Button-1>', lambda event: self._open_large())
        # На невысоком экране важнее весь список категорий: фото и так видно в сетке.
        panel.bind('<Configure>', lambda event: self.preview.grid() if event.height >= 640 else self.preview.grid_remove())
        picks = tk.Frame(panel, bg=PANEL)
        picks.grid(row=3, column=0, sticky='ew', padx=12, pady=6)
        self._button(picks, 'Выбрать все найденные', self._select_found).pack(side='left')
        self.clear_button = self._button(picks, 'Снять выбор', self._clear)
        self.clear_button.pack(side='left', padx=8)
        wrap = tk.Frame(panel, bg=PANEL)
        wrap.grid(row=4, column=0, sticky='nsew', padx=(12, 4))
        self.list_canvas = tk.Canvas(wrap, bg=PANEL, highlightthickness=0, width=390, height=60, yscrollincrement=24)
        scroll = tk.Scrollbar(wrap, orient='vertical', command=self.list_canvas.yview)
        self.list_canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.list_canvas.pack(side='left', fill='both', expand=True)
        self.list_inner = tk.Frame(self.list_canvas, bg=PANEL)
        self.list_canvas.create_window((0, 0), window=self.list_inner, anchor='nw')
        self.list_inner.bind('<Configure>', lambda event: self.list_canvas.configure(scrollregion=self.list_canvas.bbox('all')))
        self.checks = {}             # категория -> (StringVar, Checkbutton)
        actions = tk.Frame(panel, bg=PANEL)
        actions.grid(row=5, column=0, sticky='ew', padx=12, pady=10)
        actions.columnconfigure((0, 1), weight=1, uniform='actions')
        self.remove_button = self._button(actions, 'Убрать с сайта', self._remove_selected, bg='#5a1f18')
        self.remove_button.grid(row=0, column=0, sticky='ew', padx=(0, 4))
        self.reset_button = self._button(actions, 'Вернуть как было', self._reset_selected)
        self.reset_button.grid(row=0, column=1, sticky='ew', padx=(4, 0))

    # ── Загрузка списка ───────────────────────────────────────────────────────
    def opened(self):
        """Вкладку открыли: список загружается сам, без отдельной кнопки."""
        if self.snapshot is None:
            self.refresh()

    def invalidate(self, detail):
        self.snapshot = None
        self.generation += 1
        self._queue = []
        self.status.set(detail)

    def refresh(self):
        if self.owner.busy:
            return
        self.owner.busy = True
        self.invalidate('Загружаю список фото с сайта… Обычно это занимает меньше минуты.')
        self.owner._update_publish_btn()
        threading.Thread(target=self._refresh_worker, daemon=True).start()

    def _refresh_worker(self):
        snapshot, index, error = None, None, None
        try:
            try:
                index = safe.public_index(SITE, time.monotonic() + 20)
            except Exception as exc:
                error = str(exc)
            snapshot = manager.read_catalog(self.root_path, known_hashes=index and index['sha256'])
        except Exception as exc:
            error = str(exc)
        self._post(lambda: self._catalog_loaded(snapshot, index, error))

    def _catalog_loaded(self, snapshot, live_index, error):
        self.owner.busy = False
        self.owner._update_publish_btn()
        self.snapshot = snapshot
        if snapshot is None:
            self.status.set('Не удалось загрузить список: ' + str(error) + '. Проверьте интернет и нажмите «Обновить».')
            self._update_panel()
            return
        self.live_hashes = (live_index or {}).get('sha256', {})
        manifest = snapshot['manifest']
        lost = self.draft.rebase(snapshot)
        self.selected &= set(manifest)
        self._failed.clear()
        counts = {}
        for meta in manifest.values():
            for cat in meta['categories']:
                counts[cat] = counts.get(cat, 0) + 1
        current = self._category_ids.get(self.category.get())
        self._category_ids = {ALL: None}
        for cat in snapshot['categories'] + sorted(set(counts) - set(snapshot['categories'])):
            self._category_ids[f'{self.label(cat)} ({counts.get(cat, 0)})'] = cat
        self.category_box.configure(values=list(self._category_ids))
        self.category.set(next((text for text, cat in self._category_ids.items() if cat == current), ALL))
        self._build_checks()
        # Only exact exhaustive generator parity proves this catalog is live.
        if live_index is not None and live_index == snapshot.get('expected_index'):
            text = 'Список совпадает с сайтом.'
        elif error:
            text = 'Список загружен, но сайт сейчас не ответил на проверку: ' + str(error)
        else:
            text = 'Список загружен, но отличается от сайта: последняя публикация ещё выкладывается. Обновите через пару минут.'
        if lost:
            text += f' Правки {len(lost)} фото сброшены: их категории уже изменили на другом компьютере.'
        self.status.set(text)
        self._filter(keep_position=True)

    def label(self, cat):
        known = (self.snapshot or {}).get('labels', {}).get(cat)
        return known or next((tag for tag, prefix in ALL_PREFIX.items() if prefix == cat), cat)

    def _labels(self, cats):
        """Как на сайте: от короткого названия к длинному."""
        return sorted((self.label(c) for c in cats), key=lambda text: (len(text), text))

    def pending_changed(self, pending):
        """Вызывается окном, когда меняется незавершённая операция."""
        if pending and not pending.get('complete'):
            edit = pending.get('kind') == 'edit'
            self.pending_label.configure(text='Прошлое сохранение категорий не подтвердилось. Повторите его или отмените.' if edit else
                                         'Не завершена публикация новых фото. Откройте вкладку «Новые фото» и нажмите кнопку повтора.')
            for button in (self.pending_cancel, self.pending_retry):
                button.pack_forget()
                if edit:
                    button.pack(side='right', padx=6, pady=4)
            self.pending_bar.grid(row=2, column=0, columnspan=2, sticky='ew', padx=12, pady=4)
        else:
            self.pending_bar.grid_remove()

    # ── Поиск и фильтр ────────────────────────────────────────────────────────
    def _found(self):
        if not self.snapshot:
            return []
        query = self.search.get().strip().casefold()
        cat = self._category_ids.get(self.category.get())
        result = []
        for name, meta in self.snapshot['manifest'].items():
            if self.only_changed and name not in self.draft.items:
                continue
            if cat and cat not in meta['categories']:
                continue
            if query and query not in ' '.join([name, str(meta.get('caption', '')), *(self.label(c) for c in meta['categories'])]).casefold():
                continue
            result.append(name)
        return result[::-1]          # новые фото дописываются в конец — показываем их первыми

    def _search_later(self):
        if self._search_job:
            self.frame.after_cancel(self._search_job)
        self._search_job = self.frame.after(250, self._search_now)

    def _search_now(self):
        self._search_job = None
        self._filter()

    def _filter(self, keep_position=False):
        if not self.snapshot:
            return
        self.names = self._found()
        self.found_label.configure(text=f'Найдено фото: {len(self.names)}')
        if not keep_position:
            self.canvas.yview_moveto(0)
        self._layout()
        self._update_panel()

    def _toggle_changed(self):
        self.only_changed = not self.only_changed
        self._filter()

    # ── Сетка ─────────────────────────────────────────────────────────────────
    def _yview(self, *args):
        self.canvas.yview(*args)
        self._draw()

    def wheel(self, event):
        """Колесо мыши прокручивает то, над чем находится указатель."""
        steps = -1 * (event.delta // 120 or (1 if event.delta > 0 else -1))
        try:
            under = str(self.frame.winfo_containing(event.x_root, event.y_root) or '')
        except KeyError:
            return                   # раскрытый список категорий: Tk прокручивает его сам
        if under.startswith(str(self.list_canvas.master)):
            self.list_canvas.yview_scroll(steps, 'units')
        elif under.startswith(str(self.canvas)):
            self.canvas.yview_scroll(steps * 2, 'units')
            self._draw()

    def _layout(self):
        width = max(self.canvas.winfo_width(), CARD_W)
        self.columns = max(1, (width + GAP) // (CARD_W + GAP))
        rows = (len(self.names) + self.columns - 1) // self.columns
        self.canvas.configure(scrollregion=(0, 0, width, max(rows * (CARD_H + GAP), 1)))
        self.canvas.delete('all')
        self.cards.clear()
        if self.snapshot and not self.names:
            self.canvas.create_text(width // 2, 80, fill=MUTED, font=('Arial', 13), width=width - 40, justify='center',
                                    text='Ничего не найдено. Измените поиск или выберите «Все категории».')
        self._draw()

    def _visible(self, margin=0):
        top = self.canvas.canvasy(0) - margin
        bottom = top + self.canvas.winfo_height() + 2 * margin
        row = CARD_H + GAP
        first = max(0, int(top // row)) * self.columns
        return first, min(len(self.names), (int(max(0, bottom) // row) + 1) * self.columns)

    def _draw(self):
        """Рисуются только видимые карточки, поэтому сотни фото не тормозят."""
        first, last = self._visible(CARD_H)
        wanted = {self.names[i]: i for i in range(first, last)}
        for name in [n for n, i in self.cards.items() if wanted.get(n) != i]:
            self.canvas.delete('card:' + name)
            del self.cards[name]
        for name, index in wanted.items():
            if name not in self.cards:
                self._draw_card(name, index)
        self._request_thumbnails()

    def _position(self, index):
        return (index % self.columns) * (CARD_W + GAP), (index // self.columns) * (CARD_H + GAP)

    def _draw_card(self, name, index):
        canvas, tag = self.canvas, 'card:' + name
        canvas.delete(tag)
        self.cards[name] = index
        x, y = self._position(index)
        chosen, changed, removed = name in self.selected, name in self.draft.items, self.draft.removed(name)
        canvas.create_rectangle(x + 1, y + 1, x + CARD_W - 1, y + CARD_H - 1, fill='#33210f' if chosen else CARD, width=2,
                                outline=ORANGE if chosen else CARD, tags=tag)
        cached = self._cached(name)
        middle = x + CARD_W // 2, y + 6 + THUMB // 2
        if cached:
            canvas.create_image(*middle, image=cached[2], tags=tag)
        else:
            canvas.create_rectangle(x + 6, y + 6, x + 6 + THUMB, y + 6 + THUMB, fill='#2a2a2a', outline='', tags=tag)
            canvas.create_text(*middle, fill='#777', font=SMALL, tags=tag,
                               text='Не загрузилось' if name in self._failed else 'Загрузка…')
        # Кружок в углу: добавить к выбору без Ctrl.
        canvas.create_oval(x + 12, y + 12, x + 34, y + 34, fill=ORANGE if chosen else '#222', outline='white', width=2, tags=tag)
        if chosen:
            canvas.create_line(x + 17, y + 23, x + 21, y + 28, x + 29, y + 18, fill='white', width=3, tags=tag)
        if changed:
            canvas.create_rectangle(x + 6, y + THUMB - 14, x + 6 + THUMB, y + 6 + THUMB, fill=RED if removed else ORANGE, outline='', tags=tag)
            canvas.create_text(middle[0], y + THUMB - 4, fill='white', font=('Arial', 9, 'bold'), tags=tag,
                               text='Будет убрано с сайта' if removed else 'Изменено, не сохранено')
        lines = self._labels(self.draft.categories(self.snapshot, name)) if self.snapshot and not removed else []
        if len(lines) > 3:
            lines = lines[:2] + [f'и ещё {len(lines) - 2}']
        canvas.create_text(x + 8, y + THUMB + 11, anchor='nw', fill=TEXT, font=SMALL, text='\n'.join(lines), tags=tag)

    def _redraw(self, names):
        for name in names:
            if name in self.cards:
                self._draw_card(name, self.cards[name])

    # ── Выбор ─────────────────────────────────────────────────────────────────
    def _hit(self, event):
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        column, row = int(x // (CARD_W + GAP)), int(y // (CARD_H + GAP))
        index = row * self.columns + column
        left, top = column * (CARD_W + GAP), row * (CARD_H + GAP)
        if column >= self.columns or not 0 <= index < len(self.names) or x - left > CARD_W or y - top > CARD_H:
            return None, False
        return index, x - left < 40 and y - top < 40

    def _click(self, event):
        self.canvas.focus_set()
        index, circle = self._hit(event)
        if index is None or self.owner.busy or not self.snapshot:
            return
        name = self.names[index]
        if event.state & 0x1 and self.anchor in self.names:      # Shift
            start = self.names.index(self.anchor)
            chosen = set(self.names[min(start, index):max(start, index) + 1])
            self._select(self.selected | chosen)
            return
        self.anchor = name
        if circle or event.state & 0x4:                          # кружок или Ctrl
            self._select(self.selected ^ {name})
        else:
            self._select({name})

    def _double_click(self, event):
        index, circle = self._hit(event)
        if circle:
            self._click(event)       # два быстрых нажатия на кружок — это два нажатия, а не просмотр
        elif index is not None and self.snapshot:
            self.anchor = self.names[index]
            self._open_large()

    def _move(self, dx, dy):
        if self.owner.busy or not self.names:
            return 'break'
        at = self.names.index(self.anchor) if self.anchor in self.names else -1
        index = 0 if at < 0 else min(len(self.names) - 1, max(0, at + dx + dy * self.columns))
        self.anchor = self.names[index]
        self._select({self.anchor})
        row, height = CARD_H + GAP, self.canvas.winfo_height()
        y, top = (index // self.columns) * row, self.canvas.canvasy(0)
        total = max(1, ((len(self.names) + self.columns - 1) // self.columns) * row)
        if y < top:
            self.canvas.yview_moveto(y / total)
        elif y + CARD_H > top + height:
            self.canvas.yview_moveto((y + CARD_H - height + GAP) / total)
        self._draw()
        return 'break'

    def _select(self, names):
        names = set(names)
        changed = names ^ self.selected
        self.selected = names
        self._redraw(changed)
        self._update_panel()

    def _select_found(self):
        if not self.owner.busy and self.snapshot:
            self._select(self.selected | set(self.names))
        return 'break'

    def _clear(self):
        if not self.owner.busy:
            self._select(set())
        return 'break'

    # ── Правая панель ─────────────────────────────────────────────────────────
    def _build_checks(self):
        for child in self.list_inner.winfo_children():
            child.destroy()
        self.checks = {}
        cats = self.snapshot['categories']
        half = (len(cats) + 1) // 2
        for index, cat in enumerate(cats):
            value = tk.StringVar(master=self.frame, value='0')
            check = tk.Checkbutton(self.list_inner, text=self.label(cat), variable=value, onvalue='1', offvalue='0', tristatevalue='some',
                                   command=lambda c=cat: self._toggle(c), bg=PANEL, fg='#ccc', selectcolor='#2a2a2a', activebackground=PANEL,
                                   activeforeground='white', disabledforeground='#555', font=SMALL, anchor='w', cursor='hand2',
                                   wraplength=165, justify='left', highlightthickness=1, highlightbackground=PANEL, highlightcolor=ORANGE)
            check.grid(row=index % half, column=index // half, sticky='w')
            self.checks[cat] = (value, check)

    def _update_panel(self):
        ready = bool(self.snapshot) and not self.owner.busy
        names = [n for n in self.selected if self.snapshot and n in self.snapshot['manifest']]
        total = len(names)
        if not total:
            self.title_label.configure(text='Фото не выбрано')
            self.hint_label.configure(text='Нажмите на фото, чтобы изменить его категории. Чтобы выбрать несколько — нажимайте на кружок в углу фото.')
        elif total == 1:
            self.title_label.configure(text='Категории фото')
            self.hint_label.configure(text=names[0] + '. Двойное нажатие на фото — посмотреть крупно.')
        else:
            self.title_label.configure(text=f'Выбрано фото: {total}')
            self.hint_label.configure(text='Галочка добавит или уберёт категорию у всех выбранных. Остальные их категории не изменятся.')
        for cat, (value, check) in self.checks.items():
            having = sum(cat in self.draft.categories(self.snapshot, n) for n in names) if self.snapshot else 0
            value.set('1' if total and having == total else 'some' if having else '0')
            partial = 0 < having < total
            check.configure(state='normal' if ready and total else 'disabled', fg=ORANGE if having else '#ccc',
                            text=self.label(cat) + (f' ({having} из {total})' if partial else ''))
        edited = [n for n in names if n in self.draft.items]
        self.remove_button.configure(state='normal' if ready and any(not self.draft.removed(n) for n in names) else 'disabled')
        self.reset_button.configure(state='normal' if ready and edited else 'disabled')
        self.clear_button.configure(state='normal' if ready and total else 'disabled')
        count = len(self.draft)
        removed = sum(self.draft.removed(n) for n in self.draft.items)
        self.changes_label.configure(fg=ORANGE if count else MUTED, text='Несохранённых правок нет' if not count else
                                     f'Изменено фото: {count}' + (f', из них убрать с сайта: {removed}' if removed else '') + '. На сайте пока всё по-старому.')
        state = 'normal' if ready and count else 'disabled'
        self.save_button.configure(state=state, text=f'Сохранить на сайт ({count})' if count else 'Сохранить на сайт')
        self.discard_button.configure(state=state)
        self.changed_button.configure(state='normal' if ready and (count or self.only_changed) else 'disabled',
                                      text='Показать все' if self.only_changed else 'Показать изменённые')
        self._show_preview()

    def _preview_name(self):
        return self.anchor if self.anchor in self.selected else next(iter(sorted(self.selected)), None)

    def _show_preview(self):
        name = self._preview_name()
        self.preview.delete('all')
        cached = self._cached(name) if name else None
        if cached:
            with Image.open(io.BytesIO(cached[1])) as image:
                image.thumbnail(PREVIEW, Image.Resampling.LANCZOS)
                self._preview_photo = ImageTk.PhotoImage(image, master=self.frame)
            self.preview.create_image(PREVIEW[0] // 2, PREVIEW[1] // 2, image=self._preview_photo)

    def _toggle(self, cat):
        if self.owner.busy or not self.snapshot or not self.selected:
            return
        on = self.checks[cat][0].get() == '1'
        blocked = self.draft.toggle(self.snapshot, sorted(self.selected), cat, on)
        if blocked:
            messagebox.showinfo('Нужна хотя бы одна категория',
                                f'«{self.label(cat)}» — единственная категория у {len(blocked)} из выбранных фото.\n\n'
                                'Сначала отметьте другую категорию. Если фото больше не нужно на сайте, нажмите «Убрать с сайта».')
        self._edited()

    def _edited(self):
        if self.only_changed and not self.draft:
            self.only_changed = False
            self._filter()
        else:
            self._redraw(list(self.cards))
            self._update_panel()

    def _remove_selected(self):
        if not self.owner.busy and self.snapshot:
            self.draft.remove(self.snapshot, sorted(self.selected))
            self._edited()

    def _reset_selected(self):
        if not self.owner.busy:
            self.draft.reset(list(self.selected))
            self._edited()

    def _discard(self):
        if not self.owner.busy and self.draft and messagebox.askyesno('Отменить все правки', f'Отменить несохранённые правки ({len(self.draft)} фото)?'):
            self.draft.reset(list(self.draft.items))
            self._edited()

    # ── Сохранение ────────────────────────────────────────────────────────────
    def save(self):
        if self.owner.busy or not self.snapshot or not self.draft:
            return
        try:
            self.owner._submit_operation(self.draft.operation(self.snapshot))
        except (ValueError, KeyError, RuntimeError) as error:
            messagebox.showerror('Не получилось подготовить изменения', str(error))

    def operation_finished(self, operation):
        """Сайт подтвердил изменения: убрать их из черновика и показать свежий список."""
        for name, change in operation['changes'].items():
            item = self.draft.items.get(name)
            if item and item['cats'] == (change['after'] or {}).get('categories', []):
                self.draft.reset([name])
        self.only_changed = self.only_changed and bool(self.draft)
        self.refresh()

    def _history_dialog(self):
        if self.owner.busy or not self.snapshot:
            return
        dialog = tk.Toplevel(self.frame)
        dialog.title('История изменений')
        dialog.geometry('980x560')
        dialog.configure(bg=BG)
        dialog.transient(self.frame.winfo_toplevel())
        dialog.grab_set()
        actions = list(reversed(self.snapshot['history']['actions']))
        tk.Label(dialog, bg=BG, fg=TEXT, font=('Arial', 11), justify='left', wraplength=940,
                 text='Выберите изменение, которое нужно отменить. Вернутся категории только этих фото, остальные не изменятся.' if actions else
                 'Пока ничего не меняли. Здесь появятся сохранённые изменения, и любое можно будет отменить.').pack(anchor='w', padx=14, pady=12)
        body = tk.Frame(dialog, bg=BG)
        body.pack(fill='both', expand=True, padx=14)
        tree = ttk.Treeview(body, columns=('when', 'what', 'files'), show='headings', selectmode='browse')
        for column, title, width in (('when', 'Когда', 150), ('what', 'Что сделали', 330), ('files', 'Фото', 450)):
            tree.heading(column, text=title)
            tree.column(column, width=width, stretch=column == 'files')
        scroll = tk.Scrollbar(body, command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        tree.pack(side='left', fill='both', expand=True)
        for action in actions:
            tree.insert('', 'end', iid=action['id'], values=self._describe(action))

        def restore():
            chosen = tree.selection()
            if chosen:
                dialog.destroy()
                self._restore_action(chosen[0])
        buttons = tk.Frame(dialog, bg=BG)
        buttons.pack(fill='x', padx=14, pady=12)
        self._button(buttons, 'Закрыть', dialog.destroy).pack(side='right')
        undo = self._button(buttons, 'Отменить это изменение…', restore, bg=ORANGE, state='disabled')
        undo.pack(side='right', padx=8)
        tree.bind('<<TreeviewSelect>>', lambda event: undo.configure(state='normal' if tree.selection() else 'disabled'))
        dialog.bind('<Escape>', lambda event: dialog.destroy())

    def _describe(self, action):
        import datetime
        try:
            when = datetime.datetime.fromisoformat(action['at']).astimezone().strftime('%d.%m.%Y %H:%M')
        except (KeyError, ValueError):
            when = '—'
        changes = action['changes']
        removed = sum(c['after'] is None for c in changes.values())
        returned = sum(c['before'] is None for c in changes.values())
        parts = [f'{text}: {n}' for text, n in (('Убрано с сайта', removed), ('Возвращено', returned),
                                                 ('Изменены категории', len(changes) - removed - returned)) if n]
        details = []
        for name, change in changes.items():
            before, after = ({*(side or {}).get('categories', [])} for side in (change['before'], change['after']))
            details.append(name + ': ' + ', '.join(['+ ' + t for t in self._labels(after - before)] + ['− ' + t for t in self._labels(before - after)]))
        return when, ('Отмена. ' if action.get('undo_of') else '') + ', '.join(parts), '; '.join(details)

    def _restore_action(self, action_id):
        if self.owner.busy or not self.snapshot:
            return
        try:
            operation = manager.prepare_undo(self.snapshot, action_id)
        except (ValueError, KeyError, RuntimeError):
            messagebox.showerror('Отменить нельзя', 'Эти фото меняли ещё раз позже. Сначала отмените более новое изменение тех же фото.')
            return
        self.owner._submit_operation(operation)

    # ── Крупный просмотр ──────────────────────────────────────────────────────
    def _open_large(self):
        name = self._preview_name() if self.anchor not in self.names else self.anchor
        if not name or not self.snapshot:
            return 'break'
        sha = self.snapshot['hashes'].get(name)
        window = tk.Toplevel(self.frame)
        window.title(name)
        window.configure(bg='black')
        window.geometry(f'{min(1100, self.frame.winfo_screenwidth() - 80)}x{min(820, self.frame.winfo_screenheight() - 120)}')
        window.transient(self.frame.winfo_toplevel())
        label = tk.Label(window, bg='black', fg=MUTED, text='Загрузка…', font=('Arial', 13))
        label.pack(fill='both', expand=True)
        for key in ('<Escape>', '<Button-1>', '<Return>'):
            window.bind(key, lambda event: window.destroy())
        window.focus_set()

        def show(body):
            if not window.winfo_exists():
                return
            if body is None:
                label.configure(text='Не удалось загрузить фото с сайта.')
                return
            with Image.open(io.BytesIO(body)) as image:
                image = ImageOps.exif_transpose(image)
                image.thumbnail((max(200, window.winfo_width()), max(200, window.winfo_height())), Image.Resampling.LANCZOS)
                label.photo = ImageTk.PhotoImage(image, master=window)
            label.configure(image=label.photo, text='')

        def work():
            try:
                body = self._download(name, sha)
            except Exception:
                body = None
            self._post(lambda: show(body))
        threading.Thread(target=work, daemon=True).start()
        return 'break'

    # ── Миниатюры ─────────────────────────────────────────────────────────────
    @property
    def _thumbnail_running(self):
        return self._workers > 0

    def _cached(self, name):
        cached = self.thumbnails.get(name)
        if cached and self.snapshot and cached[0] != self.snapshot['hashes'].get(name):
            return None
        return cached

    def _request_thumbnails(self):
        if not self.snapshot:
            return
        first, last = self._visible()
        near = self._visible(CARD_H * 2)
        order = list(range(first, last)) + [i for i in range(*near) if not first <= i < last]
        wanted = []
        for name in (self.names[i] for i in order):
            if self._cached(name):
                self.thumbnails.move_to_end(name)
            elif name not in self._failed:
                wanted.append((name, self.snapshot['hashes'][name]))
        with self._lock:
            self._queue = wanted     # то, что уже прокрутили, не грузим
            start = min(WORKERS, len(wanted)) - self._workers
            self._workers += max(0, start)
        for _ in range(max(0, start)):
            threading.Thread(target=self._thumbnail_worker, daemon=True).start()

    def _post(self, callback):
        try:
            self.owner.root.after(0, callback)
        except (RuntimeError, tk.TclError):
            # Window already closed; any owned HTTP subprocess has already ended.
            pass

    def _download(self, name, sha):
        body = safe.http_bytes(SITE + '/images/portfolio/' + quote(safe.safe_name(name)), time.monotonic() + 15, 8 * 1024 * 1024)
        if hashlib.sha256(body).hexdigest() != sha:
            raise RuntimeError('Live image differs from main')  # Never show unrelated live bytes as this photo.
        return body

    def _small(self, name, sha):
        """Уменьшенная копия с сайта (в ~10 раз легче), если на сайте точно это же фото; иначе оригинал."""
        if self.live_hashes.get(name) == sha:
            try:
                return safe.http_bytes(SITE + '/_next/image?url=' + quote('/images/portfolio/' + safe.safe_name(name), safe='') + '&w=640&q=75',
                                       time.monotonic() + 15, 4 * 1024 * 1024)
            except Exception:
                pass
        return self._download(name, sha)

    def _stored_thumbnail(self, name, sha):
        """Миниатюра с диска, иначе с сайта; второй запуск открывает сетку сразу."""
        path = self.cache_dir / (sha + '.jpg')
        try:
            data = path.read_bytes()
            with Image.open(io.BytesIO(data)) as image:
                image.load()
            return data
        except OSError:
            pass
        with Image.open(io.BytesIO(self._small(name, sha))) as image:
            image = ImageOps.exif_transpose(image)
            image.thumbnail((STORED, STORED), Image.Resampling.LANCZOS)
            flat = Image.new('RGB', image.size, 'white')
            rgba = image.convert('RGBA')
            flat.paste(rgba, mask=rgba.getchannel('A'))
        stream = io.BytesIO()
        flat.save(stream, format='JPEG', quality=85)
        data = stream.getvalue()
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            fd, temporary = tempfile.mkstemp(dir=self.cache_dir)
            with os.fdopen(fd, 'wb') as out:
                out.write(data)
            os.replace(temporary, path)
        except OSError:
            pass                     # Кеш необязателен.
        return data

    def _thumbnail_worker(self):
        while True:
            with self._lock:
                if not self._queue:
                    self._workers -= 1
                    return
                name, sha = self._queue.pop(0)
                generation = self.generation
            try:
                data = self._stored_thumbnail(name, sha)
            except Exception:
                data = None          # Thumbnail failure never mutates data or proves publication.
            self._post(lambda n=name, s=sha, d=data, g=generation: self._receive_thumbnail(n, s, d, g))

    def _receive_thumbnail(self, name, sha, data, generation):
        if generation != self.generation or not self.snapshot or self.snapshot['hashes'].get(name) != sha:
            return
        if data is None:
            self._failed.add(name)
        else:
            with Image.open(io.BytesIO(data)) as image:
                photo = ImageTk.PhotoImage(ImageOps.fit(image, (THUMB, THUMB), Image.Resampling.LANCZOS), master=self.frame)
            self.thumbnails[name] = (sha, data, photo)
            self.thumbnails.move_to_end(name)
            for old in list(self.thumbnails):
                if len(self.thumbnails) <= self.MEMORY:
                    break
                if old not in self.cards:
                    del self.thumbnails[old]
        self._redraw([name])
        if name == self._preview_name():
            self._show_preview()
