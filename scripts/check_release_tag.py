"""Gate for release tags: ``vX.Y.Z`` or a PEP 440 pre-release ``vX.Y.Z(a|b|rc)N`` equal to the package version.

Usage: ``python scripts/check_release_tag.py TAG [--pyproject PATH]`` (``TAG`` defaults to ``$TAG``).
Exit status: 0 when the tag is releasable, 1 when it is refused, 2 on usage errors. When ``$GITHUB_OUTPUT``
is set, ``prerelease=true|false`` is appended to it so the workflow can mark the GitHub release.
"""
import argparse
import os
import re
import sys
from pathlib import Path

RELEASE_TAG = re.compile(r'v\d+\.\d+\.\d+(?P<pre>(?:a|b|rc)\d+)?')
VERSION_LINE = re.compile(r'''^version\s*=\s*(["'])(?P<version>[^"']+)\1\s*(?:#.*)?$''')


def read_version(pyproject):
    """Return ``[project].version`` from a pyproject.toml (tomllib on 3.11+, a bounded scan on 3.10)."""
    text = Path(pyproject).read_text(encoding='utf-8')
    try:
        import tomllib
    except ImportError:  # Python 3.10
        tomllib = None
    if tomllib is not None:
        try:
            return tomllib.loads(text)['project']['version']
        except KeyError as error:
            raise ValueError(f'No [project].version found in {pyproject}') from error
    section = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('['):
            section = line
        elif section == '[project]':
            match = VERSION_LINE.match(line)
            if match:
                return match.group('version')
    raise ValueError(f'No [project].version found in {pyproject}')


def check_tag(tag, version):
    """Return ``'prerelease'`` or ``'stable'``; raise ``ValueError`` unless ``tag`` matches ``version`` exactly."""
    match = RELEASE_TAG.fullmatch(tag or '')
    if not match or tag != f'v{version}':
        raise ValueError(f'Refusing release for {tag}: expected vX.Y.Z or vX.Y.Z(a|b|rc)N matching '
                         f'package version {version}')
    return 'prerelease' if match.group('pre') else 'stable'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tag', nargs='?', default=os.environ.get('TAG'))
    parser.add_argument('--pyproject', type=Path, default=Path(__file__).resolve().parents[1] / 'pyproject.toml')
    args = parser.parse_args(argv)
    if not args.tag:
        parser.error('a tag is required (argument or $TAG)')
    try:
        kind = check_tag(args.tag, read_version(args.pyproject))
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    output = os.environ.get('GITHUB_OUTPUT')
    if output:
        with open(output, 'a', encoding='utf-8') as handle:
            handle.write(f"prerelease={'true' if kind == 'prerelease' else 'false'}\n")
    print(f'Tag {args.tag} matches the package version ({kind}).')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
