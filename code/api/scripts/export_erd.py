import html
from pathlib import Path

from graphviz import Digraph

from app import models  # noqa: F401
from app.db import Base


def export_erd() -> Path:
    dot = Digraph(name="TheRoookERD", comment="The Roook Database Schema")
    dot.attr(rankdir="LR", dpi="180", nodesep="0.5", ranksep="0.9", bgcolor="white")
    dot.attr("node", shape="plain", fontname="Helvetica", fontsize="10")
    dot.attr("edge", fontname="Helvetica", fontsize="8", color="#475569", arrowsize="0.7")

    for table in Base.metadata.sorted_tables:
        rows = [
            f'<TR><TD COLSPAN="3" BGCOLOR="#1E293B" ALIGN="LEFT">'
            f'<FONT COLOR="white"><B>{html.escape(table.name)}</B></FONT></TD></TR>'
        ]
        for col in table.columns:
            flags: list[str] = []
            if col.primary_key:
                flags.append("PK")
            if col.foreign_keys:
                flags.append("FK")
            if col.nullable:
                flags.append("NULL")
            flag_str = html.escape(",".join(flags))
            col_name = html.escape(col.name)
            col_type = html.escape(str(col.type))
            rows.append(
                f'<TR>'
                f'<TD ALIGN="LEFT" BGCOLOR="#F8FAFC"><B>{col_name}</B></TD>'
                f'<TD ALIGN="LEFT" BGCOLOR="#FFFFFF">{col_type}</TD>'
                f'<TD ALIGN="LEFT" BGCOLOR="#F1F5F9">{flag_str}</TD>'
                f'</TR>'
            )
        label = (
            '<<TABLE BORDER="1" CELLBORDER="1" CELLSPACING="0" CELLPADDING="4" '
            'COLOR="#CBD5E1">' + "".join(rows) + "</TABLE>>"
        )
        dot.node(table.name, label=label)

    for table in Base.metadata.sorted_tables:
        for col in table.columns:
            for fk in col.foreign_keys:
                dot.edge(table.name, fk.column.table.name, label=col.name)

    output_stem = Path(__file__).resolve().parents[3] / "doc" / "er-diagram"
    rendered = Path(dot.render(str(output_stem), format="png", cleanup=True))
    print(f"Exported ER diagram to {rendered}")
    return rendered


if __name__ == "__main__":
    export_erd()
