from __future__ import annotations


def _is_merge_start_row(i: int, j: int, rowspan_matrix: list[list[int]]) -> bool:
    if rowspan_matrix[i][j] <= 1:
        return False
    if i == 0:
        return True
    return rowspan_matrix[i - 1][j] <= 1


def _is_independent_cell_row(i: int, j: int, rowspan_matrix: list[list[int]]) -> bool:
    if rowspan_matrix[i][j] != 1:
        return False
    if i == 0:
        return True
    return rowspan_matrix[i - 1][j] <= 1


def _is_merge_start_col(i: int, j: int, colspan_matrix: list[list[int]]) -> bool:
    if colspan_matrix[i][j] <= 1:
        return False
    if j == 0:
        return True
    return colspan_matrix[i][j - 1] <= 1


def _is_independent_cell_col(i: int, j: int, colspan_matrix: list[list[int]]) -> bool:
    if colspan_matrix[i][j] != 1:
        return False
    if j == 0:
        return True
    return colspan_matrix[i][j - 1] <= 1


def _parse_table_lines(lines: list[str]) -> tuple[list[list[str]], list[list[int]], list[list[int]]]:
    cells: list[list[str]] = []
    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        parts = [part.strip() for part in stripped.split("|")[1:-1]]
        cells.append(parts)

    if not cells:
        return [], [], []

    max_cols = max(len(row) for row in cells)
    max_rows = len(cells)
    rowspan_matrix = [[1] * max_cols for _ in range(max_rows)]
    colspan_matrix = [[1] * max_cols for _ in range(max_rows)]

    for i in range(max_rows - 1, -1, -1):
        row = cells[i]
        for j in range(len(row)):
            if i + 1 < max_rows and j < len(cells[i + 1]) and cells[i + 1][j] == row[j]:
                rowspan_matrix[i][j] = rowspan_matrix[i + 1][j] + 1

    for i in range(max_rows):
        row = cells[i]
        for j in range(len(row) - 1, -1, -1):
            if j + 1 < len(row) and row[j + 1] == row[j]:
                colspan_matrix[i][j] = colspan_matrix[i][j + 1] + 1

    return cells, rowspan_matrix, colspan_matrix


def markdown_table_to_html(markdown_table: str) -> str:
    lines = [line.strip() for line in markdown_table.strip().splitlines() if line.strip()]
    if len(lines) < 2:
        return "<table><tr><td>Invalid table</td></tr></table>\n"

    separator_idx = -1
    for i, line in enumerate(lines):
        if line.startswith("|") and "---" in line:
            separator_idx = i
            break

    if separator_idx == -1:
        return "<table><tr><td>No separator line found</td></tr></table>\n"

    header_lines = lines[:separator_idx]
    data_lines = lines[separator_idx + 1:]

    header_cells, header_rowspan, header_colspan = _parse_table_lines(header_lines)
    data_cells, data_rowspan, data_colspan = _parse_table_lines(data_lines)

    html_parts = ["<table>"]

    if header_cells:
        html_parts.append("  <thead>")
        for i, row in enumerate(header_cells):
            html_parts.append("    <tr>")
            for j, cell in enumerate(row):
                if _is_merge_start_col(i, j, header_colspan) or _is_merge_start_row(i, j, header_rowspan):
                    rowspan_attr = f' rowspan="{header_rowspan[i][j]}"' if header_rowspan[i][j] > 1 else ""
                    colspan_attr = f' colspan="{header_colspan[i][j]}"' if header_colspan[i][j] > 1 else ""
                    html_parts.append(f"      <th{rowspan_attr}{colspan_attr}>{cell}</th>")
                elif _is_independent_cell_col(i, j, header_colspan) and _is_independent_cell_row(i, j, header_rowspan):
                    html_parts.append(f"      <th>{cell}</th>")
            html_parts.append("    </tr>")
        html_parts.append("  </thead>")

    if data_cells:
        html_parts.append("  <tbody>")
        for i, row in enumerate(data_cells):
            html_parts.append("    <tr>")
            for j, cell in enumerate(row):
                if _is_merge_start_col(i, j, data_colspan) or _is_merge_start_row(i, j, data_rowspan):
                    rowspan_attr = f' rowspan="{data_rowspan[i][j]}"' if data_rowspan[i][j] > 1 else ""
                    colspan_attr = f' colspan="{data_colspan[i][j]}"' if data_colspan[i][j] > 1 else ""
                    html_parts.append(f"      <td{rowspan_attr}{colspan_attr}>{cell}</td>")
                elif _is_independent_cell_col(i, j, data_colspan) and _is_independent_cell_row(i, j, data_rowspan):
                    html_parts.append(f"      <td>{cell}</td>")
            html_parts.append("    </tr>")
        html_parts.append("  </tbody>")

    html_parts.append("</table>")
    return "\n".join(html_parts) + "\n"
