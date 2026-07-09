"""Export jobs.json (the on-disk source of truth) to a standalone spreadsheet.

Writes 'APHRA Status.xlsx' next to jobs.json so the app's full status — including
On Hold and the fine-grained progress that used to live only in browser localStorage
— is viewable in Excel. The hand-maintained 'Jobs Spreadsheet .xlsx' is never touched
(openpyxl round-trips strip its charts/drawings), so this is a separate file.

Run standalone:  python3 export_to_xlsx.py
Or import:       from export_to_xlsx import export
"""
import os
import json
import tempfile
import datetime

DIRECTORY = os.path.dirname(os.path.abspath(__file__))
JOBS_PATH = os.path.join(DIRECTORY, 'jobs.json')
OUT_PATH = os.path.join(DIRECTORY, 'APHRA Status.xlsx')

# (header, job-field, kind) — order defines the columns.
COLUMNS = [
    ('Job Title', 'title', 'str'),
    ('Company', 'company', 'str'),
    ('Cycle', 'cycle', 'str'),
    ('Source', 'source', 'str'),
    ('Location', 'location', 'str'),
    ('Pay', 'pay', 'str'),
    ('Field', 'field', 'str'),
    ('Category', 'category', 'str'),
    ('Applied?', 'applied', 'bool'),
    ('Reached Out?', 'reachedOut', 'bool'),
    ('Progress?', 'followedUp', 'bool'),
    ('Interview?', 'interview', 'bool'),
    ('Rejected?', 'rejected', 'bool'),
    ('On Hold?', 'onHold', 'bool'),
    ('Expired?', 'expired', 'bool'),
    ('Applied Date', 'appliedAt', 'date'),
    ('Interview Date', 'interviewDate', 'date'),
    ('Lead', 'leadName', 'str'),
    ('Lead URL', 'leadUrl', 'str'),
    ('Status Notes', 'statusNotes', 'notes'),
    ('Link', 'link', 'str'),
]

# Human labels for the per-status notes, in display order.
NOTE_LABELS = [
    ('applied', 'Applied'), ('reachedOut', 'Reached Out'), ('followedUp', 'Progress'),
    ('interview', 'Interview'), ('rejected', 'Rejected'), ('onHold', 'On Hold'),
    ('expired', 'Expired'),
]


def _format_notes(v):
    if not isinstance(v, dict):
        return ''
    parts = []
    for field, label in NOTE_LABELS:
        note = v.get(field)
        if note:
            parts.append(f"{label}: {note}")
    # include any non-standard keys too, never drop data
    known = {f for f, _ in NOTE_LABELS}
    for k, note in v.items():
        if k not in known and note:
            parts.append(f"{k}: {note}")
    return ' | '.join(parts)


def _read_jobs(path):
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    if isinstance(data, dict):
        data = data.get('jobs', [])
    return data if isinstance(data, list) else []


def _short_date(v):
    if not v:
        return ''
    s = str(v)
    return s[:10] if len(s) >= 10 else s


def export(jobs_path=JOBS_PATH, out_path=OUT_PATH):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter

    jobs = _read_jobs(jobs_path)
    synced = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    wb = Workbook()

    # ---- Summary sheet ----
    summ = wb.active
    summ.title = 'Summary'
    def count(field):
        return sum(1 for j in jobs if j.get(field))
    unchecked = sum(1 for j in jobs if not any(j.get(f) for f in
                    ('applied', 'reachedOut', 'followedUp', 'interview', 'rejected', 'onHold', 'expired')))
    rows = [
        ('APHRA — Application Status', ''),
        ('Last synced', synced),
        ('', ''),
        ('Total jobs', len(jobs)),
        ('Applied', count('applied')),
        ('Reached Out', count('reachedOut')),
        ('Progress (followed up)', count('followedUp')),
        ('Interview', count('interview')),
        ('On Hold', count('onHold')),
        ('Rejected', count('rejected')),
        ('Expired', count('expired')),
        ('Unchecked', unchecked),
    ]
    for r in rows:
        summ.append(r)
    summ['A1'].font = Font(bold=True, size=14)
    for i in range(4, len(rows) + 1):
        summ.cell(row=i, column=1).font = Font(bold=True)
    summ.column_dimensions['A'].width = 26
    summ.column_dimensions['B'].width = 22

    # ---- Jobs sheet ----
    ws = wb.create_sheet('Jobs')
    header_font = Font(bold=True, color='FFFFFF')
    header_fill = PatternFill('solid', fgColor='16161A')
    onhold_fill = PatternFill('solid', fgColor='FDF3CF')
    progress_fill = PatternFill('solid', fgColor='C6ECD3')
    rejected_fill = PatternFill('solid', fgColor='FDEEED')

    ws.append([h for h, _, _ in COLUMNS])
    for c in range(1, len(COLUMNS) + 1):
        cell = ws.cell(row=1, column=c)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(vertical='center')

    for j in jobs:
        row = []
        for _, field, kind in COLUMNS:
            v = j.get(field, '')
            if kind == 'bool':
                row.append(bool(v))
            elif kind == 'date':
                row.append(_short_date(v))
            elif kind == 'notes':
                row.append(_format_notes(v))
            else:
                row.append('' if v is None else str(v))
        ws.append(row)
        r = ws.max_row
        # Row tint mirrors the app's status precedence (rejected > onHold > progress).
        fill = None
        if j.get('rejected'):
            fill = rejected_fill
        elif j.get('onHold'):
            fill = onhold_fill
        elif j.get('followedUp'):
            fill = progress_fill
        if fill:
            for c in range(1, len(COLUMNS) + 1):
                ws.cell(row=r, column=c).fill = fill

    ws.freeze_panes = 'A2'
    ws.auto_filter.ref = f'A1:{get_column_letter(len(COLUMNS))}{ws.max_row}'
    widths = {'Job Title': 34, 'Company': 22, 'Field': 40, 'Link': 40, 'Location': 18,
              'Source': 14, 'Pay': 16, 'Lead': 18, 'Lead URL': 30, 'Category': 14,
              'Status Notes': 50}
    for idx, (h, _, _) in enumerate(COLUMNS, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = widths.get(h, 12)

    # Atomic write so a half-written file is never observed.
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(out_path), prefix='.aphra_xlsx_', suffix='.tmp')
    os.close(fd)
    try:
        wb.save(tmp)
        os.replace(tmp, out_path)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return {'path': out_path, 'count': len(jobs), 'synced': synced}


if __name__ == '__main__':
    info = export()
    print(f"Wrote {info['count']} jobs to {info['path']} (synced {info['synced']})")
