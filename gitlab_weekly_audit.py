#!/usr/bin/env python3
"""审查名单内成员在指定时间段内的提交情况。

规则：
1. 代码文件累计变更（新增+删除）>= 50 行，视为达标。
2. 或者提交过文档文件（如 .md/.docx/.pdf），也视为达标。

默认时间窗口：上周一 12:00 到本周一 12:00（本地时区）。
"""

from __future__ import annotations

import argparse
import datetime as dt
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

DOC_EXTS = {
    ".md",
    ".markdown",
    ".rst",
    ".txt",
    ".adoc",
    ".pdf",
    ".doc",
    ".docx",
    ".ppt",
    ".pptx",
    ".xls",
    ".xlsx",
}

CODE_EXCLUDED_EXTS = DOC_EXTS | {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico"}


@dataclass
class AuthorStats:
    code_lines: int = 0
    doc_commits: int = 0
    commit_count: int = 0

    @property
    def passed(self) -> bool:
        return self.code_lines >= 50 or self.doc_commits > 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="审查名单成员周提交情况")
    parser.add_argument(
        "--members",
        required=True,
        help="名单文件路径；每行一个成员，可写姓名、邮箱或 '姓名 <邮箱>'",
    )
    parser.add_argument("--repo", default=".", help="Git 仓库路径，默认当前目录")
    parser.add_argument("--from", dest="since", help="起始时间，例如 '2026-02-16 12:00:00'")
    parser.add_argument("--to", dest="until", help="结束时间，例如 '2026-02-23 12:00:00'")
    return parser.parse_args()


def normalize_identity(value: str) -> str:
    return value.strip().lower()


def parse_member_line(line: str) -> set[str]:
    line = line.strip()
    if not line or line.startswith("#"):
        return set()

    ids = {normalize_identity(line)}
    if "<" in line and ">" in line:
        left, _, right = line.partition("<")
        email = right.split(">", 1)[0].strip()
        name = left.strip()
        if name:
            ids.add(normalize_identity(name))
        if email:
            ids.add(normalize_identity(email))
    return ids


def read_members(path: Path) -> tuple[list[str], dict[str, str]]:
    ordered_members: list[str] = []
    identity_owner: dict[str, str] = {}

    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue

        canonical = line
        ordered_members.append(canonical)
        for identity in parse_member_line(line):
            identity_owner[identity] = canonical

    if not ordered_members:
        raise ValueError("成员名单为空，请在 --members 文件中至少填写一人")

    return ordered_members, identity_owner


def monday_noon_window(now: dt.datetime | None = None) -> tuple[dt.datetime, dt.datetime]:
    if now is None:
        now = dt.datetime.now().astimezone()
    elif now.tzinfo is None:
        now = now.replace(tzinfo=dt.datetime.now().astimezone().tzinfo)

    current_monday = (now - dt.timedelta(days=now.weekday())).replace(
        hour=12, minute=0, second=0, microsecond=0
    )
    if now < current_monday:
        current_monday -= dt.timedelta(days=7)

    previous_monday = current_monday - dt.timedelta(days=7)
    return previous_monday, current_monday


def parse_time(value: str) -> dt.datetime:
    text = value.strip().replace("T", " ")
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"无法解析时间: {value}") from exc

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.datetime.now().astimezone().tzinfo)
    return parsed


def run_git_log(repo: Path, since: dt.datetime, until: dt.datetime) -> str:
    cmd = [
        "git",
        "-C",
        str(repo),
        "log",
        "--since",
        since.isoformat(sep=" "),
        "--until",
        until.isoformat(sep=" "),
        "--pretty=format:__COMMIT__%n%an%n%ae",
        "--numstat",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "git log 执行失败")
    return result.stdout


def is_doc_file(path_text: str) -> bool:
    return Path(path_text).suffix.lower() in DOC_EXTS


def is_code_file(path_text: str) -> bool:
    return Path(path_text).suffix.lower() not in CODE_EXCLUDED_EXTS


def collect_stats(log_text: str, identity_owner: dict[str, str]) -> dict[str, AuthorStats]:
    stats: dict[str, AuthorStats] = {}
    current_owner: str | None = None
    commit_has_doc = False

    def finalize_commit() -> None:
        nonlocal commit_has_doc, current_owner
        if current_owner and commit_has_doc:
            stats.setdefault(current_owner, AuthorStats()).doc_commits += 1
        commit_has_doc = False

    lines = iter(log_text.splitlines())
    for line in lines:
        if line == "__COMMIT__":
            finalize_commit()
            author_name = normalize_identity(next(lines, ""))
            author_email = normalize_identity(next(lines, ""))
            owner = identity_owner.get(author_email) or identity_owner.get(author_name)
            current_owner = owner
            if current_owner:
                stats.setdefault(current_owner, AuthorStats()).commit_count += 1
            continue

        if current_owner is None or not line.strip():
            continue

        parts = line.split("\t")
        if len(parts) < 3:
            continue

        add_text, del_text, file_path = parts[0], parts[1], parts[2]
        if is_doc_file(file_path):
            commit_has_doc = True

        if is_code_file(file_path):
            try:
                added = int(add_text)
            except ValueError:
                added = 0
            try:
                deleted = int(del_text)
            except ValueError:
                deleted = 0
            stats.setdefault(current_owner, AuthorStats()).code_lines += added + deleted

    finalize_commit()
    return stats


def print_report(members: Iterable[str], stats: dict[str, AuthorStats], since: dt.datetime, until: dt.datetime) -> int:
    print(f"审查区间: {since.isoformat(sep=' ')} -> {until.isoformat(sep=' ')}")
    print("达标规则: 代码变更 >= 50 行 或 至少 1 次文档提交")
    print("-" * 70)

    missing: list[str] = []
    for member in members:
        st = stats.get(member, AuthorStats())
        status = "✅ 达标" if st.passed else "❌ 未达标"
        print(
            f"{status} | {member} | 提交数: {st.commit_count:>2} | 代码行变更: {st.code_lines:>4} | 文档提交: {st.doc_commits}"
        )
        if not st.passed:
            missing.append(member)

    print("-" * 70)
    if missing:
        print("未提交（未达标）成员名单:")
        for name in missing:
            print(f"- {name}")
        return 1

    print("名单内成员全部达标。")
    return 0


def main() -> int:
    args = parse_args()
    repo = Path(args.repo).resolve()
    members_path = Path(args.members).resolve()

    if not repo.exists():
        print(f"仓库路径不存在: {repo}", file=sys.stderr)
        return 2
    if not members_path.exists():
        print(f"成员名单文件不存在: {members_path}", file=sys.stderr)
        return 2

    try:
        members, identity_owner = read_members(members_path)
        if args.since and args.until:
            since = parse_time(args.since)
            until = parse_time(args.until)
        elif not args.since and not args.until:
            since, until = monday_noon_window()
        else:
            raise ValueError("--from 和 --to 需要一起提供，或都不提供")

        if since >= until:
            raise ValueError("起始时间必须早于结束时间")

        log_text = run_git_log(repo, since, until)
        stats = collect_stats(log_text, identity_owner)
        return print_report(members, stats, since, until)
    except Exception as exc:  # noqa: BLE001
        print(f"执行失败: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
