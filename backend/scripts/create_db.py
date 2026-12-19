import sys
from contextlib import closing
from pathlib import Path

import pyodbc

if __name__ == '__main__' and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config.database import sql_server_database_names, sql_server_settings  # noqa: E402


def _odbc_value(value):
    return '{' + value.replace('}', '}}') + '}'


def init_databases():
    settings = sql_server_settings()
    database_names = dict.fromkeys(sql_server_database_names().values())
    if any(not name.strip() or len(name.encode('utf-16-le')) > 256 for name in database_names):
        print('SQL Server database names must have 1 to 128 UTF-16 code units.', file=sys.stderr)
        return 1

    server = settings['HOST']
    if settings['PORT']:
        server = f"{server},{settings['PORT']}"
    options = settings['OPTIONS']
    connection_parts = {
        'DRIVER': options['driver'],
        'SERVER': server,
        'DATABASE': 'master',
        'Trusted_Connection': settings['Trusted_Connection'],
    }
    if settings['Trusted_Connection'] == 'no':
        if not settings['USER']:
            print('DB_USER is required for SQL Server authentication.', file=sys.stderr)
            return 1
        connection_parts.update(UID=settings['USER'], PWD=settings['PASSWORD'])
    connection_string = ''.join(f'{key}={_odbc_value(value)};' for key, value in connection_parts.items())
    connection_string += options['extra_params']

    try:
        with closing(pyodbc.connect(connection_string, autocommit=True)) as connection:
            cursor = connection.cursor()
            for name in database_names:
                cursor.execute('SELECT name FROM sys.databases WHERE name = ?', name)
                if cursor.fetchone():
                    print(f'[ok] Database {ascii(name)} already exists.')
                    continue
                identifier = '[' + name.replace(']', ']]') + ']'
                cursor.execute(f'CREATE DATABASE {identifier}')
                print(f'[+] Created database {ascii(name)}.')
    except pyodbc.Error as exc:
        print(f'SQL Server database setup failed: {ascii(str(exc))}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(init_databases())
