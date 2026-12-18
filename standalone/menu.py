"""Controller-friendly pause menu. Each entry is a label and an optional value."""

from standalone.storage import ORIGINAL, VOLUMES


def size_label(size):
    return 'Original' if size == ORIGINAL else f'{size[0]} × {size[1]}'


class Menu:
    def __init__(self, storage, modes):
        self.storage = storage
        # The renderer uses vertical lines for density. SDL often returns
        # desktop modes in descending order.
        self.modes = [ORIGINAL] + sorted(set(modes) - {ORIGINAL}, key=lambda m: (m[1], m[0]))
        if storage.resolution not in self.modes:
            storage.resolution = ORIGINAL
        self.page = None
        self.index = 0

    def open(self, page, index=0):
        self.page = page
        self.index = index
        if page == 'Select':
            self.names = self.storage.names()
            if self.storage.active in self.names:
                self.index = self.names.index(self.storage.active)

    def rows(self):
        if self.page == 'Options':
            return [('Graphics', '>'), ('Volume', ''), ('My Save', '>'),
                    ('RESET', ''), ('EXIT', '')]
        if self.page == 'Graphics':
            s = self.storage
            return [('Resolution', size_label(s.resolution)),
                    ('Widescreen', 'ON' if s.widescreen else 'OFF'),
                    ('Fullscreen', 'ON' if s.fullscreen else 'OFF'),
                    ('Dynamic resolution', 'ON' if s.dynamic else 'OFF')]
        if self.page == 'My Save':
            return [('New', '>'), ('Select', '>')]
        if self.page == 'EXIT':
            return [('Cancel', ''), ('Exit game', '')]
        if self.page == 'Switch':
            return [('Cancel', ''), ('Restart and switch', '')]
        if self.page == 'RESET':
            return [('Cancel', ''), ('Reset game', '')]
        if self.page == 'New':
            return [('Cancel', ''), ('Restart and create save', '')]
        if self.page == 'Select':
            return [(n, 'Active' if n == self.storage.active else '') for n in self.names]

    def press(self, button):
        if button == 'menu':
            self.open(None if self.page else 'Options')
            return
        if not self.page:
            return
        if button == 'back':
            if self.page == 'Switch':
                self.open('Select')
                if self.pending_save in self.names:
                    self.index = self.names.index(self.pending_save)
                return
            parent = {'Options': (None,), 'Graphics': ('Options',),
                      'My Save': ('Options', 2), 'New': ('My Save',),
                      'Select': ('My Save', 1), 'RESET': ('Options', 3),
                      'EXIT': ('Options', 4)}
            self.open(*parent[self.page])
            return
        rows = self.rows()
        if not rows:
            return
        if button in ('up', 'down'):
            self.index = (self.index + (1 if button == 'down' else -1)) % len(rows)
        elif self.page == 'Options' and rows[self.index][0] == 'Volume':
            if button in ('left', 'right'):
                i = VOLUMES.index(self.storage.volume) + (-1 if button == 'left' else 1)
                if 0 <= i < len(VOLUMES):
                    self.storage.volume = VOLUMES[i]
                    return 'volume'
        elif self.page == 'Graphics' and button in ('accept', 'left', 'right'):
            s = self.storage
            if self.index == 0:
                if button == 'accept':
                    return
                i = self.modes.index(s.resolution) + (-1 if button == 'left' else 1)
                if not 0 <= i < len(self.modes):
                    return
                s.resolution = self.modes[i]
            elif self.index == 1:
                s.widescreen = not s.widescreen
            elif self.index == 2:
                s.fullscreen = not s.fullscreen
            else:
                s.dynamic = not s.dynamic
            return 'display'
        elif button == 'accept':
            if self.page in ('Options', 'My Save'):
                self.open(rows[self.index][0])
            elif self.page in ('New', 'RESET', 'EXIT', 'Switch'):
                if self.index:
                    return 'quit' if self.page == 'EXIT' else self.page.lower()
                self.press('back')
            elif self.page == 'Select':
                if self.names[self.index] != self.storage.active:
                    self.pending_save = self.names[self.index]
                    self.open('Switch')
                else:
                    self.open(None)
