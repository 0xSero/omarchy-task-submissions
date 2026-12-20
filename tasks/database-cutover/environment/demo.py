from tempfile import TemporaryDirectory

from engine import Engine, EngineError, Source
from upgrade import migrate


class LostReply(Engine):
    def start(self, target):
        super().start(target)
        raise EngineError('lost reply after startup')


with TemporaryDirectory() as root:
    engine = LostReply(root, [(Source('orders', 'original', True), b'row 1\n')])
    for attempt in (1, 2):
        print('attempt', attempt, 'complete:', migrate(engine))
        print('Docker:', engine.inventory()['orders'])
        copy = engine.target('orders')
        print('Podman:', copy, engine.volume(copy).read_bytes() if copy else None)
