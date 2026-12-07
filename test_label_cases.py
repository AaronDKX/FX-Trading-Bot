import unittest
from label_cases import pick_days, append_round


class RoundTests(unittest.TestCase):
    def test_new_round_never_repeats_a_day_already_labelled(self):
        days = [f'202401{d:02d}' for d in range(1, 11)]
        picks = pick_days(days, 5, seed=2, used=set(days[:5]))
        self.assertEqual(sorted(picks), days[5:])

    def test_append_keeps_old_cases_first_and_tags_the_new_round(self):
        old = [{'id': 'a'}, {'id': 'b'}]
        out = append_round(old, [{'id': 'c'}])
        self.assertEqual([c['id'] for c in out], ['a', 'b', 'c'])
        self.assertEqual([c['round'] for c in out], [1, 1, 2])
        self.assertEqual(append_round(out, [{'id': 'd'}])[-1]['round'], 3)


if __name__ == '__main__':
    unittest.main()
