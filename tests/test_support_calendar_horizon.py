"""Declared calendar exceptions must not make a valid service deadline unreachable."""
from datetime import date, timedelta
import unittest

from app.domain.errors import InvalidInput
from app.domain.tenant_support_policy import deadline, validate


class SupportCalendarHorizonTests(unittest.TestCase):
    def weekly_policy(self, closures):
        first = date(2026, 12, 7)  # Monday, the only weekly service day.
        return validate({
            'timezone': 'UTC', 'calendar_version': 2,
            'week': [[[540, 600]]] + [[] for _ in range(6)],
            'exceptions': {(first + timedelta(weeks=i)).isoformat(): [] for i in range(closures)},
            'minutes': {'low': 2400, 'normal': 480, 'high': 120, 'urgent': 60},
        })

    def test_maximum_exceptions_still_reach_the_next_service_day(self):
        policy = self.weekly_policy(60)
        self.assertEqual(deadline(policy, '2026-12-07T09:00:00Z', 'urgent'),
                         '2028-01-31T10:00:00.000000+00:00')

    def test_maximum_sla_after_maximum_closures_counts_all_working_minutes(self):
        policy = self.weekly_policy(60)
        self.assertEqual(deadline(policy, '2026-12-07T09:00:00Z', 'low'),
                         '2028-10-30T10:00:00.000000+00:00')

    def test_one_exception_beyond_old_horizon_does_not_fail(self):
        policy = self.weekly_policy(53)
        self.assertEqual(deadline(policy, '2026-12-07T09:00:00Z', 'urgent'),
                         '2027-12-13T10:00:00.000000+00:00')

    def test_exactly_fifty_two_closed_weeks_keep_the_existing_deadline(self):
        policy = self.weekly_policy(52)
        self.assertEqual(deadline(policy, '2026-12-07T09:00:00Z', 'urgent'),
                         '2027-12-06T10:00:00.000000+00:00')

    def test_sixty_first_exception_is_still_rejected(self):
        with self.assertRaisesRegex(InvalidInput, 'SUPPORT_POLICY_EXCEPTIONS_INVALID'):
            self.weekly_policy(61)

    def test_seventy_two_hour_sla_is_outside_the_accepted_policy(self):
        policy = self.weekly_policy(0)
        with self.assertRaisesRegex(InvalidInput, 'SUPPORT_POLICY_MINUTES_INVALID'):
            validate({**policy, 'minutes': {**policy['minutes'], 'low': 4320}})

    def test_maximum_accepted_sla_with_minimum_weekly_service_without_exceptions(self):
        self.assertEqual(deadline(self.weekly_policy(0), '2026-12-07T09:00:00Z', 'low'),
                         '2027-09-06T10:00:00.000000+00:00')

    def test_legacy_calendar_and_upward_minute_rounding_are_unchanged(self):
        policy = validate({
            'timezone': 'UTC', 'week': [[540, 1020]] * 5 + [None, None],
            'minutes': {'low': 2400, 'normal': 480, 'high': 120, 'urgent': 60},
        })
        self.assertEqual(deadline(policy, '2026-12-04T16:30:01Z', 'urgent'),
                         '2026-12-07T09:31:00.000000+00:00')

    def test_dst_gap_and_fold_still_count_elapsed_working_minutes(self):
        policy = validate({
            'timezone': 'America/New_York', 'week': [None] * 6 + [[60, 240]],
            'minutes': {'low': 2400, 'normal': 480, 'high': 120, 'urgent': 60},
        })
        self.assertEqual(deadline(policy, '2026-03-08T06:30:00Z', 'urgent'),
                         '2026-03-08T07:30:00.000000+00:00')
        self.assertEqual(deadline(policy, '2026-11-01T05:30:00Z', 'urgent'),
                         '2026-11-01T06:30:00.000000+00:00')

    def test_distant_exception_does_not_delay_an_available_service_day(self):
        policy = self.weekly_policy(0)
        policy = validate({**policy, 'exceptions': {'9000-01-01': []}})
        self.assertEqual(deadline(policy, '2026-12-07T09:00:00Z', 'urgent'),
                         '2026-12-07T10:00:00.000000+00:00')


if __name__ == '__main__':
    unittest.main()
