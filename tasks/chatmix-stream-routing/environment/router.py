def assignments(frame, previous):
    actions = []
    for stream in frame['apps']:
        props = stream['properties']
        app = props.get('application.name', '')
        role = props.get('media.role')
        channel = frame['rules'].get(app, 'chat' if role == 'phone' else 'game')
        if channel != stream['sink']:
            actions.append(['move', stream['index'], channel])
    return actions, set()
