"""Replay recorded tool facts; judge replies are injected, never paid model calls."""
import copy
import json
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from types import SimpleNamespace

import checks

FACTS = json.loads((Path(__file__).parent / 'examples/capegraniteconnection.com-20261028T174922Z/facts.json').read_text())


def all_pass():
    return [{'name': n, 'status': 'pass', 'evidence': 'injected test reply'} for n in checks.REPORT_CHECKS]


def broken_cases():
    edits = [
        ('title', ('home', 'title'), ''),
        ('canonical', ('home', 'canonical'), ''),
        ('sitemap', ('crawlers', 'sitemap', 'url_count'), 0),
        ('real_404', ('404', 'status'), 200),
        ('description', ('home', 'description'), ''),
        ('og', ('home', 'og', 'og:image'), ''),
        ('json_ld', ('home', 'json_ld_types'), ['INVALID_JSON_LD']),
        ('lang', ('home', 'lang'), ''),
        ('icons', ('home', 'apple_touch_icon'), False),
        ('robots_ai', ('crawlers', 'robots', 'ai_bots_blocked'), ['GPTBot']),
        ('llms_txt', ('crawlers', 'llms', '/llms.txt', 'ok'), False),
    ]
    for name, path, value in edits:
        facts = copy.deepcopy(FACTS)
        node = facts
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value
        yield name, facts


class GroundingTest(unittest.TestCase):
    def test_recorded_good_run_still_passes(self):
        self.assertEqual(checks.fact_problems(all_pass(), FACTS), [])
        fresh = json.loads((Path(__file__).parent / "examples/capegraniteconnection.com-20261211-facts-only/facts.json").read_text())
        self.assertEqual(checks.fact_problems(all_pass(), fresh), [])

    def test_each_false_pass_is_rejected(self):
        for name, facts in broken_cases():
            with self.subTest(check=name):
                self.assertTrue(any(name in p for p in checks.fact_problems(all_pass(), facts)))

    def test_blocking_failure_cannot_be_downgraded_to_warning(self):
        for name, facts in broken_cases():
            rows = all_pass()
            rows[checks.REPORT_CHECKS.index(name)]['status'] = 'warn'
            problems = checks.fact_problems(rows, facts)
            with self.subTest(check=name):
                self.assertEqual(bool(problems), name in checks.BLOCKING or name == "json_ld")

    def test_correct_failures_are_accepted(self):
        for name, facts in broken_cases():
            rows = all_pass()
            rows[checks.REPORT_CHECKS.index(name)]['status'] = 'fail'
            with self.subTest(check=name):
                self.assertEqual(checks.fact_problems(rows, facts), [])

    def test_missing_tool_fact_is_not_a_pass(self):
        for key in ('home', 'crawlers', '404'):
            facts = copy.deepcopy(FACTS)
            del facts[key]
            with self.subTest(tool=key):
                self.assertTrue(checks.fact_problems(all_pass(), facts))

    def test_title_and_description_boundaries(self):
        for field, lengths in [('title', (9, 10, 65, 66)), ('description', (49, 50, 160, 161))]:
            for length in lengths:
                facts = copy.deepcopy(FACTS)
                facts['home'][field] = 'x' * length
                with self.subTest(field=field, length=length):
                    self.assertEqual(bool(checks.fact_problems(all_pass(), facts)), length in (lengths[0], lengths[-1]))

    def test_invalid_json_ld_must_fail_not_warn(self):
        facts = copy.deepcopy(FACTS)
        facts['home']['json_ld_types'] = ['INVALID_JSON_LD']
        rows = all_pass()
        rows[checks.REPORT_CHECKS.index('json_ld')]['status'] = 'warn'
        self.assertTrue(checks.fact_problems(rows, facts))

    def test_failed_sitemap_request_cannot_pass_with_stale_count(self):
        facts = copy.deepcopy(FACTS)
        facts['crawlers']['sitemap']['status'] = 500
        self.assertTrue(checks.fact_problems(all_pass(), facts))

    def test_missing_robots_response_does_not_mean_no_blocks(self):
        facts = copy.deepcopy(FACTS)
        facts['crawlers']['robots']['status'] = 0
        facts['crawlers']['robots']['exists'] = False
        self.assertTrue(checks.fact_problems(all_pass(), facts))


class PublicationTest(unittest.TestCase):
    def test_altered_publisher_arguments_never_write(self):
        import tempfile
        import gate
        expected = dict(site='capegraniteconnection.com', verdict='blocked', markdown='# Verified blocked report')
        with tempfile.TemporaryDirectory() as tmp, patch.object(gate, 'OUT', Path(tmp)), \
             patch.object(gate, '_PUBLICATION', expected, create=True):
            for key, value in [('site', 'different.test'), ('verdict', 'ready'), ('markdown', '# Ready')]:
                with self.subTest(field=key), self.assertRaises(ValueError):
                    gate.save_report(**{**expected, key: value})
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_exact_validated_payload_is_written(self):
        import tempfile
        import gate
        expected = dict(site='capegraniteconnection.com', verdict='blocked', markdown='# Verified blocked report')
        with tempfile.TemporaryDirectory() as tmp, patch.object(gate, 'OUT', Path(tmp)), \
             patch.object(gate, '_PUBLICATION', expected, create=True), patch.object(gate, '_SITE', FACTS):
            gate.save_report(**expected)
            output = list(Path(tmp).iterdir())
            self.assertEqual(len(output), 1)
            self.assertEqual((output[0] / 'report.md').read_text(), expected['markdown'])
            self.assertEqual(json.loads((output[0] / 'facts.json').read_text())['verdict'], 'blocked')


class RunGroundingTest(unittest.TestCase):
    def test_consistent_ready_warning_and_blocked_reach_publisher(self):
        import gate
        cases = [(FACTS, all_pass(), 'ready', 0)]
        for name, facts in broken_cases():
            rows = all_pass()
            rows[checks.REPORT_CHECKS.index(name)]['status'] = 'fail'
            blocking = name in checks.BLOCKING
            cases.append((facts, rows, 'blocked' if blocking else 'ready_with_warnings', 2 if blocking else 0))
        for facts, rows, verdict, expected in cases:
            report = gate.GoLiveReport(site='capegraniteconnection.com', verdict=verdict,
                                       checks=rows, summary='Injected consistent reply.')
            agent = MagicMock()
            agent.return_value.__enter__.return_value.run.return_value = SimpleNamespace(run_id='offline', text='stub')
            def collect(*args):
                gate._SITE.update(copy.deepcopy(facts))
            with self.subTest(verdict=verdict, rows=rows), patch.object(gate, 'Agent', agent), \
                 patch.object(gate, 'register_tool_manifests'), patch.object(gate, '_collect', side_effect=collect), \
                 patch.object(gate, 'judge_facts', return_value=SimpleNamespace(output=report)):
                self.assertEqual(gate.run('capegraniteconnection.com', 'yes', None), expected)
                self.assertEqual(agent.call_count, 2, 'consistent reports must still reach publisher')

    def test_false_ready_stops_before_publisher(self):
        import gate
        for name, facts in broken_cases():
            report = gate.GoLiveReport(site='capegraniteconnection.com', verdict='ready',
                                       checks=all_pass(), summary='Injected false-ready reply.')
            agent = MagicMock()
            agent.return_value.__enter__.return_value.run.return_value = SimpleNamespace(run_id='offline', text='stub investigator')
            def collect(*args):
                gate._SITE.update(copy.deepcopy(facts))
            with self.subTest(check=name), patch.object(gate, 'Agent', agent), \
                 patch.object(gate, 'register_tool_manifests'), patch.object(gate, '_collect', side_effect=collect), \
                 patch.object(gate, 'judge_facts', return_value=SimpleNamespace(output=report)), \
                 patch.object(gate, 'save_report') as save:
                self.assertEqual(gate.run('capegraniteconnection.com', 'yes', None), 3)
                self.assertEqual(agent.call_count, 1, 'publisher must not be constructed')
                self.assertEqual(gate._PUBLICATION, {}, 'rejected runs must clear any earlier publish payload')
                save.assert_not_called()


if __name__ == '__main__':
    unittest.main()
