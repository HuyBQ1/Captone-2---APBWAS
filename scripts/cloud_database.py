"""Back up or restore a PostgreSQL database using Docker's PostgreSQL client."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from dotenv import dotenv_values
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict


def database_url(path):
    values=dotenv_values(path)
    value=values.get('DATABASE_URL_UNPOOLED') or values.get('DATABASE_URL')
    if not value:
        raise SystemExit('The environment file must define DATABASE_URL.')
    return value.replace('postgresql+psycopg://','postgresql://',1)


def command(url,program,arguments,mount=None,stdin=None,major=16):
    parameters=conninfo_to_dict(url)
    variables={name:parameters[key] for key,name in {
        'host':'PGHOST','port':'PGPORT','user':'PGUSER','password':'PGPASSWORD',
        'sslmode':'PGSSLMODE','channel_binding':'PGCHANNELBINDING',
    }.items() if key in parameters}
    if variables.get('PGHOST') in ('localhost','127.0.0.1','::1'):
        variables['PGHOST']='host.docker.internal'
    cmd=['docker','run','--rm']
    if stdin is not None:cmd.append('-i')
    for name in variables:cmd.extend(['-e',name])
    if mount:cmd.extend(['-v',mount])
    cmd.extend(['--entrypoint',program,f'postgres:{major}-alpine'])
    cmd.extend(['-d',parameters['dbname'],*arguments])
    result=subprocess.run(cmd,env={**os.environ,**variables},input=stdin,
                          capture_output=True,text=True,encoding='utf-8',errors='replace')
    if result.returncode:
        raise SystemExit(f'{program} failed. Exit code {result.returncode}. Database credentials are hidden.')
    return result.stdout


def fingerprint(db):
    result={}
    tables=db.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename").fetchall()
    for (name,) in tables:
        query=sql.SQL('SELECT to_jsonb(t)::text FROM public.{} AS t ORDER BY to_jsonb(t)::text').format(sql.Identifier(name))
        digest=hashlib.sha256();count=0
        with db.cursor(name='backup_rows') as rows:
            rows.execute(query)
            for row, in rows:
                digest.update(row.encode());digest.update(b'\n');count+=1
        result[name]={'rows':count,'sha256':digest.hexdigest()}
    return result


def backup(url,output):
    output=output.resolve()
    if output.exists() or output.with_suffix('.manifest.json').exists():
        raise SystemExit('Choose a new backup path.')
    output.parent.mkdir(parents=True,exist_ok=True)
    with psycopg.connect(url,connect_timeout=15) as db:
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        db.execute("SET LOCAL timezone='UTC'")
        snapshot=db.execute('SELECT pg_export_snapshot()').fetchone()[0]
        major=db.info.server_version//10000
        command(url,'pg_dump',['-Fc','--no-owner','--no-acl','--schema=public',
                              '--no-publications','--no-subscriptions','--snapshot='+snapshot,'-f','/backup/'+output.name],
                mount=f'{output.parent}:/backup',major=major)
        if not output.is_file():raise SystemExit('Backup file was not created.')
        manifest=fingerprint(db)
    output.with_suffix('.manifest.json').write_text(json.dumps({'server_major':major,'tables':manifest},indent=2),encoding='utf-8')
    print(f'Backup created and fingerprinted: {output.name}; {len(manifest)} tables.')


def restore(url,archive):
    archive=archive.resolve()
    manifest=json.loads(archive.with_suffix('.manifest.json').read_text(encoding='utf-8'))
    expected=manifest['tables'];major=manifest['server_major']
    with psycopg.connect(url,connect_timeout=15) as db:
        if db.execute("SELECT count(*) FROM pg_tables WHERE schemaname='public'").fetchone()[0]:
            raise SystemExit('Restore requires an empty target database.')
        if db.info.server_version//10000<major:raise SystemExit('Restore target must use the same or a newer PostgreSQL major version.')
        db.execute('CREATE EXTENSION IF NOT EXISTS vector')
    # Preserve the existing public schema and the extension installed by the provider.
    mount=f'{archive}:/backup/database.dump:ro'
    listing=command(url,'pg_restore',['-l','/backup/database.dump'],mount,major=major)
    entries='\n'.join(line for line in listing.splitlines() if not re.search(r'\bSCHEMA\s+-\s+public\s',line))+'\n'
    command(url,'pg_restore',['--single-transaction','--exit-on-error','--no-owner','--no-acl',
                             '--use-list=/dev/stdin','/backup/database.dump'],mount,entries,major=major)
    with psycopg.connect(url,connect_timeout=15) as db:
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        db.execute("SET LOCAL timezone='UTC'")
        actual=fingerprint(db)
    if actual!=expected:
        raise SystemExit('Restore finished but fingerprint verification failed. Keep the target out of service.')
    print(f'Restore verified against backup fingerprints: {len(actual)} tables.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['backup','restore','migrate'])
    parser.add_argument('--env-file',type=Path,required=True)
    parser.add_argument('--archive',type=Path)
    parser.add_argument('--image',default='apbwas-vercel-release')
    args=parser.parse_args()
    url=database_url(args.env_file)
    try:
        if args.action=='migrate':
            result=subprocess.run(['docker','run','--rm','-e','DATABASE_URL','-e','DEMO_MODE=false',
                                   '--entrypoint','python',args.image,'-m','alembic','upgrade','head'],
                                  env={**os.environ,'DATABASE_URL':url},capture_output=True,text=True)
            if result.returncode:
                raise SystemExit('Migration failed. Deployment stopped. Review migration against a test database before retrying.')
            print('Cloud schema upgraded to the release revision.')
        else:
            if args.archive is None:parser.error('--archive is required for backup or restore')
            if args.action=='backup':backup(url,args.archive)
            else:restore(url,args.archive)
    except psycopg.Error as error:
        raise SystemExit(f'Database operation failed: {type(error).__name__}, SQLSTATE {error.sqlstate}. Credentials are hidden.') from None


if __name__=='__main__':
    main()
