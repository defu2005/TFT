"""Hash the frozen contract bundle, not the self-referential manifest."""
import argparse
import hashlib
from pathlib import Path

DEFAULT = Path(__file__).resolve().parents[1] / 'contracts/v1'
FILES = ('README.md', 'types.hpp', 'common.schema.json', 'trace.schema.json',
         'patch.schema.json', 'lobby.schema.json', 'observation.schema.json')

def digest(directory):
    records = ''.join(f'{hashlib.sha256((directory / name).read_bytes()).hexdigest()}  {name}\n'
                      for name in sorted(FILES))
    return hashlib.sha256(records.encode('ascii')).hexdigest()

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--directory', type=Path, default=DEFAULT)
    p.add_argument('--verify', action='store_true')
    args = p.parse_args()
    try:
        result = digest(args.directory)
        if args.verify and (args.directory / 'contract.sha256').read_text(encoding='ascii') != result + '\n':
            print('contract hash mismatch')
            return 1
        print(result)
        return 0
    except (OSError, UnicodeError) as e:
        print(f'invalid contract bundle: {e}')
        return 1

if __name__ == '__main__':
    raise SystemExit(main())
