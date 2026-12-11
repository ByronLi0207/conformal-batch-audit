import csv
from decimal import Decimal
from pathlib import Path

import pytest

from conformal_batch_audit.cli import main


HEADER = 'Target Hour,Actual MW,Low MW,High MW,Model Version,Area ID,Direction\n'


def review(batch: Path, output: Path, *extra: str) -> int:
    return main([
        'review-intervals', '--batch', str(batch), '--output', str(output), '--unit', 'MW',
        '--actual-column', ' Actual MW ', '--lower-column', 'LOW MW', '--upper-column', 'High MW',
        '--time-column', 'Target Hour', '--model-column', 'model version', *extra,
    ])


def test_original_coverage_directions_amounts_and_keys(tmp_path, capsys):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'handoff.csv'
    originals = [
        ['2026-10-19T22:00Z', '1,250.5', '1200', '1250.5', 'v01', '0008', ''],
        ['10/19/2026 7:05', '1179.75', '1200', '1250', 'v01', '0008', 'Below'],
        ['2026-10-19T17:00:00-07:00', '1,295.5', '1200', '1250', 'v02', '0008', ''],
        ['2026/10/20', '1200', '1200', '1250', 'v02', '0009', ''],
        ['2026-10-20T01:00Z', '1295.5', '1200', '1250', 'v03', '0009', ''],
    ]
    headers = [' Target Hour ', ' Actual MW', 'Low MW ', 'High MW', 'Model Version', 'Area ID', 'Direction']
    with batch.open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.writer(file)
        writer.writerow([])
        writer.writerow([*headers, 'Empty note'])
        writer.writerow([*originals[0], '  '])
        writer.writerow([])
        writer.writerows([*row, ''] for row in originals[1:])

    assert review(batch, output) == 0
    printed = capsys.readouterr().out.splitlines()
    # Both endpoint hits count. 1200 - 1179.75 is 20.25, and 1295.5 - 1250 is 45.5.
    assert printed[:3] == [
        'Original interval coverage: 40.0% (2/5 covered).',
        'Outside the interval: 1 below, 2 above.',
        'Largest miss: 45.5 MW above the upper limit at 2026-10-20T00:00:00Z (model v02).',
    ]
    assert printed[3:] == ['Model column: Model Version.', f'Wrote {output}.']
    with output.open(encoding='utf-8-sig', newline='') as file:
        header, *rows = csv.reader(file)
    assert header == [*headers, 'Review time', 'Direction_2', 'Amount outside interval (MW)']
    assert [row[:len(headers)] for row in rows] == originals
    assert [row[-2] for row in rows] == ['Covered', 'Below lower limit', 'Above upper limit',
                                          'Covered', 'Above upper limit']
    assert [Decimal(row[-1]) for row in rows] == list(map(Decimal, ['0', '20.25', '45.5', '0', '45.5']))
    assert [row[-3] for row in rows] == ['2026-10-19T22:00:00Z', '2026-10-19T07:05:00',
                                         '2026-10-20T00:00:00Z', '2026-10-20', '2026-10-20T01:00:00Z']


def test_markdown_has_summary_and_escapes_original_keys(tmp_path, capsys):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'handoff.md'
    batch.write_text(
        HEADER + '2026-10-19,1250,1200,1250,v01,A|B,<test>\n'
        '2026-10-20,1251,1200,1250,v01,A|B,<next>\n', encoding='utf-8',
    )

    assert review(batch, output, '--format', 'markdown') == 0
    printed = capsys.readouterr().out
    assert 'Largest miss: 1 MW above the upper limit at 2026-10-20 (model v01).' in printed
    assert 'Endpoints count as covered.' not in printed
    report = output.read_text(encoding='utf-8')
    assert report.startswith('Original interval coverage: 50.0% (1/2 covered).\n')
    assert 'Endpoints count as covered.' in report
    assert r'Shared input fields are Model Version = v01, Area ID = A\|B.' in report
    assert r'| Target Hour | Direction | Direction\_2 | Amount outside interval (MW) |' in report
    assert '| 2026-10-19 | &lt;test&gt; | Covered | 0 |' in report


def test_review_misses_only_keeps_full_coverage_and_source_keys(tmp_path, capsys):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'work-orders.csv'
    batch.write_text(
        HEADER
        + '2026-10-19T17:00Z,22,18,22,v01,0008,\n'
        + '2026-10-20T17:00Z,24.2,18,22,v01,0009,\n'
        + '2026-10-21T17:00Z,16.75,18,22,v01,0010,\n',
        encoding='utf-8',
    )

    assert review(batch, output, '--misses-only') == 0
    printed = capsys.readouterr().out
    assert 'Original interval coverage: 33.3% (1/3 covered).' in printed
    assert 'Outside the interval: 1 below, 1 above.' in printed
    assert 'Miss rows in report: 2.' in printed
    with output.open(encoding='utf-8-sig', newline='') as file:
        header, *rows = csv.reader(file)
    assert header[-2:] == ['Direction', 'Amount outside interval (MW)']
    assert [(row[5], *row[-2:]) for row in rows] == [
        ('0009', 'Above upper limit', '2.2'),
        ('0010', 'Below lower limit', '1.25'),
    ]


def test_review_misses_only_decimal_comma_uses_exact_model_header(tmp_path, capsys):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'work-orders.csv'
    batch.write_bytes((
        '\ufefftimestamp;y;lower;upper;model_version;Model Version;Model;Link ID;Forecast ID;Note\r\n'
        '2026-12-07T17:00Z;22,00;18,00;22,00;r6;preview;legacy;FBR-É7;0001;\r\n'
        '2026-12-08T17:00Z;24,50;18,00;22,00;r6;preview;legacy;FBR-É7;0002;"Edge; East"\r\n'
    ).encode('utf-8'))

    assert main(['review-intervals', '--batch', str(batch), '--output', str(output), '--unit', 'ms',
                 '--misses-only', '--decimal-comma-csv']) == 0
    printed = capsys.readouterr().out
    assert 'Original interval coverage: 50.0% (1/2 covered).' in printed
    assert 'Largest miss: 2.50 ms above the upper limit at 2026-12-08T17:00:00Z (model r6).' in printed
    assert 'Model column: model_version.' in printed
    with output.open(encoding='utf-8-sig', newline='') as file:
        row, = csv.DictReader(file)
    assert (row['Forecast ID'], row['Link ID'], row['Note'], row['y']) == ('0002', 'FBR-É7', 'Edge; East', '24,50')
    assert row['Amount outside interval (ms)'] == '2.50'


def test_review_misses_only_all_covered_keeps_full_review_header(tmp_path, capsys):
    batch = tmp_path / 'issued.csv'
    full = tmp_path / 'full.csv'
    output = tmp_path / 'work-orders.csv'
    markdown = tmp_path / 'work-orders.md'
    batch.write_text(HEADER + '2026/10/19,18,18,22,v01,0008,Verified\n', encoding='utf-8')

    assert review(batch, full) == 0
    assert review(batch, output, '--misses-only') == 0
    with full.open(encoding='utf-8-sig', newline='') as file:
        header, _ = csv.reader(file)
    with output.open(encoding='utf-8-sig', newline='') as file:
        assert list(csv.reader(file)) == [header]
    assert header[-3:] == ['Review time', 'Direction_2', 'Amount outside interval (MW)']

    assert review(batch, markdown, '--misses-only', '--format', 'markdown') == 0
    printed = capsys.readouterr().out
    assert 'Original interval coverage: 100.0% (1/1 covered).' in printed
    assert 'Miss rows in report: 0.' in printed
    report = markdown.read_text(encoding='utf-8')
    assert 'Miss rows in report: 0.' in report
    assert '| 2026-' not in report


@pytest.mark.parametrize(('actual', 'error'), [
    ('', 'missing value'),
    ('1.234', 'invalid decimal-comma value'),
    ('1\u202f234,50', 'invalid decimal-comma value'),
])
def test_review_misses_only_rejects_bad_numbers_before_writing(tmp_path, capsys, actual, error):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'work-orders.csv'
    output.write_text('previous work orders\n', encoding='utf-8')
    batch.write_text(
        'timestamp;y;lower;upper\n'
        '2026-12-07T17:00Z;24,50;18,00;22,00\n'
        f'2026-12-08T17:00Z;{actual};18,00;22,00\n',
        encoding='utf-8',
    )

    with pytest.raises(SystemExit) as failure:
        main(['review-intervals', '--batch', str(batch), '--output', str(output), '--unit', 'ms',
              '--misses-only', '--decimal-comma-csv', '--overwrite-output'])
    assert failure.value.code == 2
    assert f"line 3, column 'y': {error}" in capsys.readouterr().err
    assert output.read_text(encoding='utf-8') == 'previous work orders\n'


def test_review_misses_only_still_rejects_conflicting_model_aliases(tmp_path, capsys):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'work-orders.csv'
    batch.write_text(
        'timestamp,y,lower,upper,Model,Model Version\n'
        '2026-12-07T17:00Z,25,18,22,legacy,rtt-6\n',
        encoding='utf-8',
    )
    options = ['review-intervals', '--batch', str(batch), '--output', str(output), '--unit', 'ms', '--misses-only']

    with pytest.raises(SystemExit) as failure:
        main(options)
    assert failure.value.code == 2
    assert 'multiple headers match model_version' in capsys.readouterr().err
    assert not output.exists()
    assert main([*options, '--model-column', 'Model Version']) == 0
    assert '(model rtt-6).' in capsys.readouterr().out


def test_excel_padding_columns_do_not_block_handoff(tmp_path):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'handoff.csv'
    batch.write_bytes(
        b'\xef\xbb\xbfTarget Hour,Actual MW,Low MW,High MW,Model Version,Area ID,Notes,, \r\n'
        b'2026-12-09T19:00, "1,286.75","1,225.0","1,260.0",v4,000733,,,\r\n'
    )

    assert review(batch, output) == 0
    with output.open(encoding='utf-8-sig', newline='') as file:
        header, row = csv.reader(file)
    assert header == ['Target Hour', 'Actual MW', 'Low MW', 'High MW', 'Model Version',
                      'Area ID', 'Direction', 'Amount outside interval (MW)']
    assert row[5:] == ['000733', 'Above upper limit', '26.75']


def test_model_header_is_optional_and_canonical_header_wins(tmp_path, capsys):
    for models, model_values, expected_column, expected_version in (
        ([], [], None, None),
        (['Model'], ['v1'], 'Model', 'v1'),
        (['Model', 'model_version', 'Model Version'], ['older', 'v2', 'draft'], 'model_version', 'v2'),
    ):
        batch = tmp_path / 'issued.csv'
        review_output = tmp_path / 'review.csv'
        summary_output = tmp_path / 'summary.csv'
        with batch.open('w', encoding='utf-8-sig', newline='') as file:
            writer = csv.writer(file)
            writer.writerow(['timestamp', 'Operating Date', 'Reading ID', 'Actual kW', 'P10 kW', 'P90 kW',
                             'Model Notes', *models])
            writer.writerow(['2026-12-11T14:00Z', '2026-12-11', '0008', '1,290', '1,200', '1,250',
                             'for review', *model_values])
        options = ['--batch', str(batch), '--unit', 'kW', '--actual-column', 'Actual kW',
                   '--lower-column', 'P10 kW', '--upper-column', 'P90 kW', '--overwrite-output']
        model_source = f'Model column: {expected_column or "none"}.'

        assert main(['review-intervals', *options, '--output', str(review_output)]) == 0
        review_text = capsys.readouterr().out
        model_suffix = f' (model {expected_version})' if expected_version else ''
        assert f'Largest miss: 40 kW above the upper limit at 2026-12-11T14:00:00Z{model_suffix}.' in review_text
        assert model_source in review_text

        assert main(['summarize-intervals', *options, '--output', str(summary_output),
                     '--group-by', 'Operating Date,model_version', '--id-column', 'Reading ID']) == 0
        assert model_source in capsys.readouterr().out
        with summary_output.open(encoding='utf-8-sig', newline='') as file:
            header, row = csv.reader(file)
        assert header[:2] == ['Operating Date', expected_column or 'Hours covered']
        if expected_column:
            assert row[1] == expected_version
        assert row[-2:] == ['40', '0008']


@pytest.mark.parametrize(('command', 'extra', 'hint'), [
    ('review-intervals', [], 'Use --model-column with one of these headers.'),
    ('summarize-intervals', ['--group-by', 'Day,model_version', '--id-column', 'timestamp'],
     'Replace model_version in --group-by with the desired header.'),
])
@pytest.mark.parametrize('second_header', ['Model', 'Model  Version'])
def test_conflicting_model_aliases_locate_both_headers(tmp_path, capsys, command, extra, hint, second_header):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'report.csv'
    batch.write_bytes((
        f'\r\n\r\nDay,timestamp,y,lower,upper,"Model Version","{second_header}"\r\n'
        '2026-12-11,2026-12-11T00:00Z,11,0,10,v1,v2\r\n'
    ).encode('utf-8-sig'))

    with pytest.raises(SystemExit) as error:
        main([command, '--batch', str(batch), '--output', str(output), '--unit', 'kW', *extra])
    assert error.value.code == 2
    message = capsys.readouterr().err
    assert f"{batch}: line 3, columns 6 ('Model Version'), 7 ({second_header!r})" in message
    assert hint in message
    assert not output.exists()


@pytest.mark.parametrize('model_header', ['Model\u00a0Version', 'Model  Version'])
def test_spreadsheet_model_alias_spacing_preserves_group_column(tmp_path, capsys, model_header):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'report.csv'
    batch.write_text(
        f'Day,timestamp,y,lower,upper,{model_header}\n'
        '2026-12-11,2026-12-11T00:00Z,11,0,10,v1\n'
        '2026-12-11,2026-12-11T00:00Z,8,0,10,v2\n', encoding='utf-8-sig',
    )
    options = ['--batch', str(batch), '--output', str(output), '--unit', 'kW', '--overwrite-output']
    assert main(['review-intervals', *options]) == 0
    assert 'at 2026-12-11T00:00:00Z (model v1).' in capsys.readouterr().out
    assert main(['summarize-intervals', *options, '--group-by', 'Day,model_version', '--id-column', 'timestamp',
                 '--time-column', 'timestamp', '--interval-minutes', '60']) == 0
    assert '(1/2 forecasts) across 2 groups.' in capsys.readouterr().out
    with output.open(encoding='utf-8-sig', newline='') as file:
        header, *rows = csv.reader(file)
    assert header[:2] == ['Day', model_header]
    assert [row[1] for row in rows] == ['v1', 'v2']


@pytest.mark.parametrize('version_header', ['', ',Model Version'])
def test_model_alias_used_as_measurement_is_not_inferred(tmp_path, capsys, version_header):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'report.csv'
    version_value = ',v1' if version_header else ''
    batch.write_text(
        f'Day,timestamp,Model,lower,upper{version_header}\n'
        f'2026-12-11,2026-12-11T00:00Z,50,40,55{version_value}\n'
        f'2026-12-11,2026-12-11T01:00Z,60,40,55{version_value}\n', encoding='utf-8',
    )
    options = ['--batch', str(batch), '--output', str(output), '--unit', 'kW',
               '--actual-column', 'Model', '--overwrite-output']
    assert main(['review-intervals', *options]) == 0
    review_text = capsys.readouterr().out
    expected_model = 'Model Version' if version_header else 'none'
    assert f'Model column: {expected_model}.' in review_text
    assert ('(model v1)' in review_text) == bool(version_header)
    assert main(['summarize-intervals', *options, '--group-by', 'Day,model_version',
                 '--id-column', 'timestamp']) == 0
    assert '(1/2 forecasts) across 1 group.' in capsys.readouterr().out
    with output.open(encoding='utf-8-sig', newline='') as file:
        header, row = csv.reader(file)
    assert header[1] == (expected_model if version_header else 'Hours covered')
    assert row[-2:] == ['5', '2026-12-11T01:00Z']


def test_model_alias_already_used_as_group_names_the_header(tmp_path, capsys):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'report.csv'
    batch.write_text(
        '\nDay,timestamp,y,lower,upper,Model\n2026-12-11,2026-12-11T00:00Z,11,0,10,v1\n',
        encoding='utf-8',
    )

    with pytest.raises(SystemExit) as error:
        main(['summarize-intervals', '--batch', str(batch), '--output', str(output), '--unit', 'kW',
              '--group-by', 'Day,Model,model_version', '--id-column', 'timestamp'])
    assert error.value.code == 2
    message = capsys.readouterr().err
    assert f"{batch}: line 2, column 6 ('Model')" in message
    assert 'Remove model_version from --group-by' in message
    assert not output.exists()


def test_populated_unnamed_trailing_column_requires_a_header(tmp_path, capsys):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'handoff.csv'
    batch.write_text(HEADER.rstrip('\n') + ',,\n2026-12-09,1251,1200,1250,v4,000733,,,note\n',
                     encoding='utf-8')

    with pytest.raises(SystemExit) as error:
        review(batch, output)
    assert error.value.code == 2
    assert f'{batch}: line 2, column 9: data under a blank trailing header' in capsys.readouterr().err
    assert not output.exists()


@pytest.mark.parametrize(('command', 'extra', 'expected'), [
    ('review-intervals', [], "'y', 'lower', 'upper', 'timestamp'"),
    ('summarize-intervals', ['--group-by', 'Target Hour', '--id-column', 'Area ID'], "'y', 'lower', 'upper'"),
])
def test_issued_reports_explain_how_to_map_spreadsheet_headers(tmp_path, capsys, command, extra, expected):
    batch = tmp_path / 'issued.csv'
    batch.write_text(HEADER + '2026-12-09,1251,1200,1250,v4,000733,\n', encoding='utf-8')

    with pytest.raises(SystemExit) as error:
        main([command, '--batch', str(batch), '--unit', 'MW', '--output', str(tmp_path / 'handoff.csv'), *extra])
    assert error.value.code == 2
    message = capsys.readouterr().err
    assert f'columns {expected}: missing required columns' in message
    assert '--actual-column, --lower-column, and --upper-column' in message
    if command == 'review-intervals':
        assert '--time-column and --model-column' in message


@pytest.mark.parametrize(('timestamp', 'review_time'), [
    ('10/19/2026 4:15 PM', '2026-10-19T16:15:00'),
    ('2026-10-19T16:15Z', None),
])
def test_default_columns_and_exact_decimal_distance(tmp_path, capsys, timestamp, review_time):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'handoff.csv'
    batch.write_text('timestamp,y,lower,upper,model_version,station\n'
                     f'{timestamp},1.00000000000000000000000000001,0,1,v01,Station №01\n',
                     encoding='utf-8')

    assert main(['review-intervals', '--batch', str(batch), '--unit', 'm', '--output', str(output)]) == 0
    assert '0/1 covered' in capsys.readouterr().out
    with output.open(encoding='utf-8-sig', newline='') as file:
        row = next(csv.DictReader(file))
    assert row['station'] == 'Station №01'
    assert row['timestamp'] == timestamp
    assert row.get('Review time') == review_time
    assert row['Direction'] == 'Above upper limit'
    assert Decimal(row['Amount outside interval (m)']) == Decimal('1e-29')
    assert 'Unit' not in row


@pytest.mark.parametrize(('row', 'column', 'fix'), [
    ('31/10/2026,1200,1200,1250,v01,A,', 'target hour', 'YYYY-MM-DD'),
    pytest.param('13/12/2026 16:00,1200,1200,1250,v01,A,', 'target hour',
                 'convert day-first dates to YYYY-MM-DD', id='day_first_review_timestamp'),
    ('2026-10-19,"12,50",1200,1250,v01,A,', 'actual mw', 'thousands grouping'),
    pytest.param('2026-10-19,,1200,1250,v01,A,', 'actual mw', 'enter a finite decimal from the source data',
                 id='missing_actual'),
    ('2026-10-19,1200,1300,1250,v01,A,', 'high mw', 'lower limit'),
    ('2026-10-19,1200,1200,1250,,A,', 'model version', 'enter'),
])
def test_invalid_export_does_not_touch_output(tmp_path, capsys, row, column, fix):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'handoff.csv'
    batch.write_text(HEADER + '\n' + row + '\n', encoding='utf-8')
    output.write_text('Prior report\n', encoding='utf-8')

    with pytest.raises(SystemExit) as error:
        review(batch, output, '--overwrite-output')
    assert error.value.code == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert f"{batch}: line 3, column '{column}'" in captured.err
    assert fix in captured.err
    assert output.read_text(encoding='utf-8') == 'Prior report\n'


def test_output_requires_explicit_overwrite_and_cannot_replace_input(tmp_path, capsys):
    batch = tmp_path / 'issued.csv'
    output = tmp_path / 'handoff.csv'
    original = HEADER + '2026-10-19,1195,1200,1250,v01,A,\n'
    batch.write_text(original, encoding='utf-8')
    output.write_text('Prior report\n', encoding='utf-8')

    with pytest.raises(SystemExit) as error:
        review(batch, output)
    assert error.value.code == 2
    assert '--overwrite-output' in capsys.readouterr().err
    assert output.read_text(encoding='utf-8') == 'Prior report\n'

    alias = tmp_path / 'alias.csv'
    alias.symlink_to(batch)
    with pytest.raises(SystemExit) as error:
        review(batch, alias, '--overwrite-output')
    assert error.value.code == 2
    assert 'matches an input file' in capsys.readouterr().err
    assert batch.read_text(encoding='utf-8') == original

    assert review(batch, output, '--overwrite-output') == 0
    assert '5 MW below the lower limit at 2026-10-19' in capsys.readouterr().out
