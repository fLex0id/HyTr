"""Stage 1 only: independent authenticated inputs, never change the HYTR lock."""
from pathlib import Path
import platform
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'build'))
import component_registry as reg

SB = {"amd64": "46c37c49897680f296d2af2b142ddc02fce6f9db139ffbf51b61389f6c22be2a",
      "arm64": "7dcf7445d816d8a0069255625a70836bb1ff5750c7422d8a13ce74c0a3a19ff6"}
HY = {"amd64": "365d2ad2c8c3c5318930ed85f9ed2c204154af4159da327d44253f66fc200115",
      "arm64": "01dc94b66fbe0b59e8ccfcc9884bf86436f705aa85d5ad91b41e4392edc2ac18"}
HY_LIST = "c4a5ece1641cff38bac186ac3288d6bf815ed0d55bfc94743352659156b34401"


def candidate(name, root, arch):
    # The published SHA authenticates the archive, not its extracted ELF.
    if name == 'sing-box':
        source = 'SagerNet/sing-box/releases/download/v1.14.12/'
        filename = f'sing-box-1.14.12-linux-{arch}.tar.gz'
        archive = root / filename
        reg.acquire('https://github.com/' + source + filename, SB[arch], archive)
        reg.extract_selected(archive, root, [name])
        version = '1.14.12'
    else:
        source = 'https://github.com/HyNetworks/hysteria/releases/download/app%2Fv2.14.1/'
        sums = root / 'hashes.txt'
        reg.acquire(source + 'hashes.txt', HY_LIST, sums)
        filename = f'hysteria-linux-{arch}'
        matching = [p[0].lower() for line in sums.read_text().splitlines()
                    if len(p := line.split()) == 2 and Path(p[1].lstrip('*')).name == filename]
        assert matching == [HY[arch]], matching
        reg.acquire(source + filename, HY[arch], root / name)
        version = '2.14.1'
    (root / name).chmod(0o755)
    print(reg.smoke(root / name, dict(binary=name, version_arg='version', runtime_version=version)))


def main(root):
    root.mkdir()
    machine = platform.machine()
    arch = {'x86_64': 'amd64', 'aarch64': 'arm64'}[machine]
    reg.verify(ROOT / 'components.lock.json', '26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53')
    lock = reg.load()
    names = {'sing-box': 'sing-box', 'hytr-client': 'trusttunnel_client-hytr',
             'trusttunnel-client': 'trusttunnel_client', 'trusttunnel-server': 'trusttunnel_endpoint',
             'hysteria2': 'hysteria'}
    a = root / 'A'
    a.mkdir()
    for component, filename in names.items():
        binary = reg.prepare(lock, component, machine, root / 'inputs' / component, native=True)
        shutil.copy2(binary, a / filename)
        if component.startswith('trusttunnel-'):
            print('PASS pinned SHA256 + GPG', component, arch)
    candidates = root / 'candidates'
    candidates.mkdir()
    for name in ('sing-box', 'hysteria'):
        candidate(name, candidates, arch)
    for kit, field, binary in [('SB', 'sing-box', candidates/'sing-box'),
                               ('HY', 'hysteria', candidates/'hysteria'),
                               ('TT', 'trusttunnel_client-hytr', a/'trusttunnel_client')]:
        b = root / kit
        shutil.copytree(a, b)
        shutil.copy2(binary, b / field)
        assert [f.name for f in a.iterdir() if reg.digest(f) != reg.digest(b/f.name)] == [field]
    for kit in ('A', 'SB', 'HY', 'TT'):
        for f in sorted((root / kit).iterdir()):
            print('ELF', arch, kit, f.name, reg.digest(f), flush=True)


if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve())
