"""Run with an app image built from the revision under test and mariadb:11.4 loaded."""
import argparse
import concurrent.futures
import json
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
import threading
import time
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[2]
MIB = 1024 * 1024
SOURCES = {'facebook': 'Facebook Marketplace', 'kijiji': 'Kijiji', 'ebay': 'eBay'}
SEED_ROWS = 1500


def command(*args, content=None, env=None):
    result = subprocess.run(args, input=content, capture_output=True, text=True, check=True, env=env)
    return result.stdout.strip()


def cgroup(container):
    pid = command('docker', 'inspect', '--format={{.State.Pid}}', container)
    return Path('/sys/fs/cgroup') / Path(f'/proc/{pid}/cgroup').read_text().strip().split('::')[1].lstrip('/')


def process_memory(group):
    rss = browsers = 0
    for pid in (group / 'cgroup.procs').read_text().split():
        try:
            fields = dict(
                line.split(':', 1) for line in Path(f'/proc/{pid}/status').read_text().splitlines()
            )
            args = Path(f'/proc/{pid}/cmdline').read_text().split('\0')
            if any('firefox' in arg for arg in args) or fields['Name'].strip() == 'firefox':
                if 'VmRSS' in fields:
                    rss += int(fields['VmRSS'].split()[0]) * 1024
                if '-headless' in args:
                    browsers += 1
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    return rss, browsers


class Sampler:
    def __init__(self, app, database):
        self.app, self.database = app, database
        self.samples = []
        self.done = threading.Event()
        self.thread = threading.Thread(target=self.sample)
        self.thread.start()

    def sample(self):
        while not self.done.is_set():
            entries = {}
            for label, path in [('app', self.app), ('db', self.database)]:
                stats = dict(line.split() for line in (path / 'memory.stat').read_text().splitlines())
                for key in ['anon', 'file']:
                    entries[f'{label}_{key}'] = int(stats[key])
                entries[f'{label}_swap'] = int((path / 'memory.swap.current').read_text())
            entries['stack_anon'] = entries['app_anon'] + entries['db_anon']
            entries['firefox_rss'], entries['browsers'] = process_memory(self.app)
            self.samples.append(entries)
            self.done.wait(.1)

    def measure(self, action, aggregate=max):
        start = len(self.samples)
        began = time.monotonic()
        details = action()
        rows = self.samples[start:]
        assert rows, 'No memory samples collected'
        return {
            **{key + ('_mib' if key != 'browsers' else ''):
               round(aggregate(row[key] for row in rows) / (MIB if key != 'browsers' else 1), 1)
               for key in rows[0]},
            'seconds': round(time.monotonic() - began, 2),
            **(details or {}),
        }

    def close(self):
        self.done.set()
        self.thread.join()


def until(action, timeout=90):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = action()
        if result:
            return result
        time.sleep(.2)
    raise TimeoutError('Workload did not finish before the benchmark deadline')


def benchmark(image, compose_file, buffer_pool, monitor_jobs, detail_tabs):
    name = 'fmd-memory-' + uuid.uuid4().hex[:8]
    with tempfile.TemporaryDirectory() as directory:
        overlay = Path(directory) / 'override.json'
        app_env = {'NODE_OPTIONS': '--require=/benchmark/preload.cjs', 'OPENROUTER_API_KEY': 'memory-fixture'}
        for key, value in [('FMD_MONITOR_CONCURRENCY', monitor_jobs), ('FMD_MONITOR_DETAIL_TABS', detail_tabs)]:
            if value is not None:
                app_env[key] = str(value)
        database = {'command': [f'--innodb-buffer-pool-size={buffer_pool}M']} if buffer_pool else {}
        overlay.write_text(
            'services:\n  app:\n    ports: !override []\n'
            f'    image: {json.dumps(image)}\n'
            f'    environment: {json.dumps(app_env)}\n'
            f'    volumes: {json.dumps([f"{ROOT}/tests/memory:/benchmark:ro"])}\n'
            f'  database: {json.dumps(database)}\n'
            'networks:\n  default:\n    internal: true\n'
        )
        env_file = Path(directory) / 'benchmark.env'
        env_file.touch()
        compose_env = {key: value for key, value in os.environ.items() if not key.startswith('FMD_')}
        compose_env.update(DB_PASSWORD='memory-app-password', DB_ROOT_PASSWORD='memory-root-password')

        def compose(*args, content=None):
            return command('docker', 'compose', '--env-file', str(env_file), '-p', name,
                           '-f', str(compose_file), '-f', str(overlay), *args,
                           content=content, env=compose_env)

        def sql(statement):
            return compose('exec', '-T', 'database', 'mariadb', '-N', '-u', 'findmydeal',
                           '-pmemory-app-password', 'findmydeal', content=statement)

        def http(path, payload=None, raw=False):
            request = urllib.request.Request(
                url + '/api/' + path, data=json.dumps(payload).encode() if payload is not None else None,
                headers={'Content-Type': 'application/json'},
            )
            with urllib.request.urlopen(request, timeout=40) as response:
                return response.read() if raw else json.load(response)

        def ready():
            try:
                return http('search-settings')
            except OSError:
                return None

        def instant(sources):
            http('instant', {'searchTerm': 'camera', 'marketplaces': sources})
            result = until(lambda: (state if (state := http('instant'))['status'] == 'done' else None))
            assert not result['errors'], result['errors']
            assert all(source['count'] == 6 for source in result['sources']), result['sources']
            return {'results': len(result['items'])}

        def app_url():
            app_id = compose('ps', '-q', 'app')
            address = command('docker', 'inspect', '--format',
                              '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}', app_id)
            return f'http://{address}:3000'

        sampler = None
        try:
            compose('up', '-d', '--wait')
            url = app_url()
            until(ready)
            fingerprint = compose('exec', '-T', 'app', 'node', '--no-warnings', '-e', """
const ai = require('./ai-worker');
console.log(ai.fingerprint({
  search_term:'seed', marketplaces:'["eBay"]', title:'Seed camera', price:'$125',
  source:'ebay', description:'Camera body and original accessories. '.repeat(430),
  min_price:null,max_price:null
},ai.getSettings()));
""")
            sql(f"""
INSERT INTO monitors (search_term,marketplaces,location,sort_by,interval_seconds,enabled)
SELECT 'seed','["eBay"]','','suggested',1800,0 FROM seq_1_to_3;
INSERT INTO deals (source,url_hash,url,title,price,description)
SELECT 'ebay',SHA2(seq,256),CONCAT('https://www.ebay.ca/itm/', 700000000 + seq),
  'Seed camera','$125',REPEAT('Camera body and original accessories. ',430)
FROM seq_1_to_{SEED_ROWS};
INSERT INTO deal_matches (deal_id,monitor_id) SELECT d.id,m.id FROM deals d CROSS JOIN monitors m;
INSERT INTO ai_reviews (deal_id,monitor_id,fingerprint,verdict,reason)
SELECT deal_id,monitor_id,'{fingerprint}','deal','Fixture' FROM deal_matches;
UPDATE search_settings SET delay_seconds=60;
INSERT INTO monitors (search_term,marketplaces,location,sort_by,interval_seconds,enabled,max_items)
VALUES ('busy','["eBay","Kijiji","Facebook Marketplace"]','','suggested',1800,0,6);
""")
            sampler = Sampler(cgroup(compose('ps', '-q', 'app')), cgroup(compose('ps', '-q', 'database')))
            time.sleep(4)
            result = {
                'buffer_pool_mib': int(sql('SELECT @@innodb_buffer_pool_size;')) / MIB,
                'idle': sampler.measure(lambda: time.sleep(7), statistics.median),
                'one_search': sampler.measure(lambda: instant(['Kijiji'])),
                'after_one': sampler.measure(lambda: time.sleep(4), statistics.median),
            }

            def busy():
                began = time.time()
                sql("UPDATE monitors SET enabled=1 WHERE search_term='busy';")
                with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
                    def web(path):
                        start = time.monotonic()
                        value = http(path)
                        return round(time.monotonic() - start, 2), value

                    time.sleep(2)
                    items, deals, listings = (executor.submit(web, path) for path in
                                             ['deals/summary?kind=items', 'deals/summary', 'deals?kind=items'])
                    for job in [items, deals]:
                        _, counts = job.result()
                        assert [row['deal_count'] for row in counts if row['id'] <= 3] == [SEED_ROWS] * 3, counts
                    listings_seconds, rows = listings.result()
                    seeded = [row for row in rows if row['searches'] == 'seed']
                    assert len(seeded) == SEED_ROWS and all(len(row['description']) == 16340 for row in seeded)
                    def completed():
                        rows = http('monitor-status')
                        jobs = [row for row in rows if row['monitor_id'] == 4]
                        assert all(row['status'] != 'error' for row in jobs), jobs
                        return len(jobs) == 3 and all(row['status'] == 'ready' for row in jobs)

                    until(completed)
                    checks_seconds = round(time.time() - began, 2)
                    sql("UPDATE monitors SET enabled=0 WHERE search_term='busy';")
                    until(lambda: sql('SELECT COUNT(*) FROM ai_reviews WHERE monitor_id=4;') == '18')
                    rows = http('deals?kind=items&monitor_id=4')
                    assert len(rows) == 18, len(rows)
                    image = next(row for row in rows if row['has_image'])
                    jpeg = http(f'deals/{image["id"]}/image', raw=True)
                    assert jpeg.startswith(b'\xff\xd8')
                starts = {}
                for line in compose('logs', '--no-log-prefix', 'app').splitlines():
                    if line.startswith('MEMORY_FIXTURE_START '):
                        _, source, unix_ms = line.split()
                        seconds = int(unix_ms) / 1000 - began
                        if seconds >= 0:
                            starts[source] = round(seconds, 2)
                assert set(starts) == set(SOURCES), starts
                return {'results': len(rows), 'job_start_seconds': starts, 'monitor_checks_seconds': checks_seconds, 'listing_seconds': listings_seconds,
                        'item_counts_seconds': items.result()[0], 'deal_counts_seconds': deals.result()[0]}

            result['due_monitors'] = sampler.measure(busy)
            result['multi_source'] = sampler.measure(lambda: instant(list(SOURCES.values())))
            result['drained'] = sampler.measure(lambda: time.sleep(12), statistics.median)
            assert all(row['firefox_rss'] == 0 and row['browsers'] == 0 for row in sampler.samples[-30:]), 'Firefox processes remained'
            sampler.close()
            sampler = None
            delay = http('search-settings')
            compose('restart', 'app', 'database')
            url = app_url()
            until(ready)
            assert http('search-settings') == delay
            assert len(http('deals?kind=items&monitor_id=4')) == 18
            return result
        finally:
            if sampler:
                sampler.close()
            compose('down', '-v')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('image')
    cli.add_argument('--compose', type=Path, default=ROOT / 'compose.yaml')
    cli.add_argument('--buffer-pool-mib', type=int)
    cli.add_argument('--monitor-jobs', type=int)
    cli.add_argument('--detail-tabs', type=int)
    args = cli.parse_args()
    try:
        print(json.dumps(benchmark(args.image, args.compose.resolve(), args.buffer_pool_mib,
                                   args.monitor_jobs, args.detail_tabs), indent=2))
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.stderr) from error
