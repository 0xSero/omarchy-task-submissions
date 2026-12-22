from desktop import Layer


def layout(view):
    """Choose the control strip and optional progress message for this view."""
    badges = view.badges()
    return Layer(view.bars()[0], badges[0] if badges else None)
