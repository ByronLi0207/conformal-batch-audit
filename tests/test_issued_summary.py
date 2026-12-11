import csv
from decimal import Decimal
from pathlib import Path

import pytest

from conformal_batch_audit.cli import main


HEADER = ' Operating Date ,Feeder ID,Model Version,Reading ID,Actual MW,Low MW,High MW,Unused\n'


def summarize(batch: Path, output: Path, *extra: str,
              groups: str = ' operating date, Feeder ID ,MODEL VERSION ') -> int:
    return main([
        'summarize-intervals', '--batch', str(batch), '--output', str(output), '--unit', 'MW',
        '--actual-column', ' Actual MW ', '--lower-column', 'LOW MW', '--upper-column', 'High MW',
        '--group-by', groups, '--id-column', ' reading ID ', *extra,
    ])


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
                      'Coverage (%)', 'Below lower limit', 'Above upper limit', 'Largest miss (MW)',
                      'Largest miss record key (Reading ID)']
    # 1250 is at the endpoint. The two misses tie: 1200 - 1194.75 = 1255.25 - 1250 = 5.25.
    assert [row[:5] for row in rows] == [
        ['2026-09-11', '0007', 'v2', '1', '3'], ['2026-09-11', '0007', 'v1', '1', '1'],
        ['2026-09-09', '0007', 'v2', '0', '1'], ['2026-09-11', '0008', 'v2', '1', '1'],
    ]
    assert float(rows[0][5]) == pytest.approx(100 / 3, abs=0.01)
    assert rows[0][6:8] == ['1', '1']
    assert Decimal(rows[0][8]) == Decimal('5.25')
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


def test_csv_omits_both_empty_worst_miss_columns(tmp_path, capsys):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'daily.csv'
    batch.write_text(HEADER + '2026-09-09,0007,v2,0001,40,33,40,\n', encoding='utf-8')

    assert summarize(batch, output, groups='Operating Date') == 0
    assert capsys.readouterr().out.splitlines()[0] == 'Original interval coverage: 100.0% (1/1 forecast) across 1 group.'
    with output.open(encoding='utf-8-sig', newline='') as file:
        header, row = csv.reader(file)
    assert header == ['Operating Date', 'Hours covered', 'Total hours', 'Coverage (%)',
                      'Below lower limit', 'Above upper limit']
    assert row[:3] == ['2026-09-09', '1', '1']
    assert float(row[3]) == 100
    assert row[4:] == ['0', '0']


@pytest.mark.parametrize(('row', 'column', 'fix'), [
    ('31/09/2026,0007,v2,0001,35,33,40,', 'operating date', 'YYYY-MM-DD'),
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
