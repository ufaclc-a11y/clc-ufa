"""Optional real Tk/Pillow smoke. Run under DISPLAY/Xvfb; never contacts production."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@unittest.skipUnless(os.environ.get('DISPLAY') and importlib.util.find_spec('tkinter') and importlib.util.find_spec('PIL'), 'requires real Tk/Pillow and DISPLAY')
class RealTkTests(unittest.TestCase):
    def assert_inside(self, widget, boundary):
        self.assertTrue(widget.winfo_ismapped(), str(widget))
        self.assertGreater(widget.winfo_width(), 1, str(widget))
        self.assertGreater(widget.winfo_height(), 1, str(widget))
        self.assertGreaterEqual(widget.winfo_rootx(), boundary.winfo_rootx(), str(widget))
        self.assertGreaterEqual(widget.winfo_rooty(), boundary.winfo_rooty(), str(widget))
        self.assertLessEqual(widget.winfo_rootx() + widget.winfo_width(), boundary.winfo_rootx() + boundary.winfo_width(), str(widget))
        self.assertLessEqual(widget.winfo_rooty() + widget.winfo_height(), boundary.winfo_rooty() + boundary.winfo_height(), str(widget))

    def test_all_primary_actions_fit_both_tabs_at_default_and_minimum_size(self):
        import tkinter as tk
        import publish_photos as app
        def walk(widget):
            for child in widget.winfo_children():
                yield child
                yield from walk(child)
        with tempfile.TemporaryDirectory() as directory:
            new = Path(directory) / 'NewPhoto'
            new.mkdir()
            app.Image.new('RGB', (480, 640), '#886644').save(new / 'portrait-layout-fixture.jpg')
            with patch.multiple(app, ROOT=directory, NEWDIR=str(new), ASSIGN_FILE=str(new / '.assignments.json'), TAGS_FILE=str(Path(directory) / 'photo_tags.json')):
                root = tk.Tk()
                try:
                    ui = app.PublishApp(root)
                    ui.site_tab.opened = lambda: None  # no network
                    for size in ('1480x900', '1100x720'):
                        root.geometry(size + '+0+0')
                        for page in (0, 1):
                            ui.notebook.select(page)
                            # Long loaded-state summaries must not steal action space.
                            ui.site_tab.selected = {'photo-' + str(i) + '-long-name.jpg' for i in range(65)}
                            ui.site_tab._update_panel()
                            root.update()
                            active = root.nametowidget(ui.notebook.select())
                            controls = [w for w in walk(active) if w.winfo_class() in ('Button', 'TButton', 'TCombobox', 'TEntry') and not str(w).startswith(str(ui.cat_inner) + '.')]
                            controls += [ui.lbl_status]
                            if page == 1:
                                controls += [ui.site_tab.title_label, ui.site_tab.canvas, ui.site_tab.list_canvas, ui.site_tab.save_button]
                                controls = [c for c in controls if c not in (ui.site_tab.pending_cancel, ui.site_tab.pending_retry)]
                            else:
                                controls += [ui.cat_canvas, ui.btn_publish, ui.log]
                            for control in controls:
                                with self.subTest(size=size, page=page, control=str(control)):
                                    parent = control.master
                                    while parent is not None:
                                        self.assert_inside(control, parent)
                                        parent = parent.master
                            if page == 0:
                                for control in walk(ui.cat_inner):
                                    if control.winfo_class() not in ('Button', 'Checkbutton'):
                                        continue
                                    offset = control.winfo_rooty() - ui.cat_inner.winfo_rooty()
                                    ui.cat_canvas.yview_moveto(max(0, offset - 8) / ui.cat_inner.winfo_height())
                                    root.update()
                                    with self.subTest(size=size, category=str(control)):
                                        self.assert_inside(control, ui.cat_canvas)
                                        self.assert_inside(control, root)
                                ui.cat_canvas.yview_moveto(0)
                finally:
                    root.destroy()

    def test_confirmation_scrolls_all_65_details_and_defaults_to_cancel(self):
        import tkinter as tk
        import publish_photos as app
        root = tk.Tk()
        try:
            ui = app.PublishApp.__new__(app.PublishApp)
            ui.root = root
            details = '\n\n'.join('p-' + str(i) + '.jpg: a,b → убрать; URL может остаться' for i in range(65))
            observed = {}
            def inspect():
                def walk(widget):
                    for child in widget.winfo_children():
                        yield child
                        yield from walk(child)
                widgets = list(walk(root))
                texts = [w for w in widgets if isinstance(w, tk.Text)]
                if texts:
                    observed['text'] = texts[0].get('1.0', 'end')
                    observed['scroll'] = texts[0].cget('yscrollcommand')
                    warnings = [w for w in widgets if w.winfo_class() == 'TLabel' and 'прям' in str(w.cget('text')).lower() and 'физическ' in str(w.cget('text')).lower()]
                    observed['persistent_warning'] = bool(warnings) and all(w.winfo_ismapped() and w.winfo_rooty() + w.winfo_height() <= texts[0].winfo_rooty() for w in warnings)
                    observed['warning_text'] = ' '.join(str(w.cget('text')) for w in warnings)
                    observed['focus'] = str(root.focus_get())
                buttons = [w for w in widgets if w.winfo_class() in ('TButton', 'Button')]
                cancel = next((w for w in buttons if str(w.cget('text')) == 'Отмена'), None)
                if cancel:
                    cancel.invoke()
                else:
                    for w in root.winfo_children():
                        if isinstance(w, tk.Toplevel):
                            w.destroy()
            root.after(40, inspect)
            approved = ui._confirm_changes(details)
            self.assertFalse(approved)
            self.assertIn('p-64.jpg', observed['text'])
            self.assertIn('p-0.jpg', observed['text'])
            self.assertTrue(observed['scroll'])
            self.assertTrue(observed['persistent_warning'], 'asset/direct-URL warning must remain above scrolling details')
            self.assertIn('URL', observed['warning_text'])
            for i in range(65):
                self.assertIn('p-' + str(i) + '.jpg:', observed['text'])
        finally:
            root.destroy()

    def pump(self, root, until, seconds=20):
        import time
        deadline = time.monotonic() + seconds
        def tick():
            if until() or time.monotonic() >= deadline:
                root.quit()
            else:
                root.after(10, tick)
        root.after(1, tick)
        root.mainloop()
        self.assertTrue(until(), 'timed out')

    def gallery(self, root, directory, count):
        import hashlib
        import io
        import types
        import portfolio_manager as manager
        import portfolio_manager_ui as gallery
        from PIL import Image
        stream = io.BytesIO()
        Image.new('RGB', (200, 100), '#ff6b00').save(stream, format='PNG')
        data = stream.getvalue()
        owner = types.SimpleNamespace(root=root, busy=False, _update_publish_btn=lambda: None, cancel_pending_operation=lambda: None,
                                      operations=[])
        owner._submit_operation = owner.operations.append
        import tkinter as tk
        frame = tk.Frame(root)
        frame.pack(fill='both', expand=True)
        root.geometry('1280x700+0+0')
        tab = gallery.PortfolioTab(owner, frame, 'unused')
        tab.cache_dir = Path(directory) / 'cache'
        root.update()
        names = [f'p-{i}.png' for i in range(count)]
        snap = {'sha': 'a'*40, 'categories': ['a', 'b'], 'labels': {'a': 'Часы', 'b': 'Рамки для фото'},
                'manifest': {n: {'categories': ['a', 'b'] if i % 2 else ['a'], 'order': {'a': i, 'b': i}} for i, n in enumerate(names)},
                'hashes': {n: hashlib.sha256(data).hexdigest() for n in names}, 'history': manager.empty_history(), 'remote': 'fixture'}
        return gallery, tab, snap, data

    def click(self, tab, name, circle=False, state=0):
        x, y = tab._position(tab.names.index(name))
        y -= tab.canvas.canvasy(0)
        import types
        tab._click(types.SimpleNamespace(x=x + (20 if circle else 90), y=y + (20 if circle else 90), state=state))

    def test_gallery_draws_and_downloads_only_what_is_visible_then_uses_disk_cache(self):
        import tkinter as tk
        with tempfile.TemporaryDirectory() as directory:
            root = tk.Tk()
            try:
                gallery, tab, snap, data = self.gallery(root, directory, 600)
                requests = []
                with patch.object(gallery.safe, 'http_bytes', side_effect=lambda url, *a: requests.append(url) or data):
                    tab._catalog_loaded(snap, None, None)
                    self.assertIn('отличается', tab.status.get())
                    self.assertEqual(tab.names[0], 'p-599.png', 'newest first')
                    self.pump(root, lambda: not tab._thumbnail_running)
                    self.assertLess(len(tab.cards), 60)
                    self.assertLess(len(requests), 60)
                    self.pump(root, lambda: all(tab._cached(n) for n in tab.names[:8]))
                    tab.thumbnails.clear()
                    requests.clear()
                    tab._layout()
                    self.pump(root, lambda: all(tab._cached(n) for n in tab.names[:8]))
                    self.assertEqual(requests, [], 'second opening must come from the disk cache')
                    tab._yview('moveto', 1.0)
                    self.assertIn('p-0.png', tab.cards)
                    self.assertNotIn('p-599.png', tab.cards)
                    self.pump(root, lambda: not tab._thumbnail_running)
            finally:
                root.destroy()

    def test_gallery_wrong_live_bytes_are_never_shown(self):
        import tkinter as tk
        with tempfile.TemporaryDirectory() as directory:
            root = tk.Tk()
            try:
                gallery, tab, snap, data = self.gallery(root, directory, 2)
                snap['hashes'] = {n: '0' * 64 for n in snap['hashes']}
                with patch.object(gallery.safe, 'http_bytes', return_value=data):
                    tab._catalog_loaded(snap, None, None)
                    self.pump(root, lambda: len(tab._failed) == 2)
                self.assertFalse(tab.thumbnails)
            finally:
                root.destroy()

    def test_gallery_select_search_group_edit_and_save(self):
        import tkinter as tk
        with tempfile.TemporaryDirectory() as directory:
            root = tk.Tk()
            try:
                gallery, tab, snap, data = self.gallery(root, directory, 6)
                with patch.object(tab, '_request_thumbnails'), patch.object(gallery.messagebox, 'showinfo') as info:
                    tab._catalog_loaded(snap, None, None)
                    self.assertIn('Часы (6)', tab.category_box['values'])
                    self.click(tab, 'p-4.png')
                    self.click(tab, 'p-2.png')
                    self.assertEqual(tab.selected, {'p-2.png'}, 'plain click selects one')
                    self.click(tab, 'p-1.png', circle=True)
                    self.click(tab, 'p-5.png', state=0x4)
                    self.assertEqual(tab.selected, {'p-1.png', 'p-2.png', 'p-5.png'})
                    self.click(tab, 'p-3.png', state=0x1)
                    self.assertEqual(tab.selected, {'p-1.png', 'p-2.png', 'p-3.png', 'p-4.png', 'p-5.png'})
                    tab._select({'p-1.png', 'p-2.png'})
                    value, check = tab.checks['b']
                    self.assertEqual(value.get(), 'some')
                    self.assertIn('1 из 2', check['text'])
                    tab.checks['a'][1].invoke()          # единственная категория p-2
                    info.assert_called_once()
                    self.assertFalse(tab.draft)
                    self.assertEqual(tab.checks['a'][0].get(), '1', 'blocked checkbox must show the truth again')
                    check.invoke()
                    self.assertEqual(value.get(), '1')
                    self.assertEqual(list(tab.draft.items), ['p-2.png'], 'photo already having the category is not edited')
                    self.click(tab, 'p-0.png')
                    tab.remove_button.invoke()
                    self.assertIn('(2)', tab.save_button['text'])
                    tab._toggle_changed()
                    self.assertEqual(tab.names, ['p-2.png', 'p-0.png'])
                    tab._toggle_changed()
                    tab.search.set('рамки')
                    tab._search_now()
                    self.assertEqual(tab.names, ['p-5.png', 'p-3.png', 'p-1.png'], 'search by Russian category')
                    tab.save_button.invoke()
                changes = tab.owner.operations[0]['changes']
                self.assertEqual(changes['p-2.png']['after']['categories'], ['a', 'b'])
                self.assertIsNone(changes['p-0.png']['after'])
                self.assertEqual(len(changes), 2)
                self.assertTrue(tab.draft, 'edits stay until the site confirms them')
                tab.owner.busy = True
                tab._update_panel()
                self.assertEqual(str(tab.save_button['state']), 'disabled')
                self.assertEqual(str(tab.remove_button['state']), 'disabled')
            finally:
                root.destroy()

    def test_whole_window_edit_reaches_git_failure_is_retryable_and_history_undoes_it(self):
        import tkinter as tk
        import publish_photos as app
        import portfolio_manager_ui as gallery
        import safe_photo_publisher as core
        from test_safe_publisher import GitTests
        fixture = GitTests('test_every_checkbox_is_publishable')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        other = Path(fixture.temp.name) / 'more'
        fixture.git(fixture.repo, 'clone', '--branch', 'main', str(fixture.remote), str(other))
        for key, value in (('user.name', 'T'), ('user.email', 't@example.invalid')):
            fixture.git(other, 'config', key, value)
        (other / 'data/portfolio.ts').write_text("const CATEGORY_META: { id: string; label: string }[] = [{ id: 'a', label: 'Часы' }, { id: 'b', label: 'Вывески' }]")
        import subprocess
        subprocess.run(['node', 'scripts/gen-portfolio.mjs'], cwd=other, check=True, capture_output=True)
        fixture.git(other, 'add', 'data')
        fixture.git(other, 'commit', '-m', 'two categories')
        fixture.git(other, 'push', 'origin', 'main')
        new = Path(fixture.temp.name) / 'edits'
        new.mkdir()
        manifest = lambda: json.loads(fixture.git(fixture.remote, 'show', 'main:data/portfolio-tags.json'))
        original = manifest()
        # The browser-visible index is whatever main generates: the deploy itself is outside this test.
        def live(*args):
            import portfolio_manager as manager
            return manager.read_catalog(fixture.repo)['expected_index']
        with patch.multiple(app, ROOT=str(fixture.repo), NEWDIR=str(new), ASSIGN_FILE=str(new / '.assignments.json'), TAGS_FILE=str(new / 'tags.json')), \
             patch.object(gallery, 'thumbnail_cache_dir', return_value=new / 'cache'), \
             patch.object(core, 'public_index', side_effect=live), patch.object(core, 'http_bytes', side_effect=OSError('offline')), \
             patch.object(core, 'wait_for_deploy', return_value={'id': 7}) as deploy, patch.object(core, 'verify_live'), \
             patch.object(app, 'messagebox') as box, patch.object(app.PublishApp, '_confirm_changes', return_value=True):
            root = tk.Tk()
            try:
                ui = app.PublishApp(root)
                tab = ui.site_tab
                ui.notebook.select(1)
                self.pump(root, lambda: tab.snapshot and not ui.busy)
                self.assertIn('совпадает', tab.status.get(), 'the tab must load by itself')
                self.assertFalse(tab.pending_bar.winfo_ismapped())
                self.click(tab, 'old.jpg')
                tab.checks['b'][1].invoke()
                deploy.side_effect = RuntimeError('deploy timeout')
                tab.save_button.invoke()
                self.pump(root, lambda: box.showerror.called)
                self.pump(root, tab.pending_bar.winfo_ismapped)
                self.assertTrue(tab.draft)
                deploy.side_effect = None
                tab.pending_retry.invoke()
                self.pump(root, lambda: box.showinfo.called and tab.snapshot and not ui.busy)
                self.assertEqual(manifest()['old.jpg']['categories'], ['a', 'b'])
                self.assertFalse(tab.draft)
                self.assertFalse(tab.pending_bar.winfo_ismapped())
                actions = tab.snapshot['history']['actions']
                self.assertEqual(len(actions), 1, 'retry must not duplicate the change')
                when, what, files = tab._describe(actions[0])
                self.assertRegex(when, r'\d\d\.\d\d\.\d{4}')
                self.assertEqual((what, files), ('Изменены категории: 1', 'old.jpg: + Вывески'))
                box.reset_mock()
                tab._restore_action(actions[0]['id'])
                self.pump(root, lambda: box.showinfo.called and tab.snapshot and not ui.busy)
                self.assertEqual(manifest(), original)
                # Unsaved edits are not lost silently, and Escape here never closes the program.
                self.click(tab, 'old.jpg')
                tab.remove_button.invoke()
                box.askyesno.return_value = False
                ui._close()
                self.assertTrue(root.winfo_exists())
                self.assertTrue(tab.draft)
                root.event_generate('<Escape>')
                root.update()
                self.assertTrue(root.winfo_exists())
            finally:
                root.destroy()


if __name__ == '__main__':
    unittest.main()
