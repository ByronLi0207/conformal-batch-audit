import csv
from decimal import Decimal
from pathlib import Path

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


@pytest.mark.parametrize(('rows', 'line', 'column', 'fix'), [
    (['F07,v1,2026-09-11T23:00Z,12,8,10,', 'F07,v1,2026-09-11T16:00-07:00,12,8,10,'],
     3, 'target hour', 'keep one issued interval'),
    (['F07,v1,2026-09-11T23:00Z,12,8,10,', 'F07,v2,2026-09-11T23:00Z,13,8,14,'],
     3, 'actual mw', 'correct the actual value or target time'),
    (['F07,v1,2026-09-11T23:00Z,12,8,10,', 'F07,v2,2026-09-11T23:00,12,8,14,'],
     3, 'target hour', 'use one convention'),
    (['F07,v1,9/11/2026,12,8,10,'], 2, 'target hour', 'include a clock time'),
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
