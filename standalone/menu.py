"""Controller-friendly pause menu. Each entry is a label and an optional value."""

from standalone.storage import ORIGINAL


def size_label(size):
    return 'Original' if size == ORIGINAL else f'{size[0]} × {size[1]}'


class Menu:
    def __init__(self, storage, modes):
        self.storage = storage
        self.modes = list(dict.fromkeys([ORIGINAL, *modes]))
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
            return [('Graphics', '>'), ('My Save', '>'), ('RESET', ''), ('EXIT', '')]
        if self.page == 'Graphics':
            s = self.storage
            return [('Resolution', size_label(s.resolution)),
                    ('Widescreen', 'ON' if s.widescreen else 'OFF'),
                    ('Fullscreen', 'ON' if s.fullscreen else 'OFF')]
        if self.page == 'My Save':
            return [('New', '>'), ('Select', '>')]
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
            parent = {'Options': (None,), 'Graphics': ('Options',),
                      'My Save': ('Options', 1), 'New': ('My Save',),
                      'Select': ('My Save', 1)}
            self.open(*parent[self.page])
            return
        rows = self.rows()
        if not rows:
            return
        if button in ('up', 'down'):
            self.index = (self.index + (1 if button == 'down' else -1)) % len(rows)
        elif self.page == 'Graphics' and button in ('accept', 'left', 'right'):
            s = self.storage
            if self.index == 0:
                i = self.modes.index(s.resolution) + (-1 if button == 'left' else 1)
                s.resolution = self.modes[i % len(self.modes)]
            elif self.index == 1:
                s.widescreen = not s.widescreen
            else:
                s.fullscreen = not s.fullscreen
            return 'display'
        elif button == 'accept':
            if self.page == 'Options' and self.index >= 2:
                return ('reset', 'quit')[self.index - 2]
            if self.page in ('Options', 'My Save'):
                self.open(rows[self.index][0])
            elif self.page == 'New':
                if self.index:
                    return 'new'
                self.open('My Save')
            elif self.page == 'Select':
                if self.names[self.index] != self.storage.active:
                    return 'switch'
                self.open(None)
