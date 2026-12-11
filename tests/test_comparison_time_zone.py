import csv

import pytest

from conformal_batch_audit.cli import main


HEADER = 'feeder_id,timestamp,model_version,y,lower,upper,forecast_id\n'
RELEASE = ('--old-version', 'old', '--new-version', 'new', '--id-column', 'forecast_id')
CLOCK = ('--peak-hours', '01:00-03:00', '--time-zone', 'America/Toronto')


def signoff(batch, roster, output, *clock):
    return main(['compare-intervals', '--batch', str(batch), '--unit', 'L/s',
                 '--roster', str(roster), '--output', str(output), *RELEASE, *clock])


def test_iana_peak_selects_both_fall_back_occurrences_and_uses_utc_keys(tmp_path, capsys):
    batch, roster, output = (tmp_path / name for name in ('week.csv', 'roster.csv', 'signoff.csv'))
    batch_content = (
        HEADER
        + 'Pump Ø7,2026-10-31T05:00Z,old,48,46,50,001\n'
        + 'Pump Ø7,2026-10-31T05:00Z,new,48,46,47,002\n'
        + 'Pump Ø7,2026-11-01T01:00-04:00,old,48,46,50,003\n'
        + 'Pump Ø7,2026-11-01T01:00-04:00,new,48,46,47,004\n'
        + 'Pump Ø7,2026-11-01T01:00-05:00,old,54,52,56,005\n'
        + 'Pump Ø7,2026-11-01T01:00-05:00,new,54,55.5,56,006\n'
        + 'Pump Ø7,2026-11-01T08:00Z,old,48,46,50,007\n'
        + 'Pump Ø7,2026-11-01T08:00Z,new,48,46,47,008\n'
    )
    roster_content = (
        'feeder_id,timestamp\n'
        'Pump Ø7,2026-10-31T05:00Z\n'
        'Pump Ø7,2026-11-01T05:00Z\n'
        'Pump Ø7,2026-11-01T06:00Z\n'
        'Pump Ø7,2026-11-01T07:00Z\n'
        'Pump Ø7,2026-11-01T08:00Z\n'
    )
    batch.write_bytes(batch_content.replace('\n', '\r\n').encode('utf-8-sig'))
    roster.write_bytes(roster_content.replace('\n', '\r\n').encode('utf-8-sig'))

    assert signoff(batch, roster, output, *CLOCK) == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed[:2] == [
        'Expected 4 feeder targets. 3 paired, 0 missing one version, 1 missing both versions.',
        'Follow up on 4 targets (1 with missing forecasts, 3 with new misses).',
    ]
    assert 'Included peak hours from 01:00 to 03:00 on America/Toronto. The end time is excluded.' in printed
    with output.open(encoding='utf-8-sig', newline='') as file:
        rows = {row['Target time']: row for row in csv.DictReader(file)}
    assert rows['2026-11-01T05:00:00Z']['New forecast key'] == '004'
    assert rows['2026-11-01T06:00:00Z']['New forecast key'] == '006'
    assert rows['2026-11-01T06:00:00Z']['Amount outside (L/s)'] == '1.5'
    assert rows['2026-11-01T07:00:00Z']['Result'] == 'Missing both forecasts'
    assert '2026-11-01T08:00:00Z' not in rows
    assert all(row['Feeder ID'] == 'Pump Ø7' for row in rows.values())


@pytest.mark.parametrize(('timestamp', 'message'), [
    ('', "column 'timestamp': missing value"),
    ('2026-11-01T01:00', '--time-zone needs target times with explicit offsets'),
])
def test_iana_peak_fails_on_missing_or_offset_free_target(tmp_path, capsys, timestamp, message):
    batch, roster, output = (tmp_path / name for name in ('week.csv', 'roster.csv', 'signoff.csv'))
    batch.write_text(HEADER + f'PS-014,{timestamp},old,48,46,50,001\n', encoding='utf-8')
    roster.write_text('feeder_id,timestamp\nPS-014,2026-11-01T05:00Z\n', encoding='utf-8')
    output.write_text('Prior report\n', encoding='utf-8')

    with pytest.raises(SystemExit) as error:
        signoff(batch, roster, output, *CLOCK, '--overwrite-output')
    assert error.value.code == 2
    assert message in capsys.readouterr().err
    assert output.read_text(encoding='utf-8') == 'Prior report\n'


@pytest.mark.parametrize(('options', 'message'), [
    (('--time-zone', 'America/Nowhere'), 'unknown or unavailable IANA time zone'),
    (('--time-zone', '../America/Toronto'), 'unknown or unavailable IANA time zone'),
    (('--time-zone', 'America/Toronto', '--utc-offset=-04:00'), 'not allowed with argument --time-zone'),
])
def test_iana_peak_rejects_invalid_clock_configuration(tmp_path, capsys, options, message):
    batch, roster, output = (tmp_path / name for name in ('week.csv', 'roster.csv', 'signoff.csv'))
    with pytest.raises(SystemExit) as error:
        signoff(batch, roster, output, '--peak-hours', '01:00-03:00', *options)
    assert error.value.code == 2
    assert message in capsys.readouterr().err
    assert not output.exists()


def test_iana_peak_requires_peak_hours(tmp_path, capsys):
    batch, roster, output = (tmp_path / name for name in ('week.csv', 'roster.csv', 'signoff.csv'))
    with pytest.raises(SystemExit) as error:
        signoff(batch, roster, output, '--time-zone', 'America/Toronto')
    assert error.value.code == 2
    assert '--time-zone needs --peak-hours' in capsys.readouterr().err
    assert not output.exists()


def test_iana_peak_handles_target_outside_the_local_datetime_range(tmp_path, capsys):
    batch, roster, output = (tmp_path / name for name in ('week.csv', 'roster.csv', 'signoff.csv'))
    batch.write_text(HEADER + 'PS-014,9999-12-31T23:59Z,old,48,46,50,001\n', encoding='utf-8')
    roster.write_text('feeder_id,timestamp\nPS-014,2026-11-01T05:00Z\n', encoding='utf-8')
    with pytest.raises(SystemExit) as error:
        signoff(batch, roster, output, '--peak-hours', '01:00-03:00', '--time-zone', 'Pacific/Kiritimati')
    assert error.value.code == 2
    result = capsys.readouterr()
    assert f"{batch}: line 2, column 'timestamp'" in result.err
    assert 'outside the supported local time range' in result.err
    assert not output.exists()
