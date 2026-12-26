"""WS publication and operational health. Never relax the model's stale-data gate."""
import argparse
from datetime import datetime, timedelta
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from publish_generated import git, prepare, publish, PublicationError


def check(report, refresh):
    now = datetime.fromisoformat(report['asof_utc'])
    age = (now.date() - datetime.fromisoformat(report['quality']['latest_match']).date()).days
    if age < 0:
        raise ValueError('Future WS match date')
    if age <= 7:
        return
    if report['predictions']:
        raise ValueError('Stale WS history with upcoming fixtures')
    rows = refresh['tournament_refreshes']
    if (refresh['errors'] or not rows or len(rows) != refresh['elite_checked']
            or refresh['new_completed_matches'] != 0
            or not any(r['status'] == 'REFRESHED' and r['fresh_match_count'] > 0 for r in rows)):
        raise ValueError('Cannot confirm quiet WS period from BWF refresh')
    for row in rows:
        elapsed = now - datetime.fromisoformat(row['checked_at_utc'])
        if not timedelta() <= elapsed <= timedelta(hours=36):
            raise ValueError('BWF refresh outside 36-hour window')
        if row['status'] == 'EMPTY_RESPONSE' and row['cached_match_count'] == 0:
            print(f"::warning::Empty BWF response for {row['tournament_id']}")
        elif row['status'] != 'REFRESHED' or row['fresh_match_count'] < row['cached_match_count']:
            raise ValueError('Incomplete BWF refresh')
    print(f'::warning::WS last result {age} days ago. No fixtures, no new results. STALE_NO_BET')


def validate(repo):
    report = json.loads((repo / 'data/ws_v3_2/latest.json').read_text())
    refresh = json.loads((repo / 'data/model_v3_2_live/bwf_refresh_latest.json').read_text())
    check(report, refresh)


def send(repo, bundle):
    prepare(repo, bundle, ['data/ws_v3_2'],
            ['data/bwf', 'data/model_v3_2_live/bwf_refresh_latest.json'])
    print(publish(repo, bundle))


def run(repo):
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        try:
            send(repo, base / 'first')
        except PublicationError as exc:
            if not str(exc).startswith('PUBLICATION_DEFERRED:'):
                raise
            print('::notice::Concurrent update. Recalculating WS once on updated main.')
            work = base / 'retry'
            git(repo, 'worktree', 'add', '--detach', str(work), 'refs/remotes/origin/main')
            try:
                subprocess.run([sys.executable, 'ws_model.py', 'daily'], cwd=work, check=True)
                send(work, base / 'second')
                validate(work)
            finally:
                git(repo, 'worktree', 'remove', '--force', str(work))
        else:
            validate(repo)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--publish', action='store_true')
    (run if parser.parse_args().publish else validate)(Path.cwd())
