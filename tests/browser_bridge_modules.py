"""Expose the production module exports used by the isolated script harnesses."""


def admin_dependencies(read):
    modules = (
        ('admin-metrics-details.mjs', 'BUCKET_LABELS,GROUP_LABELS,METRICS_MESSAGES,renderMetricsDetails'),
        ('admin-metrics-schedule.mjs', 'renderAnalyticsSchedule,SCHEDULE_ERRORS'),
        ('admin-metrics-history.mjs', 'renderMetricsHistory'),
        ('admin-metrics.mjs', 'renderMetricsDashboard'),
        ('device-operations.mjs', 'renderDeviceOperations'),
    )
    return ''.join(
        'const {' + exports + '}=(()=>{' + read(name) + '\nreturn {' + exports + '};})();\n'
        for name, exports in modules
    )
