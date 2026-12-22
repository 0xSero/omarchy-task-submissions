from layout import layout


class Panel:
    def __init__(self, surface):
        self.surface = surface
        self.view = None

    def show(self, view):
        if self.view is None or self.view.region != view.region:
            self.layer = layout(view)
        self.view = view
        self.surface.queue(self.layer)
        self.surface.present()

    def hit(self, x, y):
        for name, button in self.view.buttons(self.view.bars()[0]):
            if button.contains(x, y):
                return name
        return None

    def grab(self):
        return self.surface.read()
