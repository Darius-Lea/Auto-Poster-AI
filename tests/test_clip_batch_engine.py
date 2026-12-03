"""Four-clip planner and real adapter subprocess tests (no model downloads)."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from features.clip_studio import clip_studio as studio
from features.clip_studio.engine import clip_engine as engine


class BatchPlannerTests(unittest.TestCase):
    def test_cardinality_before_score_avoids_greedy_overlap(self):
        windows = [dict(s=0, e=20, score=200)]
        windows += [dict(s=i * 10, e=(i + 1) * 10, score=i) for i in range(4)]
        selected = engine.select_batch_windows(windows, 4)
        self.assertEqual([30, 20, 10, 0], [c['s'] for c in selected])

    def test_four_distinct_natural_moments(self):
        words = [
            dict(w='Result.' if i == 8 else 'test', s=(p * 12 + i), e=(p * 12 + i + 0.7))
            for p in range(4) for i in range(9)
        ]
        selected, best = engine.pick_window(words, 15, batch_count=4)
        self.assertEqual(len(selected), 4)
        ordered = sorted(selected, key=lambda c: c['s'])
        self.assertTrue(all(a['e'] <= b['s'] for a, b in zip(ordered, ordered[1:])))
        self.assertTrue(all(c['span'][-1]['w'] == 'Result.' for c in selected))
        legacy, _ = engine.pick_window(words, 15)
        self.assertLessEqual(len(legacy), 3)


class BatchAdapterTests(unittest.TestCase):
    def test_one_planner_and_shared_transcript_with_contiguous_successes(self):
        with tempfile.TemporaryDirectory() as workspace:
            root = Path(workspace)
            src = root / 'source.mp4'
            src.touch()
            fixture = root / 'fixture_engine.py'
            fixture.write_text("""
import json, os, sys
from pathlib import Path
def arg(k):
    return sys.argv[sys.argv.index(k) + 1]
assert os.environ['CLIP_STUDIO_LOCAL_ONLY'] == 'true'
assert Path(sys.argv[1]).is_file()
out = Path(arg('--out'))
with Path(sys.argv[1]).with_suffix('.calls').open('a') as log:
    if '--batch-plan' in sys.argv:
        log.write('plan\\n')
        out.write_text(json.dumps({
           'windows': [{'start': x, 'end': x+14} for x in (0, 14, 28, 42)],
           'words': [{'w':'one shared transcript', 's':0, 'e':56}]
        }))
    else:
        start, end = float(arg('--start')), float(arg('--end'))
        log.write('render:' + str(start) + '\\n')
        assert '--exact-window' in sys.argv
        assert 'one shared transcript' in Path(arg('--transcript-file')).read_text()
        status = 'fail' if start == 14 else 'pass'
        out.write_bytes(b'fixture-video')
        out.with_suffix('.srt').write_text('captions')
        out.with_suffix('.transcript.json').write_text('transcript')
        out.with_suffix('.build.json').write_text(json.dumps({
            'qa_gate': {'status': status}, 'moment': {'start': start, 'end': end}
        }))
""")
            with patch.object(studio, 'ENGINE_PY', str(fixture)):
                clips = studio.render_clip_batch(str(src), {'duration': 15}, str(root / 'out'), timeout=20)
            self.assertEqual(src.with_suffix('.calls').read_text().splitlines(),
                             ['plan', 'render:0.0', 'render:14.0', 'render:28.0', 'render:42.0'])
            self.assertEqual([0, 28, 42], [c['summary']['moment']['start'] for c in clips])
            self.assertEqual(['1', '2', '3'], sorted(p.name for p in (root / 'out').iterdir()))
            for i, clip in enumerate(clips, 1):
                for key in ('clip', 'srt', 'transcript', 'build_json'):
                    self.assertEqual(Path(clip[key]).parent, root / 'out' / str(i))
                    self.assertTrue(Path(clip[key]).is_file())

    def test_remote_sources_and_invalid_version_counts_rejected(self):
        with patch.object(studio, '_launch_engine', side_effect=AssertionError('engine started')):
            with self.assertRaisesRegex(studio.ClipStudioError, 'already imported'):
                studio.render_clip_batch('https://example.test/sample.mp4', {}, '.')
            for inval in (0, 5, False, '4'):
                with self.assertRaisesRegex(studio.ClipStudioError, 'one and four'):
                    studio.render_clip_batch('sample.mp4', {}, '.', count=inval)


if __name__ == '__main__':
    unittest.main()
