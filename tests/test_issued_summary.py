import csv
from decimal import Decimal
from pathlib import Path

import pytest

from conformal_batch_audit.cli import main


HEADER = ' Operating Date ,Feeder ID,Model Version,Reading ID,Actual MW,Low MW,High MW,Unused\n'
TIMED_HEADER = HEADER.rstrip('\n') + ', Target Time \n'


def summarize(batch: Path, output: Path, *extra: str,
              groups: str = ' operating date, Feeder ID ,MODEL VERSION ') -> int:
    return main([
        'summarize-intervals', '--batch', str(batch), '--output', str(output), '--unit', 'MW',
        '--actual-column', ' Actual MW ', '--lower-column', 'LOW MW', '--upper-column', 'High MW',
        '--group-by', groups, '--id-column', ' reading ID ', *extra,
    ])


def test_decimal_comma_workbook_feeds_both_issued_reports(tmp_path, capsys):
    batch = tmp_path / 'chiller.csv'
    review = tmp_path / 'review.csv'
    weekly = tmp_path / 'weekly.csv'
    batch.write_text(
        'Operating Date;Feeder ID;Model Version;Reading ID;Actual MW;Low MW;High MW;Target Time\n'
        '2026-11-02;CH-01;v3;0001;308,25;298,0;310,0;2026-11-02T05:00\n'
        '2026-11-03;CH-01;v3;0002;314,50;298,0;310,0;2026-11-03T13:00\n',
        encoding='utf-8',
    )
    assert main([
        'review-intervals', '--batch', str(batch), '--output', str(review), '--unit', 'MW',
        '--actual-column', 'Actual MW', '--lower-column', 'Low MW', '--upper-column', 'High MW',
        '--time-column', 'Target Time', '--decimal-comma-csv',
    ]) == 0
    assert '4.50 MW above the upper limit' in capsys.readouterr().out
    with review.open(encoding='utf-8-sig', newline='') as file:
        covered, miss = csv.DictReader(file)
    assert covered['Direction'] == 'Covered'
    assert miss['Actual MW'] == '314,50'
    assert miss['Amount outside interval (MW)'] == '4.50'

    assert summarize(batch, weekly, '--by-week', '--decimal-comma-csv') == 0
    with weekly.open(encoding='utf-8-sig', newline='') as file:
        row, = csv.DictReader(file)
    assert (row['Week starting'], row['Forecasts covered'], row['Total forecasts']) == ('2026-11-02', '1', '2')
    assert row['Largest miss record key (Reading ID)'] == '0002'


def test_day_first_reads_slash_dates_in_both_issued_reports(tmp_path):
    batch = tmp_path / 'issued.csv'
    review = tmp_path / 'review.csv'
    daily = tmp_path / 'daily.csv'
    batch.write_text(
        TIMED_HEADER +
        '07/09/2026,0007,v2,0001,41,33,40,,07/09/2026 00:00\n'
        '2026-09-07,0007,v2,0002,42,33,40,,2026-09-07T01:00\n'
        '13/09/2026,0007,v2,0003,40,33,40,,13/09/2026 08:00\n',
        encoding='utf-8',
    )

    assert main([
        'review-intervals', '--batch', str(batch), '--output', str(review), '--unit', 'MW',
        '--actual-column', 'Actual MW', '--lower-column', 'Low MW', '--upper-column', 'High MW',
        '--time-column', 'Target Time', '--day-first',
    ]) == 0
    with review.open(encoding='utf-8-sig', newline='') as file:
        assert [row['Review time'] for row in csv.DictReader(file)] == [
            '2026-09-07T00:00:00', '2026-09-07T01:00:00', '2026-09-13T08:00:00',
        ]

    assert summarize(batch, daily, '--day-first', '--time-column', 'Target Time', '--interval-minutes', '60') == 0
    with daily.open(encoding='utf-8-sig', newline='') as file:
        rows = list(csv.DictReader(file))
    assert [(row['Operating Date'], row['Total forecasts'], row['Longest miss run (minutes)']) for row in rows] == [
        ('2026-09-07', '2', '120'), ('2026-09-13', '1', ''),
    ]


def test_by_week_keeps_overnight_runs_and_splits_monday_boundary(tmp_path):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'weekly.csv'
    batch.write_text(
        TIMED_HEADER +
        '2026-09-12,0007,v2,0001,41,33,40,,2026-09-12T23:00\n'
        '2026-09-13,0007,v2,0002,42,33,40,,2026-09-13T00:00\n'
        '2026-09-13,0007,v2,0003,43,33,40,,2026-09-13T01:00\n'
        '2026-09-13,0007,v2,0004,41,33,40,,2026-09-13T22:00\n'
        '2026-09-13,0007,v2,0005,41,33,40,,2026-09-13T23:00\n'
        '2026-09-14,0007,v2,0006,41,33,40,,2026-09-14T00:00\n'
        '2026-09-14,0007,v2,0007,41,33,40,,2026-09-14T01:00\n',
        encoding='utf-8',
    )

    assert summarize(batch, output, '--by-week', '--time-column', 'Target Time', '--interval-minutes', '60') == 0
    with output.open(encoding='utf-8-sig', newline='') as file:
        reader = csv.DictReader(file)
        assert reader.fieldnames[:3] == ['Week starting', 'Feeder ID', 'Model Version']
        rows = list(reader)
    assert [(row['Week starting'], row['Total forecasts'], row['Longest miss run (minutes)'],
             row['First run key (Reading ID)'], row['Last run key (Reading ID)']) for row in rows] == [
        ('2026-09-07', '5', '180', '0001', '0003'),
        ('2026-09-14', '2', '120', '0006', '0007'),
    ]


def test_by_week_groups_arrival_timestamps_by_their_local_monday(tmp_path):
    batch = tmp_path / 'arrivals.csv'
    output = tmp_path / 'weekly.csv'
    batch.write_text(
        'Arrival Local,Triage Acuity,Reading ID,Actual MW,Low MW,High MW\n'
        '2026-12-06T23:55:00-08:00,3,0001,67,20,60\n'
        '2026-12-07T00:05:00-08:00,3,0002,60,20,60\n'
        '2026-12-07T07:20:00,3,0003,31,20,60\n',
        encoding='utf-8',
    )

    assert summarize(batch, output, '--by-week', groups='Arrival Local,Triage Acuity') == 0
    with output.open(encoding='utf-8-sig', newline='') as file:
        rows = list(csv.DictReader(file))
    assert [(row['Week starting'], row['Triage Acuity'], row['Forecasts covered'], row['Total forecasts'],
             row['Largest miss record key (Reading ID)']) for row in rows] == [
        ('2026-11-30', '3', '0', '1', '0001'), ('2026-12-07', '3', '2', '2', ''),
    ]


def test_include_miss_rate_reports_both_directions_in_csv_and_markdown(tmp_path, capsys):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'weekly.csv'
    markdown = tmp_path / 'weekly.md'
    batch.write_text(
        HEADER + '2026-11-30,F07,v2,0001,20,20,60,\n'
        '2026-12-01,F07,v2,0002,18,20,60,\n'
        '2026-12-02,F07,v2,0003,65,20,60,\n',
        encoding='utf-8',
    )

    assert summarize(batch, output, '--by-week', '--include-miss-rate') == 0
    with output.open(encoding='utf-8-sig', newline='') as file:
        row, = csv.DictReader(file)
    assert (row['Coverage (%)'], row['Miss rate (%)']) == ('33.33', '66.67')
    assert 'Overall miss rate: 66.67% (2/3 forecasts).' in capsys.readouterr().out

    assert summarize(batch, markdown, '--by-week', '--include-miss-rate', '--format', 'markdown') == 0
    report = markdown.read_text(encoding='utf-8')
    assert 'Overall miss rate: 66.67% (2/3 forecasts).' in report
    assert '| Forecasts covered | Miss rate | Below lower limit | Above upper limit |' in report
    assert '| 1/3 (33.33%) | 66.67% | 1 | 1 |' in report


def test_csv_counts_by_operating_day_feeder_and_model(tmp_path, capsys):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'daily.csv'
    batch.write_text(
        '\n' + HEADER +
        '9/11/2026,0007,v2,000041,"1,250",1200,1250,\n'
        '2026-09-11,0007,v1,C-10,1200,1200,1250,\n'
        '\n'
        '2026/09/11,0007,v2,000042,1194.75,1200,1250,\n'
        '2026-09-09,0007,v2,F-92,1251.1,1200,1250,\n'
        '2026-09-11,0007,v2,000043,"1,255.25",1200,1250,\n'
        '2026-09-11,0008,v2,Other,1208,1200,1250,\n', encoding='utf-8-sig',
    )

    assert summarize(batch, output) == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed[0] == 'Original interval coverage: 50.0% (3/6 forecasts) across 4 groups.'
    assert Path(printed[1].removeprefix('Wrote ').removesuffix('.')) == output
    assert output.read_bytes().startswith(b'\xef\xbb\xbf')
    with output.open(encoding='utf-8-sig', newline='') as file:
        header, *rows = csv.reader(file)

    assert header == ['Operating Date', 'Feeder ID', 'Model Version', 'Hours covered', 'Total hours',
                      'Coverage (%)', 'Below lower limit', 'Above upper limit',
                      'Largest miss (MW, negative below, positive above)',
                      'Largest miss record key (Reading ID)']
    # 1250 is at the endpoint. The two misses tie: 1200 - 1194.75 = 1255.25 - 1250 = 5.25.
    assert [row[:5] for row in rows] == [
        ['2026-09-11', '0007', 'v2', '1', '3'], ['2026-09-11', '0007', 'v1', '1', '1'],
        ['2026-09-09', '0007', 'v2', '0', '1'], ['2026-09-11', '0008', 'v2', '1', '1'],
    ]
    assert float(rows[0][5]) == pytest.approx(100 / 3, abs=0.01)
    assert rows[0][6:8] == ['1', '1']
    assert Decimal(rows[0][8]) == Decimal('-5.25')
    assert rows[0][9] == '000042'
    assert rows[1][6:] == rows[3][6:] == ['0', '0', '', '']
    assert rows[2][6:8] == ['0', '1']
    assert Decimal(rows[2][8]) == Decimal('1.1')
    assert rows[2][9] == 'F-92'


def test_markdown_keeps_shared_keys_and_settings_above_table(tmp_path):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'daily.md'
    batch.write_text(HEADER + '2026-09-09,F|07,v_2,<first>,40.5,33,40,\n'
                     '2026-09-10,F|07,v_2,0002,32.75,33,40,\n'
                     '2026-09-11,F|07,v_2,0001,33,33,40,\n', encoding='utf-8')

    assert summarize(batch, output, '--format', 'markdown') == 0
    preamble, table = output.read_text(encoding='utf-8').split('\n| ', 1)
    assert preamble.splitlines()[0] == 'Original interval coverage: 33.3% (1/3 forecasts) across 3 groups.'
    assert 'Source file is issued.csv. Endpoints count as covered.' in preamble
    assert 'Actual MW' in preamble and 'Low MW' in preamble and 'High MW' in preamble
    assert r'Feeder ID = F\|07' in preamble and r'Model Version = v\_2' in preamble
    assert table.startswith('Operating Date | Hours covered | Below lower limit | Above upper limit | '
                            'Largest miss (MW) | Largest miss record key (Reading ID) |\n')
    assert '| 2026-09-09 | 0/1 (0.00%) | 0 | 1 | 0.5 above | &lt;first&gt; |' in table
    assert '| 2026-09-10 | 0/1 (0.00%) | 1 | 0 | 0.25 below | 0002 |' in table
    assert '| 2026-09-11 | 1/1 (100.00%) | 0 | 0 |  |  |' in table


@pytest.mark.parametrize('timed', [False, True])
def test_csv_omits_empty_miss_columns(tmp_path, capsys, timed):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'daily.csv'
    if timed:
        batch.write_text(TIMED_HEADER + '2026-09-09,0007,v2,0001,40,33,40,,2026-09-09T12:00Z\n',
                         encoding='utf-8')
        options = ('--time-column', 'Target Time', '--interval-minutes', '60')
        covered, total = 'Forecasts covered', 'Total forecasts'
    else:
        batch.write_text(HEADER + '2026-09-09,0007,v2,0001,40,33,40,\n', encoding='utf-8')
        options = ()
        covered, total = 'Hours covered', 'Total hours'

    assert summarize(batch, output, *options, groups='Operating Date') == 0
    assert capsys.readouterr().out.splitlines()[0] == 'Original interval coverage: 100.0% (1/1 forecast) across 1 group.'
    with output.open(encoding='utf-8-sig', newline='') as file:
        header, row = csv.reader(file)
    assert header == ['Operating Date', covered, total, 'Coverage (%)',
                      'Below lower limit', 'Above upper limit']
    assert row[:3] == ['2026-09-09', '1', '1']
    assert float(row[3]) == 100
    assert row[4:] == ['0', '0']


def test_longest_run_uses_target_order_exact_spacing_and_one_side(tmp_path):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'daily.csv'
    batch.write_text(
        TIMED_HEADER +
        '9/10/2026,0007,v2,000013,1254,1200,1250,,9/10/2026 1:00 PM\n'
        '2026-09-10,0008,v2,000008,1250,1200,1250,,2026-09-10T13:00Z\n'
        '2026/09/10,0007,v2,000080,1252,1200,1250,,2026/09/10 08:00\n'
        '2026-09-10,0007,v2,000100,1196,1200,1250,,2026-09-10T10:00\n'
        '2026-09-10,0007,v2,000110,1197,1200,1250,,2026-09-10T11:00\n'
        '2026-09-10,0007,v2,000120,1252,1200,1250,,2026-09-10T12:30\n'
        '\n'
        '2026-09-10,0007,v2,000094,1194,1200,1250,,2026-09-10T09:30\n'
        '2026-09-10,0007,v2,000130,"1,200",1200,1250,,2026-09-10T13:30\n'
        '2026-09-10,0007,v2,000090,"1,250",1200,1250,,2026-09-10T09:00\n'
        '2026-09-10,0007,v2,000012,1251,1200,1250,,2026-09-10T12:00\n'
        '2026-09-10,0007,v2,000083,1253,1200,1250,,2026-09-10T08:30\n'
        '2026-09-10,0007,v2,000113,1195,1200,1250,,2026-09-10T11:30\n'
        '2026-09-10,0009,v2,000009,1199,1200,1250,,2026-09-10T13:00\n',
        encoding='utf-8-sig',
    )

    assert summarize(batch, output, '--time-column', ' TARGET time ', '--interval-minutes', '30') == 0
    with output.open(encoding='utf-8-sig', newline='') as file:
        header, *rows = csv.reader(file)

    assert header == [
        'Operating Date', 'Feeder ID', 'Model Version', 'Forecasts covered', 'Total forecasts',
        'Coverage (%)', 'Below lower limit', 'Above upper limit',
        'Largest miss (MW, negative below, positive above)', 'Largest miss record key (Reading ID)',
        'Longest miss run (minutes)', 'Run direction', 'First run key (Reading ID)', 'Last run key (Reading ID)',
    ]
    # Below-limit hits split into two two-sample runs at the 10:00 to 11:00 gap.
    # Above-limit hits from noon through 13:00 cover three 30-minute samples.
    assert rows[0][:5] == ['2026-09-10', '0007', 'v2', '2', '11']
    assert float(rows[0][5]) == pytest.approx(200 / 11, abs=0.01)
    assert rows[0][6:] == ['4', '5', '-6', '000094', '90', 'Above upper limit', '000012', '000013']
    assert rows[1][:5] == ['2026-09-10', '0008', 'v2', '1', '1']
    assert rows[1][6:] == ['0', '0', '', '', '', '', '', '']
    assert rows[2][:5] == ['2026-09-10', '0009', 'v2', '0', '1']
    assert rows[2][6:] == ['1', '0', '-1', '000009', '30', 'Below lower limit', '000009', '000009']


@pytest.mark.parametrize(('minutes', 'run'), [
    ('60', '2 h below | 00001 | 00002'),
    ('30', '30 min below | 00001 | 00001'),
])
def test_markdown_run_tie_uses_earliest_instant_across_utc_offsets(tmp_path, minutes, run):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'daily.md'
    batch.write_text(
        TIMED_HEADER +
        '2026-11-01,0007,v2,00004,45,33,40,,2026-11-01T11:30Z\n'
        '2026-11-01,0007,v2,00005,44,33,40,,2026-11-01T12:30Z\n'
        '2026-11-01,0007,v2,00003,33,33,40,,2026-11-01T10:30Z\n'
        '11/1/2026,0007,v2,00001,32,33,40,,2026-11-01T01:30-07:00\n'
        '2026/11/01,0007,v2,00002,32,33,40,,2026-11-01T01:30-08:00\n',
        encoding='utf-8',
    )

    assert summarize(batch, output, '--format', 'markdown', '--time-column', 'Target Time',
                     '--interval-minutes', minutes) == 0
    preamble, table = output.read_text(encoding='utf-8').split('\n| ', 1)
    assert 'Target Time' in preamble and f'{minutes} minutes' in preamble
    assert 'Feeder ID = 0007' in preamble and 'Model Version = v2' in preamble
    assert table.startswith(
        'Operating Date | Forecasts covered | Below lower limit | Above upper limit | Largest miss (MW) | '
        'Largest miss record key (Reading ID) | Longest miss run | First run key (Reading ID) | '
        'Last run key (Reading ID) |\n'
    )
    # The repeated local time represents 08:30Z then 09:30Z. The earliest run wins a tie at either interval.
    assert f'| 2026-11-01 | 1/5 (20.00%) | 2 | 2 | 5 above | 00004 | {run} |' in table


def test_signoff_week_keeps_a_run_across_local_midnight(tmp_path):
    batch = Path(__file__).resolve().parents[1] / 'examples' / 'synthetic-signoff-week.csv'
    output = tmp_path / 'runs.csv'
    options = [
        'summarize-intervals', '--batch', str(batch), '--output', str(output), '--unit', 'MW',
        '--id-column', 'forecast_id', '--actual-column', 'meter_mw', '--lower-column', 'p05_mw',
        '--upper-column', 'p95_mw', '--time-column', 'target_utc', '--interval-minutes', '60',
    ]
    assert main(options + ['--group-by', 'week_start,feeder_id,model_version']) == 0
    with output.open(encoding='utf-8-sig', newline='') as file:
        weekly = next(row for row in csv.DictReader(file)
                      if (row['feeder_id'], row['model_version']) == ('B071', 'r3.1'))
    assert weekly['week_start'] == '2026-11-30'
    # Three upper-limit misses from 21:00 through 23:00 and three from 00:00 through 02:00.
    assert weekly['Longest miss run (minutes)'] == '360'
    assert weekly['Run direction'] == 'Above upper limit'
    assert weekly['First run key (forecast_id)'] == 'B071-20261204-2100-r3.1'
    assert weekly['Last run key (forecast_id)'] == 'B071-20261205-0200-r3.1'

    assert main(options + ['--group-by', 'trade_date,feeder_id,model_version', '--overwrite-output']) == 0
    with output.open(encoding='utf-8-sig', newline='') as file:
        daily = {row['trade_date']: row['Longest miss run (minutes)'] for row in csv.DictReader(file)
                 if (row['feeder_id'], row['model_version']) == ('B071', 'r3.1')}
    assert daily['2026-12-04'] == daily['2026-12-05'] == '180'


@pytest.mark.parametrize(('options', 'problem'), [
    (('--time-column', 'Target Time'), '--time-column and --interval-minutes must be supplied together'),
    (('--interval-minutes', '60'), '--time-column and --interval-minutes must be supplied together'),
    (('--time-column', 'Target Time', '--interval-minutes', '0'),
     '--interval-minutes must be a positive whole number of minutes'),
])
def test_run_options_require_time_and_positive_spacing(tmp_path, capsys, options, problem):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'daily.csv'
    batch.write_text(TIMED_HEADER + '2026-09-10,0007,v2,0001,41,33,40,,2026-09-10T13:00Z\n',
                     encoding='utf-8')

    with pytest.raises(SystemExit) as error:
        summarize(batch, output, *options)
    assert error.value.code == 2
    assert problem in capsys.readouterr().err
    assert not output.exists()


@pytest.mark.parametrize(('time', 'problem', 'fix'), [
    ('2026-09-10 25:00', 'invalid target time', 'include a clock time'),
    ('2026-09-10', 'invalid target time', 'include a clock time'),
    ('2026-09-10T20:00Z', 'duplicate target time', 'keep one row per target time'),
    ('2026-09-10T21:00', 'mixed local and offset times', 'use offsets for all times'),
    ('', 'missing value', 'enter a value'),
])
def test_invalid_run_time_names_file_line_column_and_fix(tmp_path, capsys, time, problem, fix):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'daily.csv'
    batch.write_text(
        TIMED_HEADER +
        '2026-09-10,0007,v2,0001,41,33,40,,2026-09-10T13:00-07:00\n'
        '\n'
        f'2026-09-10,0007,v2,0002,41,33,40,,{time}\n',
        encoding='utf-8',
    )

    with pytest.raises(SystemExit) as error:
        summarize(batch, output, '--time-column', 'Target Time', '--interval-minutes', '60')
    assert error.value.code == 2
    captured = capsys.readouterr()
    assert not captured.out
    location = f"{batch}: line 4, column 'target time'"
    assert location in captured.err
    message = captured.err.split(location, 1)[1]
    assert problem in message
    assert fix in message
    assert not output.exists()


@pytest.mark.parametrize(('row', 'column', 'fix'), [
    ('31/09/2026,0007,v2,0001,35,33,40,', 'operating date', 'YYYY-MM-DD'),
    pytest.param('13/12/2026,0007,v2,0001,35,33,40,', 'operating date',
                 'convert day-first dates to YYYY-MM-DD', id='day_first_operating_date'),
    ('2026-09-09,,v2,0001,35,33,40,', 'feeder id', 'enter a value'),
    ('2026-09-09,0007,v2,,35,33,40,', 'reading id', 'enter a value'),
    ('2026-09-09,0007,v2,0001,"1,25",33,40,', 'actual mw', 'thousands grouping'),
    ('2026-09-09,0007,v2,0001,35,40,33,', 'high mw', 'correct the limits'),
])
def test_invalid_group_input_names_file_line_column_and_fix(tmp_path, capsys, row, column, fix):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'daily.csv'
    batch.write_text(HEADER + '\n' + row + '\n', encoding='utf-8')
    output.write_text('Previous report\n', encoding='utf-8')

    with pytest.raises(SystemExit) as error:
        summarize(batch, output, '--overwrite-output')
    assert error.value.code == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert f"{batch}: line 3, column '{column}'" in captured.err
    assert fix in captured.err
    assert output.read_text(encoding='utf-8') == 'Previous report\n'


@pytest.mark.parametrize(('groups', 'problem'), [
    ('operating date,unknown', "line 1, column 'unknown': missing required column"),
    ('operating date,,feeder id', '--group-by needs a comma-separated list'),
    ('operating date,FEEDER ID,feeder id', '--group-by needs distinct columns'),
])
def test_invalid_group_column_selection(tmp_path, capsys, groups, problem):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'daily.csv'
    batch.write_text(HEADER + '2026-09-09,0007,v2,0001,35,33,40,\n', encoding='utf-8')

    with pytest.raises(SystemExit) as error:
        summarize(batch, output, groups=groups)
    assert error.value.code == 2
    assert problem in capsys.readouterr().err
    assert not output.exists()


def test_decimal_comma_single_row_preserves_quoted_fields_and_exact_header(tmp_path, capsys):
    batch = tmp_path / 'single.csv'
    output = tmp_path / 'review.csv'
    batch.write_bytes((
        '\r\n'
        'timestamp;y;lower;upper;Model Version;model_version;Model;Forecast ID;Notes;;\r\n'
        '2026-11-02T05:00Z; 314,5;298;310;draft;released;;  0008;'
        '"Caf\u00e9; ""night""\r\nshift";;\r\n'
    ).encode('utf-8-sig'))

    assert main(['review-intervals', '--batch', str(batch), '--output', str(output),
                 '--unit', 'kW', '--decimal-comma-csv']) == 0
    printed = capsys.readouterr().out
    assert '4.5 kW above the upper limit at 2026-11-02T05:00:00Z (model released).' in printed
    assert 'Model column: model_version.' in printed
    with output.open(encoding='utf-8-sig', newline='') as file:
        row, = csv.DictReader(file)
    assert row['Forecast ID'] == '  0008'
    assert row['Notes'] == 'Caf\u00e9; "night"\r\nshift'
    assert row['y'] == ' 314,5'
    assert row['Amount outside interval (kW)'] == '4.5'


@pytest.mark.parametrize(('actual', 'reason'), [
    ('1.234', "invalid decimal-comma value '1.234'"),
    ('1\u202f234,50', 'omit thousands separators'),
    ('', 'missing value'),
])
def test_decimal_comma_rejects_unclear_or_empty_numbers(tmp_path, capsys, actual, reason):
    batch = tmp_path / 'bad.csv'
    output = tmp_path / 'report.csv'
    batch.write_bytes((
        'timestamp;y;lower;upper\r\n'
        f'2026-11-02T05:00Z;{actual};0;1000\r\n'
    ).encode('utf-8-sig'))
    output.write_bytes(b'prior report')

    with pytest.raises(SystemExit) as error:
        main(['review-intervals', '--batch', str(batch), '--output', str(output),
              '--unit', 'kW', '--decimal-comma-csv', '--overwrite-output'])
    assert error.value.code == 2
    message = capsys.readouterr().err
    assert f"{batch}: line 2, column 'y':" in message
    assert reason in message
    assert output.read_bytes() == b'prior report'


def test_decimal_comma_conflicting_model_aliases_require_explicit_header(tmp_path, capsys):
    batch = tmp_path / 'conflict.csv'
    output = tmp_path / 'report.csv'
    batch.write_bytes((
        'timestamp;y;lower;upper;Model;Model Version\r\n'
        '2026-11-02T05:00Z;312,4;298;310;draft;released\r\n'
    ).encode('utf-8-sig'))
    options = ['review-intervals', '--batch', str(batch), '--output', str(output),
               '--unit', 'kW', '--decimal-comma-csv']

    with pytest.raises(SystemExit) as error:
        main(options)
    assert error.value.code == 2
    assert "columns 5 ('Model'), 6 ('Model Version'): multiple headers match model_version" in capsys.readouterr().err
    assert not output.exists()
    assert main([*options, '--model-column', 'Model Version']) == 0
    assert '2.4 kW above the upper limit at 2026-11-02T05:00:00Z (model released).' in capsys.readouterr().out
