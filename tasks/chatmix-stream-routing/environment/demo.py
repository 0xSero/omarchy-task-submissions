import json


if __name__ == '__main__':
    graph = {
        'sinks': ['game', 'chat', 'usb', 'speakers'],
        'online': True, 'fallback': 'speakers', 'wheel': 32,
        'trims': {'game': 70, 'chat': 85}, 'default': 'game', 'rules': {},
        'playbacks': {
            'game': {'index': 7, 'gain': 100, 'sink': 'usb'},
            'chat': {'index': 8, 'gain': 100, 'sink': 'usb'},
        },
        'apps': [{'index': 10, 'sink': 'game', 'properties': {
            'application.id': 'demo.call', 'media.role': 'phone'}}],
    }
    print(json.dumps([graph, dict(graph, wheel=None), dict(graph, online=False)]))
