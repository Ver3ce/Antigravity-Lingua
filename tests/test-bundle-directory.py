"""Exercise extraction and publication failures on a disposable bundle store."""
import io
from pathlib import Path
import sys
import tempfile
from unittest import TestCase
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine.archive import sha
from engine.bundles import publish


def archive(member):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as out:
        out.writestr('index.html', 'original')
        out.writestr(member, 'icon')
    return stream.getvalue()


with tempfile.TemporaryDirectory(dir=ROOT/'.sandbox/work') as temp:
    store = Path(temp)
    check = TestCase()
    invalid = archive('../escape.svg')
    with check.assertRaises(ValueError), publish(store, 'bundle-'+sha(invalid), invalid):
        raise AssertionError('unsafe archive accepted')
    assert not list(store.iterdir())
    data = archive('icons/file.svg')
    name = 'bundle-'+sha(data)
    with check.assertRaises(RuntimeError), publish(store, name, data):
        raise RuntimeError('switch failed')
    assert not list(store.iterdir())
    with publish(store, name, data):
        pass
    icon = store/name/'icons/file.svg'
    icon.write_text('prior state')
    with check.assertRaises(RuntimeError), publish(store, name, data):
        assert icon.read_bytes() == b'icon'
        raise RuntimeError('switch failed')
    assert icon.read_text() == 'prior state'
print('Directory extraction and publication rollback passed')
