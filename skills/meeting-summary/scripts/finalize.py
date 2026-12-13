#!/usr/bin/env python3
"""Build the meeting report (Word + Markdown) and file it by client.

Usage: python3 scripts/finalize.py <meeting_dir> [recording]

Reads decisions.json and report.json from <meeting_dir>, writes
"تقرير الاجتماع.docx" and report.md, moves the folder to
02_outputs/<client>/<date> - <title>/ and, if the recording lives in
01_recordings, moves it to 01_recordings/done/. Prints FINAL_DIR=...
Standard library only (the .docx is written by hand, right-to-left).
"""
import datetime
import json
import os
import re
import shutil
import sys
import zipfile
from xml.sax.saxutils import escape

import workspace

ROOT = workspace.prepare()
NA = "غير محدد"


def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8-sig") as f:
        raw = f.read().strip()
    raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.I | re.M).strip()
    return json.loads(raw) if raw else default


def safe(name):
    name = re.sub(r'[\\/:*?"<>|\n\r\t]+', " ", str(name)).strip(" .")
    limit = 45 if workspace.WINDOWS else 80  # Windows paths stop at 260 characters
    return name[:limit].strip(" .") or "اجتماع"


def normalize(report, decisions):
    if isinstance(report, list):
        report = report[0] if report else {}
    tasks = []
    for t in report.get("المهام") or []:
        if isinstance(t, str):
            t = {"المهمة": t}
        tasks.append({
            "المهمة": t.get("المهمة") or NA,
            "المسؤول": t.get("المسؤول") or NA,
            "الموعد": t.get("الموعد") or t.get("الموعد_النهائي") or t.get("الموعد النهائي") or NA,
        })
    decs = []
    for d in decisions if isinstance(decisions, list) else []:
        if isinstance(d, str):
            decs.append({"القرار": d, "المستند_النصي": ""})
        elif d.get("القرار"):
            decs.append({"القرار": d["القرار"], "المستند_النصي": d.get("المستند_النصي", "")})
    dates = []
    for d in report.get("المواعيد") or []:
        if isinstance(d, str):
            d = {"الموعد": d}
        if d.get("الموعد"):
            dates.append({"الموعد": d["الموعد"], "التفاصيل": d.get("التفاصيل") or ""})
    return {
        "dates": dates,
        "client": report.get("اسم_العميل") or NA,
        "project": report.get("اسم_المشروع") or NA,
        "title": report.get("عنوان_الاجتماع") or "اجتماع",
        "summary": report.get("ملخص_الاجتماع") or NA,
        "decisions": decs,
        "tasks": tasks,
        "followup": [x for x in (report.get("المتابعة") or []) if x],
        "open": [x for x in (report.get("النقاط_المفتوحة") or []) if x],
    }


# ---------- document model: list of (style, text) ----------
def build_blocks(r, date):
    b = [("title", r["title"]),
         ("meta", "التاريخ: %s" % date),
         ("meta", "العميل: %s" % r["client"]),
         ("meta", "المشروع: %s" % r["project"]),
         ("h", "ملخص الاجتماع")]
    b += [("p", line.strip()) for line in r["summary"].split("\n") if line.strip()]

    b.append(("h", "القرارات"))
    if r["decisions"]:
        for i, d in enumerate(r["decisions"], 1):
            b.append(("p", "%d. %s" % (i, d["القرار"])))
    else:
        b.append(("p", "لا يوجد"))

    b.append(("h", "المهام"))
    if r["tasks"]:
        rows = [["#", "المهمة", "المسؤول", "الموعد"]]
        rows += [[str(i), t["المهمة"], t["المسؤول"], t["الموعد"]]
                 for i, t in enumerate(r["tasks"], 1)]
        b.append(("table", rows))
    else:
        b.append(("p", "لا يوجد"))

    if r["dates"]:
        b.append(("h", "المواعيد"))
        for d in r["dates"]:
            line = d["الموعد"] + (" ← " + d["التفاصيل"] if d["التفاصيل"] else "")
            b.append(("p", "• " + line))

    if r["pending"]:
        b.append(("h", "نقاط معلّقة"))
        b += [("p", "• " + x) for x in r["pending"]]
    return [x for x in b if not (x[0] == "meta" and x[1].endswith(": " + NA))]  # skip unknown client/project


def from_final(final, decisions_raw):
    """Use the editor's final.json; keep evidence from decisions.json for the log."""
    r = normalize({
        "اسم_العميل": final.get("اسم_العميل"),
        "اسم_المشروع": final.get("اسم_المشروع"),
        "عنوان_الاجتماع": final.get("عنوان_الاجتماع"),
        "ملخص_الاجتماع": final.get("ملخص_الاجتماع"),
        "المهام": final.get("المهام") or [],
        "المواعيد": final.get("المواعيد") or final.get("مواعيد_أخرى") or [],
    }, [{"القرار": d} if isinstance(d, str) else d for d in final.get("القرارات") or []])
    r["pending"] = [x for x in (final.get("النقاط_المعلقة")
                                or final.get("بانتظار_الاعتماد_أو_التوضيح") or []) if x]
    return r


def coverage(final, report_raw):
    """Return the report.json task numbers that no final task covers and the
    editor did not deliberately exclude."""
    rep = report_raw[0] if isinstance(report_raw, list) and report_raw else report_raw
    n = len((rep or {}).get("المهام") or [])
    covered = set()
    for i in (final or {}).get("مهام_مستبعدة") or []:
        try:
            covered.add(int(i))
        except (TypeError, ValueError):
            pass
    for t in (final or {}).get("المهام") or []:
        for i in (t.get("المصدر") or []) if isinstance(t, dict) else []:
            try:
                covered.add(int(i))
            except (TypeError, ValueError):
                pass
    return [i for i in range(1, n + 1) if i not in covered]


def write_log(path, decisions_raw, report_raw, final=None):
    """Verification log: editing record, task coverage, and transcript evidence."""
    out = ["# سجل التحقق", "",
           "هذا الملف للمراجعة فقط: ما غيّره المحرّر، والتأكد أن كل مهمة مستخرجة موجودة في التقرير، والدليل من نص الاجتماع.", ""]
    if final:
        rep = report_raw[0] if isinstance(report_raw, list) and report_raw else report_raw
        src_tasks = (rep or {}).get("المهام") or []
        missing = coverage(final, report_raw)
        out.append("## تغطية المهام")
        if missing:
            out.append("⚠️ مهام مستخرجة لم تظهر في التقرير النهائي:")
            out += ["- %d. %s" % (i, src_tasks[i - 1].get("المهمة", "")) for i in missing]
        else:
            out.append("✅ كل المهام المستخرجة (%d) إما موجودة في التقرير النهائي (%d مهمة بعد الدمج) أو مستبعدة عمداً."
                       % (len(src_tasks), len(final.get("المهام") or [])))
        excluded = [int(i) for i in final.get("مهام_مستبعدة") or [] if str(i).isdigit()]
        if excluded:
            out.append("")
            out.append("مهام استبعدها المحرّر (السبب في سجل التحرير):")
            out += ["- %d. %s" % (i, src_tasks[i - 1].get("المهمة", ""))
                    for i in excluded if 0 < i <= len(src_tasks)]
        out += ["", "## سجل التحرير"]
        for e in final.get("سجل_التحرير") or []:
            if isinstance(e, dict):
                out.append("- **%s:** %s" % (e.get("النوع", ""), e.get("التفاصيل", "")))
            else:
                out.append("- %s" % e)
        out.append("")
    out.append("## القرارات (كما استُخرجت، مع الدليل)")
    for i, d in enumerate(decisions_raw if isinstance(decisions_raw, list) else [], 1):
        if isinstance(d, dict):
            out += ["%d. %s" % (i, d.get("القرار", "")),
                    "   > %s" % (d.get("المستند_النصي") or "—"), ""]
    out.append("## المهام (كما استُخرجت، مع الدليل)")
    rep = report_raw[0] if isinstance(report_raw, list) and report_raw else report_raw
    for i, t in enumerate((rep or {}).get("المهام") or [], 1):
        if isinstance(t, dict):
            out += ["%d. %s (%s)" % (i, t.get("المهمة", ""), t.get("المسؤول", "")),
                    "   > %s" % (t.get("الدليل") or "—"), ""]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


STYLE = {  # size in half-points, bold, color, space-before
    "title": (36, True, "1F3864", 0),
    "meta": (22, False, "595959", 0),
    "h": (28, True, "2E74B5", 280),
    "p": (24, False, None, 80),
    "label": (24, True, "404040", 160),
    "sub": (21, False, "595959", 0),
    "quote": (20, False, "7F7F7F", 0),
}


def para(style, text):
    size, bold, color, before = STYLE[style]
    rpr = '<w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/>'
    if bold:
        rpr += "<w:b/><w:bCs/>"
    if style == "quote":
        rpr += "<w:i/><w:iCs/>"
    if color:
        rpr += '<w:color w:val="%s"/>' % color
    rpr += '<w:sz w:val="%d"/><w:szCs w:val="%d"/><w:rtl/>' % (size, size)
    ind = '<w:ind w:start="360"/>' if style in ("sub", "quote") else ""
    return ('<w:p><w:pPr><w:bidi/><w:spacing w:before="%d" w:after="60"/>%s</w:pPr>'
            '<w:r><w:rPr>%s</w:rPr><w:t xml:space="preserve">%s</w:t></w:r></w:p>'
            % (before, ind, rpr, escape(text)))


def cell(text, width, header):
    rpr = '<w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/>'
    if header:
        rpr += '<w:b/><w:bCs/><w:color w:val="FFFFFF"/>'
    rpr += '<w:sz w:val="21"/><w:szCs w:val="21"/><w:rtl/>'
    shade = '<w:shd w:val="clear" w:color="auto" w:fill="2E74B5"/>' if header else ""
    return ('<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/>%s</w:tcPr>'
            '<w:p><w:pPr><w:bidi/><w:spacing w:before="40" w:after="40"/></w:pPr>'
            '<w:r><w:rPr>%s</w:rPr><w:t xml:space="preserve">%s</w:t></w:r></w:p></w:tc>'
            % (width, shade, rpr, escape(text)))


def table(rows):
    # Columns are written right-to-left by hand (no bidiVisual), so the first
    # column sits on the right in Word, Pages and Quick Look alike.
    rows = [list(reversed(r)) for r in rows]
    widths = list(reversed([500, 5600, 1900, 1638]))  # total = A4 text width
    border = '<w:%s w:val="single" w:sz="4" w:space="0" w:color="BFBFBF"/>'
    borders = "".join(border % s for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
    xml = ('<w:tbl><w:tblPr><w:tblW w:w="%d" w:type="dxa"/>'
           '<w:tblBorders>%s</w:tblBorders><w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid>%s</w:tblGrid>'
           % (sum(widths), borders, "".join('<w:gridCol w:w="%d"/>' % w for w in widths)))
    for i, row in enumerate(rows):
        hdr = '<w:trPr><w:tblHeader/></w:trPr>' if i == 0 else ""
        xml += "<w:tr>%s%s</w:tr>" % (hdr, "".join(cell(t, w, i == 0) for t, w in zip(row, widths)))
    return xml + "</w:tbl>"


def write_docx(path, blocks):
    body = "".join(table(t) if s == "table" else para(s, t) for s, t in blocks)
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           '<w:body>%s<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
           '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="708" w:footer="708" w:gutter="0"/>'
           '<w:bidi/></w:sectPr></w:body></w:document>' % body)
    ctypes = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
              '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
              '<Default Extension="xml" ContentType="application/xml"/>'
              '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
              '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '</Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ctypes)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", doc)


def write_md(path, blocks):
    out = []
    for s, t in blocks:
        if s == "table":
            out += ["| " + " | ".join(t[0]) + " |", "|" + "---|" * len(t[0])]
            out += ["| " + " | ".join(c.replace("|", "/") for c in row) + " |" for row in t[1:]]
            continue
        out.append({"title": "# " + t, "h": "\n## " + t, "sub": "   " + t,
                    "quote": "   > " + t, "label": "\n**" + t + ":**"}.get(s, t))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: finalize.py <meeting_dir> [recording]")
    mdir = os.path.abspath(sys.argv[1])
    recording = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else None

    src = load_json(os.path.join(mdir, "source.json"), {})
    date = src.get("date") or datetime.date.today().isoformat()
    report_raw = load_json(os.path.join(mdir, "report.json"), {})
    decisions_raw = load_json(os.path.join(mdir, "decisions.json"), [])
    final = load_json(os.path.join(mdir, "final.json"), None)
    if final:
        r = from_final(final, decisions_raw)
    else:  # editor step skipped: fall back to the extractors' output
        r = normalize(report_raw, decisions_raw)
        r["pending"] = r["followup"] + r["open"]
    blocks = build_blocks(r, date)
    write_docx(os.path.join(mdir, "تقرير الاجتماع.docx"), blocks)
    write_md(os.path.join(mdir, "report.md"), blocks)
    write_log(os.path.join(mdir, "سجل التحقق.md"), decisions_raw, report_raw, final)
    missing = coverage(final, report_raw) if final else []
    if missing:
        print("WARNING: tasks not covered by the final report: %s" % missing)

    client = "Uncategorized" if r["client"] == NA else safe(r["client"].replace("(مرجّح)", "").strip())
    dest = os.path.join(ROOT, "02_outputs", client, "%s - %s" % (date, safe(r["title"])))
    n = 2
    base = dest
    while os.path.exists(dest) and os.path.abspath(dest) != mdir:
        dest = "%s (%d)" % (base, n)
        n += 1
    if os.path.abspath(dest) != mdir:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.move(mdir, dest)

    inbox = os.path.join(ROOT, "01_recordings")
    if recording and os.path.isfile(recording) and os.path.samefile(os.path.dirname(recording), inbox):
        done = os.path.join(inbox, "done")
        os.makedirs(done, exist_ok=True)
        shutil.move(recording, os.path.join(done, os.path.basename(recording)))

    print("القرارات: %d | المهام: %d" % (len(r["decisions"]), len(r["tasks"])))
    print("FINAL_DIR=" + dest)


if __name__ == "__main__":
    main()
