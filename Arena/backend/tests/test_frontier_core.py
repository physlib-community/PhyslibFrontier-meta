"""The Core bridge: trailers, review states, and the accept guard."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from arena_runtime import ArenaRuntime, frontier_brief
from board import Board
from frontier_core import CoreUnavailable, FrontierChanges, GerritCore, _record, open_core, trailers
from workers import WorkerError


def change(**fields):
    base = dict(number=7, url='https://core.example/c/7', subject='Add the challenge', status='open', sha='a' * 40,
                updated='2026-12-02T00:00:00Z', owner='agent', votes={},
                message='Add the challenge\n\nTask: goal\nGoal: g1\nArena-Claim: w1\nChange-Id: I1\n')
    return _record(**{**base, **fields})


class FakeCore:
    kind = 'gerrit'
    upload = {'kind': 'gerrit', 'url': 'https://core.example/', 'git': 'https://core.example/a/PhyslibFrontier',
              'ref': 'refs/for/main', 'branch': 'main'}

    def __init__(self, records):
        self.records = records

    def changes(self):
        if self.records is None:
            raise CoreUnavailable('down')
        return self.records


class FrontierCoreTests(unittest.TestCase):
    def test_trailers_and_review_states(self):
        self.assertEqual(trailers('x\n\nGoal: g1\nArena-Claim: w1\n'), {'Goal': 'g1', 'Arena-Claim': 'w1'})
        self.assertEqual(change()['review'], 'in-review')
        passed = {'Security-Check': 1, 'Verified': 1, 'Code-Review': 1}
        self.assertEqual(change(votes=passed)['review'], 'passed')
        self.assertEqual(change(votes={**passed, 'Verified': -1})['review'], 'blocked')
        self.assertEqual(change(votes=passed, status='merged')['review'], 'merged')
        record = change(files=['Goals/g1/Evidence/Challenge.lean', 'PhyslibFrontier/Basic.lean'])
        self.assertEqual((record['goal_id'], record['claim'], record['evidence_files']),
                         ('g1', 'w1', ['Goals/g1/Evidence/Challenge.lean']))

    def test_specifications(self):
        self.assertIsInstance(open_core('gerrit:https://core.example/'), GerritCore)
        self.assertEqual(open_core('github:owner/repo').upload['git'], 'https://github.com/owner/repo.git')
        for bad in ('gerrit:ftp://core.example', 'github:not a repo', 'local:/tmp'):
            with self.assertRaises(ValueError):
                open_core(bad)

    def test_outage_keeps_the_last_record(self):
        core = FakeCore([change()])
        changes = FrontierChanges(core, refresh_seconds=0)
        self.assertEqual(changes.by_claim()['w1']['number'], 7)
        core.records = None
        feed = changes.feed()
        self.assertFalse(feed['core']['available'])
        self.assertEqual(len(feed['changes']), 1)

    def test_accept_waits_for_the_merge(self):
        with tempfile.TemporaryDirectory() as folder:
            core = FakeCore([change()])
            arena = ArenaRuntime(Board(Path(folder) / 'board.sqlite3'), frontier_changes=FrontierChanges(core, refresh_seconds=0))
            payload = {'goal_id': 'g1', 'revision': 1, 'worker_id': 'w1', 'decision': 'accept'}
            with self.assertRaises(WorkerError) as refused:
                arena._require_merged_change(payload)
            self.assertEqual(refused.exception.status, 409)
            core.records = [change(status='merged')]
            arena._require_merged_change(payload)
            arena._require_merged_change({**payload, 'decision': 'request-changes'})
            self.assertIn('Goal: g1', frontier_brief(arena.frontier_upload('g1')))
            self.assertEqual(arena.frontier_upload('g1', 'w1')['trailers'][-1], 'Arena-Claim: w1')


if __name__ == '__main__':
    unittest.main()
