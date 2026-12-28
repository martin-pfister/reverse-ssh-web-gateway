#!/usr/bin/env python3
"""Interactively configure the gateway using only Python's standard library."""

import getpass
import json
import os
from pathlib import Path
import re
import secrets
import string
import sys
import tempfile


ROOT = Path(__file__).resolve().parent
KEYS = (
    'CLOUDSERVER_HOSTNAME', 'CLOUDSERVER_SSH_PORT',
    'CLOUDSERVER_SSH_USERNAME', 'CLOUDSERVER_ADMIN_PASSWORD',
)
EXAMPLES = {'jG5TgvUBOImaUCR3hzDQ8dYTdTF1Kzs7',
            'BvAlUKZrv18g9n6xOVJ6koVDHVFCmgku', 'CHANGE_ME'}


def decode_value(raw):
    """Read literal Compose values; never evaluate shell or interpolation."""
    if raw.startswith("'"):
        return raw[1:-1].replace("\\'", "'")
    if raw.startswith('"'):
        value = json.loads(raw)
    else:
        value = raw
    # Compose's escaped dollar signs are literals, not environment references.
    if '$' in value.replace('$$', ''):
        raise ValueError('Environment interpolation in managed settings is not supported.')
    return value.replace('$$', '$')


def read_settings(text):
    values = {}
    locations = {}
    lines = text.splitlines(keepends=True)
    assignment = re.compile(r'^([ \t]*(\w+)[ \t]*=[ \t]*)(.*?)(\r?\n)?$')
    literal = re.compile(r"""('(?:\\'|[^'])*'|"(?:\\.|[^"\\])*"|[^\s"'#]*)([ \t]*(?:#.*)?)$""")
    for index, line in enumerate(lines):
        match = assignment.fullmatch(line)
        if not match or match[2] not in KEYS:
            # Do not silently override an existing unsupported export declaration.
            if re.match(r'^\s*export\s+(?:' + '|'.join(KEYS) + r')\b', line):
                raise ValueError('Remove "export" from managed settings in .env.')
            continue
        key = match[2]
        if key in values:
            raise ValueError('Duplicate setting: ' + key)
        parsed = literal.fullmatch(match[3])
        if not parsed:
            raise ValueError('Unsupported value syntax for ' + key)
        values[key] = decode_value(parsed[1])
        locations[key] = (index, match[1], parsed[2], match[4] or '')
    return values, locations, lines


def encode_value(value):
    # Compose interprets $$ as a literal dollar sign in double-quoted values.
    return json.dumps(value.replace('$', '$$'), ensure_ascii=False)


def update_settings(text, values):
    previous, locations, lines = read_settings(text)
    for key in KEYS:
        if previous.get(key) == values[key]:
            continue
        if key in locations:
            index, prefix, comment, newline = locations[key]
            lines[index] = prefix + encode_value(values[key]) + comment + newline
        else:
            if lines and not lines[-1].endswith('\n'):
                lines[-1] += '\n'
            lines.append(key + '=' + encode_value(values[key]) + '\n')
    return ''.join(lines)


def ask_value(label, default, validate):
    while True:
        answer = input(label + (' [' + default + ']' if default else '') + ': ').strip()
        answer = answer or default
        if validate(answer):
            return answer
        print('Invalid value; please try again.')


def valid_hostname(value):
    # DNS names only: no URL schemes, paths, wildcards, or embedded ports.
    name = value[:-1] if value.endswith('.') else value
    return bool(name) and len(name) <= 253 and all(
        re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?', label)
        for label in name.split('.')
    )


def valid_port(value):
    return bool(re.fullmatch(r'[0-9]{1,5}', value)) and 1 <= int(value) <= 65535


def ask_yes_no(label, default):
    while True:
        answer = input(label + (' [Y/n]: ' if default else ' [y/N]: ')).strip().lower()
        if not answer:
            return default
        if answer in ('y', 'yes', 'n', 'no'):
            return answer in ('y', 'yes')
        print('Please answer yes or no.')


def random_secret():
    # Start with a letter so the same generator also produces valid Unix usernames.
    return secrets.choice(string.ascii_letters) + ''.join(
        secrets.choice(string.ascii_letters + string.digits) for _ in range(31)
    )


def ask_secret(label, current, username=False):
    usable = bool(current.strip()) and current not in EXAMPLES
    prompt = ('Replace ' if usable else 'Generate ') + label + ' with a random string?'
    if ask_yes_no(prompt, default=not usable):
        return random_secret()
    if usable:
        return current
    while True:
        value = getpass.getpass('Enter ' + label + ' (hidden): ')
        valid = value.strip() and value not in EXAMPLES and not any(
            char in value for char in '\r\n\0'
        )
        if username:
            valid = valid and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_-]{0,31}', value)
        if not valid:
            print('Enter a nonempty, non-example value.' + (
                ' Username: 1–32 letters/digits/underscores/hyphens, starting with a letter or underscore.'
                if username else ''
            ))
            continue
        if value == getpass.getpass('Confirm ' + label + ' (hidden): '):
            return value
        print('Values did not match; please try again.')


def write_env(path, text):
    fd, temporary = tempfile.mkstemp(prefix='.gateway-env-', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='') as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, str(path))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def print_settings(values):
    print('\nCurrent configuration (includes secrets):')
    for key in KEYS:
        print('  ' + key + '=' + encode_value(values[key]))


def main():
    path = ROOT / '.env'
    if path.is_symlink():
        raise ValueError('.env is a symlink. Migrate it to a regular file first; see README.md.')
    exists = path.exists()
    original = path.read_bytes().decode('utf-8') if exists else ''
    template = original if exists else (ROOT / '.env.example').read_text(encoding='utf-8')
    previous, _, _ = read_settings(template)
    values = dict(previous)
    values['CLOUDSERVER_HOSTNAME'] = ask_value(
        'Gateway hostname', previous.get('CLOUDSERVER_HOSTNAME', '') if exists else '',
        valid_hostname,
    )
    values['CLOUDSERVER_SSH_PORT'] = ask_value(
        'SSH tunnel port', previous.get('CLOUDSERVER_SSH_PORT', '2000'), valid_port,
    )
    values['CLOUDSERVER_SSH_USERNAME'] = ask_secret(
        'SSH username', previous.get('CLOUDSERVER_SSH_USERNAME', ''), username=True,
    )
    values['CLOUDSERVER_ADMIN_PASSWORD'] = ask_secret(
        'admin password', previous.get('CLOUDSERVER_ADMIN_PASSWORD', ''),
    )
    updated = update_settings(template, values)
    # Avoid overwriting changes made while this interactive script was waiting.
    if path.is_symlink() or path.exists() != exists or (
        exists and path.read_bytes().decode('utf-8') != original
    ):
        raise ValueError('.env changed during setup; run setup again.')
    if exists and updated == original:
        if path.stat().st_mode & 0o777 != 0o600:
            path.chmod(0o600)
            print('Configuration unchanged; corrected .env permissions to 600.')
        else:
            print('Configuration unchanged.')
        print_settings(values)
        return
    write_env(path, updated)
    print('Saved .env with owner-only permissions (600).')
    print_settings(values)
    if exists and values['CLOUDSERVER_SSH_USERNAME'] != previous.get('CLOUDSERVER_SSH_USERNAME'):
        print('Update tunnel clients with the new SSH username before reconnecting.')
    print('To rebuild with current software and apply the configuration, run:')
    print('  docker compose build --pull --no-cache')
    print('  docker compose up -d')
    print('Recreating containers can interrupt tunnels; restarting the admin app invalidates its sessions.')


if __name__ == '__main__':
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print('\nSetup cancelled; configuration was not saved.', file=sys.stderr)
        sys.exit(1)
    except (OSError, ValueError) as error:
        print('Setup failed: ' + str(error), file=sys.stderr)
        sys.exit(1)
