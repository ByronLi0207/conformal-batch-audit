import csv
from decimal import Decimal
from pathlib import Path
import re

import pytest

from conformal_batch_audit.cli import main


HEADER = ' Feeder ID ,Model Version,Target Hour,Actual MW,Low MW,High MW,Unused\n'


def compare(batch: Path, output: Path, *extra: str) -> int:
    return main([
        'compare-intervals', '--batch', str(batch), '--output', str(output), '--unit', 'MW',
        '--feeder-column', ' feeder id ', '--model-column', 'MODEL VERSION', '--time-column', 'Target Hour',
        '--actual-column', ' Actual MW ', '--lower-column', 'LOW MW', '--upper-column', 'High MW', *extra,
    ])


def test_peak_comparison_pairs_across_timestamp_forms_and_keeps_source_keys(tmp_path, capsys):
    batch, output = tmp_path / 'week.csv', tmp_path / 'peak.csv'
    batch.write_text(
        '\n' + HEADER +
        '0007,v2,2026-09-11T23:00:00Z,"1,250",1242,1250,\n'
        '0007,v1,2026-09-11T16:00:00-07:00,1250,1245,1249,\n'
        '\n'
        '0007,v2,9/12/2026 01:30+00:00,1240,1238,1244,\n'
        '0007,v1,2026/09/11 18:30-07:00,1240,1239,1241,\n'
        '0012,v1,2026-09-11T23:00Z,38.5,32,40,\n'
        '0012,v2,2026-09-11T23:00Z,38.50,34,38,\n'
        '0012,v2,2026-09-12T01:30Z,40,37,42,\n'
        '0008,v1,2026-09-12T01:30Z,40,38,42,\n'
        '0007,v1,2026-09-12T04:00Z,1250,1245,1255,\n'
        '0007,v2,2026-09-12T04:00Z,1250,1245,1255,\n', encoding='utf-8-sig',
    )

    assert compare(batch, output, '--peak-hours', '16:00-21:00', '--utc-offset=-07:00') == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed[0] == 'Compared 3 paired samples across 2 feeders.'
    assert 'Nominal coverage is 90%.' in '\n'.join(printed)
    assert 'Excluded 2 forecasts with no matching version.' in printed
    assert Path(printed[-1].removeprefix('Wrote ').removesuffix('.')) == output
    assert output.read_bytes().startswith(b'\xef\xbb\xbf')
    with output.open(encoding='utf-8-sig', newline='') as file:
        header, *rows = csv.reader(file)
    assert header == ['Feeder ID', 'Model version', 'Paired samples', 'Coverage (%)', 'Mean width (MW)']
    actual = {(feeder, version): (int(n), float(rate), Decimal(width)) for feeder, version, n, rate, width in rows}
    # 0007 widths are (8+6)/2 for v2 and (4+2)/2 for v1. The 1250 endpoint is covered only by v2.
    # Both 0012 widths are measured at 16:00. The 38.5 actual exceeds v2's 38 upper limit.
    assert actual == {
        ('0007', 'v2'): (2, 100, Decimal(7)), ('0007', 'v1'): (2, 50, Decimal(3)),
        ('0012', 'v2'): (1, 0, Decimal(4)), ('0012', 'v1'): (1, 100, Decimal(8)),
    }

    assert compare(batch, output, '--overwrite-output') == 0
    assert capsys.readouterr().out.splitlines()[0] == 'Compared 4 paired samples across 2 feeders.'


def test_local_peak_can_cross_midnight_and_markdown_shows_settings(tmp_path):
    batch, output = tmp_path / 'week.csv', tmp_path / 'peak.md'
    batch.write_text(HEADER +
                     'F|07,v_1,9/11/2026 11:00 PM,12,8,10,\n'
                     'F|07,v_2,2026-09-11 23:00,12,8,16,\n'
                     'F|07,v_1,2026-09-12T00:30,12,12,16,\n'
                     'F|07,v_2,2026-09-12T00:30,12,5,13,\n'
                     'F|07,v_1,2026-09-12T01:00,12,12,16,\n'
                     'F|07,v_2,2026-09-12T01:00,12,5,13,\n', encoding='utf-8')

    assert compare(batch, output, '--peak-hours', '23:00-01:00', '--format', 'markdown', '--coverage', '0.8') == 0
    text = output.read_text(encoding='utf-8')
    assert text.startswith('Compared 2 paired samples across 1 feeder.\n')
    assert 'Source file is week.csv. Nominal coverage is 80%.' in text
    assert 'Included peak hours from 23:00 to 01:00 on the input clock. The end time is excluded.' in text
    assert r'| F\|07 | v\_1 | 2 | 1/2 (50.00%) | 3 |' in text
    assert r'| F\|07 | v\_2 | 2 | 2/2 (100.00%) | 8 |' in text


def test_peak_pair_details_keep_original_keys_and_both_kinds_of_missing_version(tmp_path, capsys):
    batch, output = tmp_path / 'week.csv', tmp_path / 'details.csv'
    batch.write_text(
        '\n' + HEADER.rstrip('\n') + ', Forecast ID \n'
        '0007,r3.2,9/12/2026 00:00+00:00,"1,250",1246,1249,,café-002\n'
        '0007,r3.1,2026-09-11T16:00-08:00,1250,1245,1250,,000001\n'
        '\n'
        '0007,r3.1,2026-09-12T01:00Z,31,32,40,,000003\n'
        '0007,r3.2,2026-09-12T02:00Z,32,31,40,, 000004 \n'
        '0007,r3.1,2026-09-12T05:00Z,40,38,42,,000005\n'
        '0007,r3.2,2026-09-12T05:00Z,40,38,42,,000006\n',
        encoding='utf-8-sig',
    )

    assert compare(batch, output, '--id-column', ' FORECAST id ',
                   '--peak-hours', '16:00-21:00', '--utc-offset=-08:00') == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed[0] == 'Reviewed 3 feeder targets. 1 paired and 2 missing a version.'
    assert 'Source file is week.csv. Nominal coverage is 90%. Endpoints count as covered.' in printed
    assert 'Included peak hours from 16:00 to 21:00 on UTC-08:00. The end time is excluded.' in printed
    assert 'Forecast keys come from Forecast ID. Interval unit is MW. Target times use UTC.' in printed
    assert Path(printed[-1].removeprefix('Wrote ').removesuffix('.')) == output
    assert output.read_bytes().startswith(b'\xef\xbb\xbf')
    with output.open(encoding='utf-8-sig', newline='') as file:
        header, *rows = csv.reader(file)

    assert header == ['Feeder ID', 'Target time', 'Forecast key 1', 'Result for r3.1',
                      'Forecast key 2', 'Result for r3.2', 'Missing version']
    # 1250 equals the first upper limit and exceeds the second by 1 MW.
    # At 17:00 only r3.1 issued a forecast, with the actual 1 MW below its lower limit.
    # At 18:00 only r3.2 issued a forecast, with the actual between 31 and 40.
    # 05:00 UTC is 21:00 on the peak clock and is outside the half-open range.
    assert rows == [
        ['0007', '2026-09-12T00:00:00Z', '000001', 'Covered', 'café-002', 'Above upper limit', ''],
        ['0007', '2026-09-12T01:00:00Z', '000003', 'Below lower limit', '', 'No forecast', 'r3.2'],
        ['0007', '2026-09-12T02:00:00Z', '', 'No forecast', ' 000004 ', 'Covered', 'r3.1'],
    ]


def test_pair_details_keep_a_peak_with_no_pairs_and_skip_the_empty_key_column(tmp_path, capsys):
    batch, output = tmp_path / 'week.csv', tmp_path / 'details.md'
    batch.write_text(HEADER + 'F|07,v_1,9/11/2026 4:00 PM,12,8,10,\n'
                     'F|07,v_2,2026-09-11T21:00,12,8,14,\n', encoding='utf-8')

    assert compare(batch, output, '--id-column', 'Feeder ID', '--peak-hours', '16:00-21:00',
                   '--coverage', '0.8', '--format', 'markdown') == 0
    assert capsys.readouterr().out.splitlines()[0] == 'Reviewed 1 feeder target. 0 paired and 1 missing a version.'
    text = output.read_text(encoding='utf-8')
    assert 'Nominal coverage is 80%.' in text
    assert 'Forecast keys come from Feeder ID. Interval unit is MW. Target times use the input clock.' in text
    assert r'| Feeder ID | Target time | Forecast key 1 | Result for v\_1 | Result for v\_2 | Missing version |' in text
    assert r'| F\|07 | 2026-09-11T16:00:00 | F\|07 | Above upper limit | No forecast | v\_2 |' in text

    with pytest.raises(SystemExit) as error:
        compare(batch, output, '--id-column', 'Feeder ID', '--peak-hours', '22:00-23:00', '--overwrite-output')
    assert error.value.code == 2
    assert f"{batch}: line 2, column 'target hour': no targets" in capsys.readouterr().err
    assert output.read_text(encoding='utf-8') == text


def test_pair_details_require_keys_and_omit_missing_version_column_for_complete_pairs(tmp_path, capsys):
    batch, output = tmp_path / 'week.csv', tmp_path / 'details.csv'
    text = (HEADER + 'F07,v1,2026-09-11T16:00,12,8,10,A1\n'
            'F07,v2,2026-09-11T16:00,12,8,14,\n')
    batch.write_text(text, encoding='utf-8')

    for column, line, fix in [('ID', 1, 'Rename or add'), ('Unused', 3, 'enter a value')]:
        with pytest.raises(SystemExit) as error:
            compare(batch, output, '--id-column', column)
        assert error.value.code == 2
        message = capsys.readouterr().err
        assert f'{batch}: line {line}, column {column.lower()!r}' in message
        assert fix in message
        assert not output.exists()

    batch.write_text(text[:-1] + 'B1\n', encoding='utf-8')
    assert compare(batch, output, '--id-column', 'Unused') == 0
    with output.open(encoding='utf-8-sig', newline='') as file:
        header, row = csv.reader(file)
    assert header == ['Feeder ID', 'Target time', 'Forecast key 1', 'Result for v1',
                      'Forecast key 2', 'Result for v2']
    assert row == ['F07', '2026-09-11T16:00:00', 'A1', 'Above upper limit', 'B1', 'Covered']


@pytest.mark.parametrize(('rows', 'line', 'column', 'fix'), [
    (['F07,v1,2026-09-11T23:00Z,12,8,10,', 'F07,v1,2026-09-11T16:00-07:00,12,8,10,'],
     3, 'target hour', 'keep one issued interval'),
    (['F07,v1,2026-09-11T23:00Z,12,8,10,', 'F07,v2,2026-09-11T23:00Z,13,8,14,'],
     3, 'actual mw', 'correct the actual value or target time'),
    (['F07,v1,2026-09-11T23:00Z,12,8,10,', 'F07,v2,2026-09-11T23:00,12,8,14,'],
     3, 'target hour', 'use one convention'),
    (['F07,v1,9/11/2026,12,8,10,'], 2, 'target hour', 'include a clock time'),
    pytest.param(['F07,v1,13/12/2026 16:00,12,8,10,'], 2, 'target hour',
                 'convert day-first dates to YYYY-MM-DD', id='day_first_target_time'),
    (['F07,v1,2026-09-11T23:00Z,12,8,10,'], 2, 'model version', 'include both versions'),
    (['F07,v1,2026-09-11T23:00Z,12,8,10,', 'F07,v2,2026-09-11T22:00Z,12,8,14,'],
     2, 'target hour', 'check that both versions share target times'),
    (['F07,v1,2026-09-11T23:00Z,12,8,10,', 'F07,v2,2026-09-11T23:00Z,12,8,14,',
      'F07,v3,2026-09-11T23:00Z,12,8,14,'], 4, 'model version', 'export only the two versions'),
    (['F07,v1,2026-09-11T22:00Z,12,8,10,', 'F07,v2,2026-09-11T22:00Z,12,8,14,',
      'F07,v1,2026-09-11T23:00Z,12,8,10,', 'F07 ,v2,2026-09-11T23:00Z,12,8,14,'],
     5, 'feeder id', 'remove leading and trailing whitespace'),
    (['F07,v1,2026-09-11T22:00Z,12,8,10,', 'F07,v2,2026-09-11T22:00Z,12,8,14,',
      'F07,v1,2026-09-11T23:00Z,12,8,10,', 'F07," v2",2026-09-11T23:00Z,12,8,14,'],
     5, 'model version', 'remove leading and trailing whitespace'),
])
def test_bad_comparison_rows_name_file_line_column_and_fix(tmp_path, capsys, rows, line, column, fix):
    batch, output = tmp_path / 'week.csv', tmp_path / 'peak.csv'
    batch.write_text(HEADER + '\n'.join(rows) + '\n', encoding='utf-8')
    output.write_text('Prior report\n', encoding='utf-8')

    with pytest.raises(SystemExit) as error:
        compare(batch, output, '--overwrite-output')
    assert error.value.code == 2
    result = capsys.readouterr()
    assert not result.out
    assert f"{batch}: line {line}, column {column!r}" in result.err
    assert fix in result.err
    assert output.read_text(encoding='utf-8') == 'Prior report\n'


@pytest.mark.parametrize(('suffix', 'options', 'message'), [
    ('Z', ['--peak-hours', '16:00-21:00'], 'supply --utc-offset'),
    ('', ['--peak-hours', '16:00-21:00', '--utc-offset=-07:00'], 'drop --utc-offset or add offsets'),
    ('Z', ['--utc-offset=-07:00'], '--utc-offset needs --peak-hours'),
    ('Z', ['--peak-hours', '4PM-9PM'], '--peak-hours needs two 24-hour times'),
    ('Z', ['--peak-hours', '16:00-16:00'], '--peak-hours needs different start and end times'),
    ('Z', ['--peak-hours', '16:00-21:00', '--utc-offset=-25:00'], '--utc-offset needs a signed offset'),
])
def test_invalid_peak_options(tmp_path, capsys, suffix, options, message):
    batch, output = tmp_path / 'week.csv', tmp_path / 'peak.csv'
    batch.write_text(HEADER +
                     f'F07,v1,2026-09-11T23:00{suffix},12,8,10,\n'
                     f'F07,v2,2026-09-11T23:00{suffix},12,8,14,\n', encoding='utf-8')

    with pytest.raises(SystemExit) as error:
        compare(batch, output, *options)
    assert error.value.code == 2
    assert message in capsys.readouterr().err
    assert not output.exists()


SIGNOFF_HEADER = HEADER.rstrip('\n') + ', Forecast ID \n'
SIGNOFF_OPTIONS = ('--old-version', 'old', '--new-version', 'new', '--id-column', 'Forecast ID')
SIGNOFF_PEAK = ('--peak-hours', '16:00-21:00', '--utc-offset=-08:00')


def test_signoff_joins_the_roster_and_sorts_only_dispatch_rows(tmp_path, capsys):
    batch, roster, output = (tmp_path / name for name in ('week.csv', 'roster.csv', 'dispatch.csv'))
    batch.write_text(
        '\n' + SIGNOFF_HEADER +
        '0007,new,2026-09-12T00:00Z,1250,1243,1248,,café-001\n'
        '0007,old,2026-09-11T16:00-08:00,"1,250",1246,1250,,000001\n'
        '\n'
        '0007,old,2026/09/12 00:30Z,100,98,101,,000002\n'
        '0007,new,2026-09-12T00:30Z,100,104,106,,N2\n'
        '0007,old,2026-09-12T01:00Z,100,101,103,,O3\n'
        '0007,new,2026-09-12T01:00Z,100,99,100,,N3\n'
        '0012,old,2026-09-12T01:30Z,30,31,34,,O4\n'
        '0012,new,2026-09-12T01:30Z,30,31,34,,N4\n'
        '0012,old,2026-09-12T02:00Z,20,19,20,,O5\n'
        '0012,new,2026-09-12T02:00Z,20,20,24,,N5\n'
        '0012,trial,2026-09-12T02:00Z,20,20,24,,X5\n'
        '0012,old,2026-09-12T02:30Z,10,9,10,,O6\n'
        '0012,new,2026-09-12T02:30Z,10,12,14,,N6\n'
        '0007,old,2026-09-12T03:00Z,12,11,13,, O7 \n'
        '0007,new,2026-09-12T03:30Z,13,12,14,,N8\n'
        '0007,new,2026-09-12T04:30Z,13,12,14,,Unscheduled\n'
        '0007,new,2026-09-12T05:00Z,13,12,14,,EndOfPeak\n', encoding='utf-8-sig',
    )
    roster.write_text(
        '\n Circuit , Scheduled at \n'
        '0099,9/12/2026 04:30+00:00\n'
        '0007,9/11/2026 16:00-08:00\n'
        '0007,2026-09-12T00:30Z\n'
        '0007,2026-09-12T01:00Z\n'
        '\n'
        '0012,2026-09-12T01:30Z\n'
        '0012,2026-09-12T02:00Z\n'
        '0012,2026-09-12T02:30Z\n'
        '0007,2026-09-12T03:00Z\n'
        '0007,2026-09-12T03:30Z\n'
        '0007,2026-09-12T04:00Z\n'
        '0007,2026-09-12T05:00Z\n', encoding='utf-8-sig',
    )

    assert compare(batch, output, *SIGNOFF_OPTIONS, *SIGNOFF_PEAK, '--roster', str(roster),
                   '--roster-feeder-column', ' CIRCUIT ', '--roster-time-column', 'scheduled AT') == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed[:2] == [
        'Expected 10 feeder targets. 6 paired, 2 missing one version, 2 missing both versions.',
        'Follow up on 7 targets (4 with missing forecasts, 3 with new misses).',
    ]
    # Sum the six widths by hand. Old covers rows 1, 2, 5 and 6; new covers rows 3 and 5.
    assert 'old 4/6 covered (66.67%)' in printed[2]
    assert 'new 2/6 covered (33.33%)' in printed[2]
    assert [float(width) for width in re.findall(r'mean width ([\d.]+) MW', printed[2])] == pytest.approx([14/6, 17/6])
    assert 'Feeder 0007 paired forecasts show old 2/3 covered' in printed[3]
    assert 'Feeder 0012 paired forecasts show old 2/3 covered' in printed[4]
    assert printed[5] == 'Feeder 0099 has no pairs for coverage or mean width.'
    assert 'Skipped 1 forecast row for other versions.' in printed
    assert 'Skipped 1 forecast target outside the selected roster.' in printed
    assert Path(printed[-1].removeprefix('Wrote ').removesuffix('.')) == output
    assert output.read_bytes().startswith(b'\xef\xbb\xbf')
    with output.open(encoding='utf-8-sig', newline='') as file:
        header, *rows = csv.reader(file)
    assert header == ['Feeder ID', 'Target time', 'Result', 'Old forecast key', 'New forecast key',
                      'Actual (MW)', 'Breached limit (MW)', 'Amount outside (MW)']
    assert rows == [
        ['0007', '2026-09-12T04:00:00Z', 'Missing both forecasts', '', '', '', '', ''],
        ['0099', '2026-09-12T04:30:00Z', 'Missing both forecasts', '', '', '', '', ''],
        ['0007', '2026-09-12T03:00:00Z', 'Missing new forecast', ' O7 ', '', '12', '', ''],
        ['0007', '2026-09-12T03:30:00Z', 'Missing old forecast', '', 'N8', '13', '', ''],
        ['0007', '2026-09-12T00:30:00Z', 'New miss below lower limit', '000002', 'N2', '100', '104', '4'],
        ['0007', '2026-09-12T00:00:00Z', 'New miss above upper limit', '000001', 'café-001', '1250', '1248', '2'],
        ['0012', '2026-09-12T02:30:00Z', 'New miss below lower limit', 'O6', 'N6', '10', '12', '2'],
    ]


def test_signoff_day_first_matches_slash_and_iso_targets(tmp_path, capsys):
    batch, roster, output = (tmp_path / name for name in ('week.csv', 'roster.csv', 'dispatch.md'))
    batch.write_text(
        SIGNOFF_HEADER + 'H07,old,03/11/2026 18:00,70,62,75,,O1\n'
        'H07,new,03/11/2026 18:00,70,64,68,,N1\n'
        'H07,old,05/11/2026 18:00,72,65,77,,O2\n'
        'H07,new,05/11/2026 18:00,72,68,75,,N2\n', encoding='utf-8',
    )
    roster.write_text(
        'Feeder ID,Target Hour\nH07,2026-11-03T18:00\nH07,05/11/2026 18:00\n', encoding='utf-8',
    )

    assert compare(batch, output, *SIGNOFF_OPTIONS, '--roster', str(roster),
                   '--day-first', '--format', 'markdown') == 0
    printed = capsys.readouterr().out
    assert 'Expected 2 feeder targets. 2 paired, 0 missing one version, 0 missing both versions.' in printed
    assert 'old 2/2 covered (100.00%), mean width 12.5 MW and new 1/2 covered (50.00%)' in printed
    report = output.read_text(encoding='utf-8')
    setting = 'Slash dates with the year last use day/month/year.'
    assert setting in printed
    assert setting in report
    assert '| H07 | 2026-11-03T18:00:00 | New miss above upper limit | O1 | N1 | 70 | 68 | 2 |' in report


def test_day_first_signoff_keeps_exact_headers_and_utc_leap_day_key(tmp_path, capsys):
    batch, roster, output = (tmp_path / name for name in ('week.csv', 'roster.csv', 'dispatch.csv'))
    batch.write_text(
        SIGNOFF_HEADER.rstrip('\n') + ',timestamp\r\n'
        'H07,old,29/02/2024 23:30-01:00,"1,250",1236,1250,,000017,2024-02-29T00:30Z\r\n'
        'H07,new,2024-03-01T00:30Z,1250,1238,1248,,café-018,2024-02-29T00:30Z\r\n',
        encoding='utf-8-sig',
    )
    roster.write_text(
        'Feeder ID,Scheduled Slot,timestamp\r\nH07,01/03/2024 01:30+01:00,2024-03-01T01:30Z\r\n',
        encoding='utf-8-sig',
    )

    assert compare(batch, output, *SIGNOFF_OPTIONS, '--day-first', '--roster', str(roster),
                   '--roster-time-column', 'Scheduled Slot') == 0
    printed = capsys.readouterr().out
    assert 'Expected 1 feeder target. 1 paired, 0 missing one version, 0 missing both versions.' in printed
    assert 'old 1/1 covered (100.00%), mean width 14 MW and new 0/1 covered (0.00%), mean width 10 MW.' in printed
    with output.open(encoding='utf-8-sig', newline='') as file:
        _, *rows = csv.reader(file)
    assert rows == [['H07', '2024-03-01T00:30:00Z', 'New miss above upper limit', '000017', 'café-018',
                     '1250', '1248', '2']]


@pytest.mark.parametrize(('source', 'target', 'actual', 'column', 'reason'), [
    pytest.param('week.csv', '31/11/2026 18:00', '70', 'target hour',
                 'invalid target time', id='invalid-forecast-date'),
    pytest.param('roster.csv', '29/02/2026 18:00', '70', 'target hour',
                 'invalid target time', id='invalid-roster-leap-day'),
    pytest.param('roster.csv', '', '70', 'target hour', 'enter a value', id='blank-roster-date'),
    pytest.param('week.csv', '03/11/2026 18:00', '"12,5"', 'actual mw',
                 'invalid thousands grouping', id='decimal-comma-with-day-first'),
])
def test_day_first_signoff_rejects_invalid_input_without_replacing_report(
    tmp_path, capsys, source, target, actual, column, reason,
):
    batch, roster, output = (tmp_path / name for name in ('week.csv', 'roster.csv', 'dispatch.csv'))
    batch_target = target if source == 'week.csv' else '03/11/2026 18:00'
    roster_target = target if source == 'roster.csv' else '2026-11-03T18:00'
    batch.write_text(SIGNOFF_HEADER + f'H07,old,{batch_target},{actual},62,75,,O1\n', encoding='utf-8')
    roster.write_text(f'Feeder ID,Target Hour\nH07,{roster_target}\n', encoding='utf-8')
    output.write_text('Prior report\n', encoding='utf-8')

    with pytest.raises(SystemExit) as error:
        compare(batch, output, *SIGNOFF_OPTIONS, '--day-first', '--roster', str(roster), '--overwrite-output')
    assert error.value.code == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert f"{tmp_path / source}: line 2, column {column!r}" in captured.err
    assert reason in captured.err
    assert output.read_text(encoding='utf-8') == 'Prior report\n'


def test_signoff_without_roster_reports_only_observed_targets_in_markdown(tmp_path):
    batch, output = tmp_path / 'week.csv', tmp_path / 'dispatch.md'
    batch.write_text(SIGNOFF_HEADER + 'F|07,new,9/11/2026 11:00 PM,12,8,14,,N1\n'
                     'F|07,new,2026-09-12T01:00,12,8,14,,Outside\n'
                     'F|07,old,2026-09-12T01:00,12,8,14,,OldOutside\n', encoding='utf-8')
    assert compare(batch, output, *SIGNOFF_OPTIONS, '--peak-hours', '22:00-01:00',
                   '--coverage', '0.8', '--format', 'markdown') == 0
    text = output.read_text(encoding='utf-8')
    assert text.startswith('Observed 1 feeder target. 0 paired, 1 missing one version. '
                           'Targets missing both versions require a roster.')
    assert 'Overall has no pairs for coverage or mean width.' in text
    assert 'Forecast file is week.csv.' in text
    assert 'Old version is old. New version is new. Interval unit is MW. Nominal coverage is 80%.' in text
    assert 'Included peak hours from 22:00 to 01:00 on the input clock. The end time is excluded.' in text
    assert '| Feeder ID | Target time | Result | New forecast key | Actual (MW) |' in text
    assert r'| F\|07 | 2026-09-11T23:00:00 | Missing old forecast | N1 | 12 |' in text


def test_signoff_can_dispatch_a_complete_outage_and_leaves_roster_intact(tmp_path, capsys):
    batch, roster, output = (tmp_path / name for name in ('week.csv', 'roster.csv', 'dispatch.csv'))
    batch.write_text(SIGNOFF_HEADER, encoding='utf-8-sig')
    roster.write_text('Feeder ID,Target Hour\n0007,2026-09-12T04:00Z\n', encoding='utf-8-sig')
    original = roster.read_bytes()
    options = (*SIGNOFF_OPTIONS, *SIGNOFF_PEAK, '--roster', str(roster))
    with pytest.raises(SystemExit) as error:
        compare(batch, roster, *options, '--overwrite-output')
    assert error.value.code == 2
    assert 'output matches an input file' in capsys.readouterr().err
    assert roster.read_bytes() == original

    assert compare(batch, output, *options) == 0
    printed = capsys.readouterr().out.splitlines()
    assert '0 paired, 0 missing one version, 1 missing both versions.' in printed[0]
    assert 'Overall has no pairs for coverage or mean width.' in printed
    with output.open(encoding='utf-8-sig', newline='') as file:
        assert list(csv.reader(file)) == [
            ['Feeder ID', 'Target time', 'Result'],
            ['0007', '2026-09-12T04:00:00Z', 'Missing both forecasts'],
        ]


@pytest.mark.parametrize(('present_version', 'missing_counts', 'result'), [
    ('r3.1', '1 missing one version, 0 missing both versions', 'Missing new forecast'),
    ('r3.2', '1 missing one version, 0 missing both versions', 'Missing old forecast'),
    ('trial', '0 missing one version, 1 missing both versions', 'Missing both forecasts'),
], ids=['old-only', 'new-only', 'other-version-only'])
def test_signoff_with_roster_reports_versions_absent_from_export(
        tmp_path, capsys, present_version, missing_counts, result):
    batch, roster, output = (tmp_path / name for name in ('week.csv', 'roster.csv', 'dispatch.csv'))
    batch.write_text(SIGNOFF_HEADER + f'F07,{present_version},2026-09-11T16:00,12,8,14,,0001\n',
                     encoding='utf-8-sig')
    roster.write_text('Feeder ID,Target Hour\nF07,2026-09-11T16:00\n', encoding='utf-8-sig')

    assert compare(batch, output, '--old-version', 'r3.1', '--new-version', 'r3.2',
                   '--id-column', 'Forecast ID', '--roster', str(roster)) == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed[0] == f'Expected 1 feeder target. 0 paired, {missing_counts}.'
    assert 'Overall has no pairs for coverage or mean width.' in printed
    with output.open(encoding='utf-8-sig', newline='') as file:
        row, = csv.DictReader(file)
    assert row['Result'] == result
    assert row.get('Old forecast key') == ('0001' if present_version == 'r3.1' else None)
    assert row.get('New forecast key') == ('0001' if present_version == 'r3.2' else None)


def test_signoff_with_no_exceptions_exports_a_header_only_csv(tmp_path, capsys):
    batch, output = tmp_path / 'week.csv', tmp_path / 'dispatch.csv'
    batch.write_text(SIGNOFF_HEADER + 'F07,old,2026-09-11T16:00,12,8,12,,O1\n'
                     'F07,new,2026-09-11T16:00,12,12,14,,N1\n', encoding='utf-8')
    assert compare(batch, output, *SIGNOFF_OPTIONS) == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed[1] == 'Follow up on 0 targets (0 with missing forecasts, 0 with new misses).'
    assert 'old 1/1 covered (100.00%), mean width 4 MW and new 1/1 covered (100.00%), mean width 2 MW' in printed[2]
    with output.open(encoding='utf-8-sig', newline='') as file:
        assert list(csv.reader(file)) == [['Feeder ID', 'Target time', 'Result']]


@pytest.mark.parametrize(('roster_text', 'line', 'column', 'fix'), [
    ('Feeder ID,Target Hour\nF07,2026-09-12T00:00Z\nF07,2026-09-11T16:00-08:00\n',
     3, 'target hour', 'keep one roster row per feeder and target time'),
    ('Feeder ID,Target Hour\nF07,2026-09-12T00:00\n', 2, 'target hour', 'use one convention for every row'),
    ('Feeder ID,Target Hour\nF07,2026-09-12\n', 2, 'target hour', 'include a clock time'),
    ('Feeder ID,Target Hour\nF07,2026-09-12T05:00Z\n', 2, 'target hour', 'check the roster times'),
    ('Feeder ID,Start\nF07,2026-09-12T00:00Z\n', 1, 'target hour', 'Rename or add'),
    ('Feeder ID,Target Hour\n,F07\n', 2, 'feeder id', 'enter a value'),
])
def test_signoff_roster_errors_name_the_source_and_leave_the_output_intact(tmp_path, capsys,
                                                                        roster_text, line, column, fix):
    batch, roster, output = (tmp_path / name for name in ('week.csv', 'roster.csv', 'dispatch.csv'))
    batch.write_text(SIGNOFF_HEADER + 'F07,old,2026-09-12T00:00Z,12,8,12,,O1\n'
                     'F07,new,2026-09-12T00:00Z,12,8,14,,N1\n', encoding='utf-8')
    roster.write_text(roster_text, encoding='utf-8-sig')
    output.write_text('Prior report\n', encoding='utf-8')

    with pytest.raises(SystemExit) as error:
        compare(batch, output, *SIGNOFF_OPTIONS, *SIGNOFF_PEAK, '--roster', str(roster), '--overwrite-output')
    assert error.value.code == 2
    result = capsys.readouterr()
    assert not result.out
    assert f'{roster}: line {line}, column {column!r}' in result.err
    assert fix in result.err
    assert output.read_text(encoding='utf-8') == 'Prior report\n'


@pytest.mark.parametrize(('options', 'message'), [
    (('--old-version', 'old'), 'supply both version names'),
    (('--old-version', 'old', '--new-version', 'new'), 'original forecast key column'),
    (('--old-version', 'old', '--new-version', 'old', '--id-column', 'Forecast ID'), 'distinct version names'),
    (('--roster-time-column', 'time'), 'need --roster'),
    (SIGNOFF_OPTIONS + ('--peak-hours', '17:00-20:00'), 'no targets for the selected versions and hours'),
])
def test_signoff_option_errors_are_actionable(tmp_path, capsys, options, message):
    batch, output = tmp_path / 'week.csv', tmp_path / 'dispatch.csv'
    batch.write_text(SIGNOFF_HEADER + 'F07,old,2026-09-11T16:00,12,8,12,,O1\n'
                     'F07,new,2026-09-11T16:00,12,8,14,,N1\n', encoding='utf-8')
    with pytest.raises(SystemExit) as error:
        compare(batch, output, *options)
    assert error.value.code == 2
    assert message in capsys.readouterr().err
    assert not output.exists()


@pytest.mark.parametrize(('old', 'new', 'with_roster', 'messages'), [
    ('v1', 'V2', True, ("--new-version 'V2' matches no rows.", "Did you mean 'v2'?")),
    ('v1', 'v3', False, ("--new-version 'v3' matches no rows.",)),
    ('v0', 'V3', False, ("--old-version 'v0' matches no rows.", "--new-version 'V3' matches no rows.")),
], ids=['case-mismatch', 'typo', 'both-missing'])
def test_signoff_rejects_versions_absent_from_the_forecast_csv(tmp_path, capsys, old, new, with_roster, messages):
    batch, roster, output = (tmp_path / name for name in ('week.csv', 'roster.csv', 'dispatch.csv'))
    batch.write_text(SIGNOFF_HEADER + 'F07,v2,2026-09-11T16:00,12,8,14,,N1\n'
                     'F07,v1,2026-09-11T16:00,12,8,14,,O1\n', encoding='utf-8-sig')
    options = ['--old-version', old, '--new-version', new, '--id-column', 'Forecast ID']
    if with_roster:
        roster.write_text('Feeder ID,Target Hour\nF07,2026-09-11T16:00\n', encoding='utf-8-sig')
        options.extend(('--roster', str(roster), '--overwrite-output'))
        output.write_text('Prior report\n', encoding='utf-8')

    with pytest.raises(SystemExit) as error:
        compare(batch, output, *options)
    assert error.value.code == 2
    result = capsys.readouterr()
    assert not result.out
    assert f"{batch}, column 'Model Version'" in result.err
    assert "Available versions are 'v1', 'v2'." in result.err
    for message in messages:
        assert message in result.err
    if with_roster:
        assert output.read_text(encoding='utf-8') == 'Prior report\n'
    else:
        assert not output.exists()
