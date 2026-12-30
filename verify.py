"""Verify all five release archives against the source and their published manifests."""
import hashlib
import json
import sys
import zipfile
from pathlib import Path

from build import ROOT, COMMON, ITEMS, ALLOW, VERSION, BASE, STEM


def require(ok, where):
    if not ok:
        raise ValueError(str(where))


def verify(folder):
    archives = {}
    for item in ITEMS:
        key = item['key']
        name = STEM + ('-' + key if key else '')
        selected = [item] if key else ITEMS
        path = folder / 'video-post' / key
        m = json.loads((path / 'release.json').read_text(encoding='utf-8'))
        file = path / 'downloads' / f'{name}-v{VERSION}.zip'
        digest = hashlib.sha256(file.read_bytes()).hexdigest()
        require(m['version'] == VERSION and m['release_status'] == 'published', name)
        require(m['archive_root'] == name and m['product'] == name, name)
        require(m['skill_entry'] == item['name'] + '/SKILL.md', name)
        require([s['name'] for s in m['skills']] == [s['name'] for s in selected], name)
        require(m['sha256'] == digest and m['bytes'] == file.stat().st_size, file)
        require(m['download_url'] == BASE + file.relative_to(folder/'video-post').as_posix(), file)
        for directory in (file.parent, path):
            entry = digest + '  ' + file.relative_to(directory).as_posix()
            require((directory/'SHA256SUMS').read_text().strip() == entry, directory)
        archives[file.relative_to(folder).as_posix()] = digest
        with zipfile.ZipFile(file) as z:
            names = set(COMMON) | {'bundle.json'}
            for s in selected:
                names.update(s['name'] + '/' + f for f in ALLOW[s['name']])
            require(sorted(z.namelist()) == sorted(name + '/' + f for f in names), file)
            bundle = json.loads(z.read(name + '/bundle.json'))
            require(bundle['version'] == VERSION and bundle['release_status'] == 'published', name)
            require(set(bundle['files']) == {s['name'] for s in selected}, name)
            for f in names - {'bundle.json'}:
                content = z.read(name + '/' + f)
                require(content == (ROOT / f).read_bytes(), f)
                if f not in COMMON:
                    skill, rel = f.split('/', 1)
                    require(bundle['files'][skill][rel] == hashlib.sha256(content).hexdigest(), f)
        print(name, digest)
    require((folder/'SHA256SUMS').read_text().splitlines() ==
            [digest + '  ' + filename for filename, digest in archives.items()], 'SHA256SUMS')


if __name__ == '__main__':
    verify(Path(sys.argv[1]))
