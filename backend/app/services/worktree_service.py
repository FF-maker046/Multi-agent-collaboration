"""Git Worktree 隔离分支管理引擎。

借鉴 Vibe Kanban 的“1 次协作 = 1 个独立 Worktree + 1 条隔离分支”设计，
全部命令采用参数数组调用以完整兼容含空格路径（如 `D:\\Multi-agent collaboration`），
并提供检查点提交、Diff 审阅、主工作区脏检测、冲突自动回滚与安全清理能力。
"""

from __future__ import annotations

import asyncio
import os
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.config import get_worktrees_dir

MAX_DIFF_CHARS = 120_000


@dataclass(frozen=True)
class GitRepoInfo:
    repo_root: str
    base_branch: str


@dataclass(frozen=True)
class WorktreeInfo:
    repo_root: str
    base_branch: str
    branch_name: str
    worktree_path: str


@dataclass(frozen=True)
class DiffSummary:
    base_branch: str
    worktree_branch: str
    diff_stat: str
    changed_files: list[dict[str, str]]
    commits: list[dict[str, str]]
    diff: str
    truncated: bool
    head_sha: str = ""
    base_sha: str = ""
    dirty_status: str = ""


class WorktreeError(RuntimeError):
    """Git Worktree 操作异常。"""


def _remove_readonly(func, path, _exc_info) -> None:
    """兼容 Windows 下 Git 对象文件只读属性导致目录删除失败的问题。"""
    os.chmod(path, stat.S_IWRITE)
    func(path)


async def _run_git(
    args: list[str],
    *,
    cwd: str | Path,
    check: bool = True,
) -> tuple[int, str, str]:
    """安全执行 git 子进程命令，返回 (returncode, stdout, stderr)。"""
    cmd = ["git", "-c", "core.quotepath=false", *args]
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(cwd),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout_b, stderr_b = await proc.communicate()
    stdout = stdout_b.decode("utf-8", errors="replace").strip()
    stderr = stderr_b.decode("utf-8", errors="replace").strip()
    if check and proc.returncode != 0:
        raise WorktreeError(stderr or stdout or f"git 命令执行失败: {' '.join(args)}")
    return proc.returncode or 0, stdout, stderr


async def ensure_git_repo(repo_dir: str | Path) -> GitRepoInfo:
    """校验目录是否为合法 Git 仓库，并返回根目录及当前分支名称。"""
    target = Path(repo_dir).resolve()
    if not target.exists() or not target.is_dir():
        raise WorktreeError(f"目标仓库目录不存在: {repo_dir}")

    rc, root_out, err = await _run_git(["rev-parse", "--show-toplevel"], cwd=target, check=False)
    if rc != 0 or not root_out:
        raise WorktreeError(f"目标目录不是有效的 Git 仓库: {target} ({err or '未检测到 .git'})")

    repo_root = str(Path(root_out).resolve())
    _, branch_out, _ = await _run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_root, check=False)
    base_branch = branch_out.strip()
    if not base_branch or base_branch == "HEAD":
        raise WorktreeError("主仓库处于游离 HEAD 状态，请先切换到具体分支（如 main）后再发起隔离协作。")

    # 校验至少存在一个提交
    rc_head, _, _ = await _run_git(["rev-parse", "--verify", "HEAD"], cwd=repo_root, check=False)
    if rc_head != 0:
        raise WorktreeError("主仓库尚未产生任何提交（HEAD 不存在），无法创建隔离 Worktree 分支。")

    return GitRepoInfo(repo_root=repo_root, base_branch=base_branch)


async def create_isolated_worktree(
    repo_dir: str | Path,
    run_id: str,
    base_branch: str | None = None,
) -> WorktreeInfo:
    """为主仓库创建专属隔离分支 `agent-collab/<run_id>` 与独立 Worktree 目录。"""
    repo_info = await ensure_git_repo(repo_dir)
    target_base = (base_branch or repo_info.base_branch).strip()
    branch_name = f"agent-collab/{run_id}"
    wt_path = (get_worktrees_dir() / run_id).resolve()

    if wt_path.exists():
        await _run_git(["worktree", "remove", "--force", str(wt_path)], cwd=repo_info.repo_root, check=False)
        if wt_path.exists():
            shutil.rmtree(wt_path, onerror=_remove_readonly)
    await _run_git(["worktree", "prune"], cwd=repo_info.repo_root, check=False)

    # 若同名临时分支已存在则先确认是否复用，新建模式先清理残留
    rc_branch, _, _ = await _run_git(
        ["show-ref", "--verify", "--quiet", f"refs/heads/{branch_name}"],
        cwd=repo_info.repo_root,
        check=False,
    )
    if rc_branch == 0:
        await _run_git(["worktree", "add", str(wt_path), branch_name], cwd=repo_info.repo_root)
    else:
        await _run_git(
            ["worktree", "add", "-b", branch_name, str(wt_path), target_base],
            cwd=repo_info.repo_root,
        )

    return WorktreeInfo(
        repo_root=repo_info.repo_root,
        base_branch=target_base,
        branch_name=branch_name,
        worktree_path=str(wt_path),
    )


async def commit_checkpoint(worktree_path: str | Path, message: str) -> str | None:
    """若隔离工作树存在未提交改动，则自动提交检查点并返回最新 SHA。"""
    wt = Path(worktree_path).resolve()
    if not wt.exists():
        return None

    _, status_out, _ = await _run_git(["status", "--porcelain"], cwd=wt, check=False)
    if not status_out.strip():
        return None

    await _run_git(["add", "-A"], cwd=wt)
    commit_msg = (message or "chore(collab): checkpoint").strip()[:200]
    await _run_git(
        [
            "-c",
            "user.name=Multi-Agent Platform",
            "-c",
            "user.email=multi-agent@local",
            "commit",
            "-m",
            commit_msg,
        ],
        cwd=wt,
    )
    _, sha, _ = await _run_git(["rev-parse", "HEAD"], cwd=wt)
    return sha.strip() or None


async def clean_head(path: str | Path) -> str:
    if not path or not Path(path).is_dir():
        raise WorktreeError("隔离工作树不存在，请检查目录。")
    _, status, _ = await _run_git(["status", "--porcelain", "-uall"], cwd=path)
    if status:
        raise WorktreeError(f"隔离工作树存在未提交文件，请处理后刷新 Diff：{status[:500]}")
    _, sha, _ = await _run_git(["rev-parse", "HEAD"], cwd=path)
    return sha


async def get_worktree_diff(
    repo_dir: str | Path,
    base_branch: str,
    worktree_branch: str,
    worktree_path: str | Path = "",
) -> DiffSummary:
    """计算隔离分支相对于基线分支的变更文件、统计、提交历史与 Unified Diff。"""
    repo_root = str(Path(repo_dir).resolve())

    # 如果 worktree 仍存在，确保先统计分支已提交内容
    _, branch_exists, _ = await _run_git(
        ["show-ref", "--verify", f"refs/heads/{worktree_branch}"],
        cwd=repo_root,
        check=False,
    )
    if not branch_exists:
        return DiffSummary(
            base_branch=base_branch,
            worktree_branch=worktree_branch,
            diff_stat="",
            changed_files=[],
            commits=[],
            diff="",
            truncated=False,
        )

    head_sha = branch_exists.split()[0]
    _, base_sha, _ = await _run_git(["rev-parse", "--verify", f"refs/heads/{base_branch}"], cwd=repo_root)
    compare_ref = f"{base_sha}...{head_sha}"
    _, stat_out, _ = await _run_git(["diff", "--stat", compare_ref], cwd=repo_root)
    _, name_status_out, _ = await _run_git(["diff", "--name-status", compare_ref], cwd=repo_root)
    changed_files: list[dict[str, str]] = []
    for line in name_status_out.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t", 1)
        if len(parts) == 2:
            changed_files.append({"status": parts[0].strip(), "path": parts[1].strip()})
        else:
            changed_files.append({"status": "M", "path": line.strip()})

    _, log_out, _ = await _run_git(
        ["log", "--format=%H%x09%h%x09%s", f"{base_sha}..{head_sha}"],
        cwd=repo_root,
    )
    commits: list[dict[str, str]] = []
    for line in log_out.splitlines():
        parts = line.split("\t", 2)
        if len(parts) == 3:
            commits.append({"sha": parts[0], "short_sha": parts[1], "message": parts[2]})

    _, diff_out, _ = await _run_git(["diff", compare_ref], cwd=repo_root)

    dirty_status = ""
    if worktree_path and Path(worktree_path).exists():
        _, dirty_status, _ = await _run_git(["status", "--porcelain", "-uall"], cwd=worktree_path)
        if dirty_status:
            _, dirty_diff, _ = await _run_git(["diff", "HEAD"], cwd=worktree_path)
            diff_out += f"\n\n# 未提交文件（阻止合并）\n{dirty_status}\n{dirty_diff}"

    truncated = False
    if len(diff_out) > MAX_DIFF_CHARS:
        diff_out = diff_out[:MAX_DIFF_CHARS] + "\n...（Diff 过长，已安全截断）"
        truncated = True

    return DiffSummary(
        base_branch=base_branch,
        worktree_branch=worktree_branch,
        diff_stat=stat_out.strip(),
        changed_files=changed_files,
        commits=commits,
        diff=diff_out,
        truncated=truncated,
        head_sha=head_sha,
        base_sha=base_sha,
        dirty_status=dirty_status,
    )


async def cleanup_worktree(
    repo_dir: str | Path,
    worktree_branch: str,
    worktree_path: str | Path,
    *,
    delete_branch: bool = True,
) -> bool:
    """安全移除隔离 Worktree 目录并清理临时分支。"""
    repo_root = str(Path(repo_dir).resolve())
    wt_dir = Path(worktree_path).resolve() if worktree_path else None

    if wt_dir is not None and wt_dir.exists():
        await _run_git(["worktree", "remove", "--force", str(wt_dir)], cwd=repo_root, check=False)
        if wt_dir.exists():
            shutil.rmtree(wt_dir, onerror=_remove_readonly)

    await _run_git(["worktree", "prune"], cwd=repo_root, check=False)

    if delete_branch and worktree_branch:
        await _run_git(["branch", "-D", worktree_branch], cwd=repo_root, check=False)
    return True


async def merge_worktree_branch(
    repo_dir: str | Path,
    base_branch: str,
    worktree_branch: str,
    worktree_path: str | Path,
    *,
    head_sha: str,
    base_sha: str,
    strategy: Literal["no-ff", "squash"] = "no-ff",
    auto_cleanup: bool = True,
    commit_message: str = "",
) -> tuple[str, bool]:
    """将隔离分支安全合并回主分支，内置脏工作区拦截与冲突自动回滚。

    返回 (merge_commit_sha, cleaned_up)。
    """
    repo_root = str(Path(repo_dir).resolve())

    # 1) 若主工作区有未提交修改，拒绝合并以防覆盖用户代码
    _, main_status, _ = await _run_git(["status", "--porcelain"], cwd=repo_root)
    if main_status.strip():
        raise WorktreeError(
            "主工作区存在未提交的本地修改，已拒绝自动合并。请先提交或暂存（git stash）后再点击合并。"
        )

    # 2) 确保当前位于基线分支
    _, current_branch, _ = await _run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_root)
    if current_branch.strip() != base_branch:
        raise WorktreeError(
            f"主仓库当前分支为 `{current_branch}`，与协作基线分支 `{base_branch}` 不一致，请切换回 `{base_branch}` 后合并。"
        )

    # 只合并已审阅的提交，不自动提交验收产物。
    _, current_base, _ = await _run_git(["rev-parse", "HEAD"], cwd=repo_root)
    _, current_head, _ = await _run_git(["rev-parse", "--verify", f"refs/heads/{worktree_branch}"], cwd=repo_root)
    if current_base != base_sha or current_head != head_sha or await clean_head(worktree_path) != head_sha:
        raise WorktreeError("主分支或协作分支已变化，请刷新 Diff 后重新审阅。")

    _, commits_out, _ = await _run_git(["log", "-1", "--oneline", f"{base_sha}..{head_sha}"], cwd=repo_root)
    if not commits_out.strip():
        cleaned = False
        if auto_cleanup:
            cleaned = await cleanup_worktree(repo_root, worktree_branch, worktree_path, delete_branch=True)
        _, head_sha, _ = await _run_git(["rev-parse", "HEAD"], cwd=repo_root)
        return head_sha.strip(), cleaned

    msg = (commit_message or f"merge: integrate {worktree_branch} into {base_branch}").strip()
    git_identity = ["-c", "user.name=Multi-Agent Platform", "-c", "user.email=multi-agent@local"]

    if strategy == "squash":
        rc, _, merge_err = await _run_git(
            ["merge", "--squash", head_sha],
            cwd=repo_root,
            check=False,
        )
        if rc != 0:
            await _run_git(["merge", "--abort"], cwd=repo_root, check=False)
            await _run_git(["reset", "--merge"], cwd=repo_root, check=False)
            raise WorktreeError(f"压缩合并发生冲突，已自动回滚并保留隔离分支 `{worktree_branch}`：{merge_err}")
        await _run_git([*git_identity, "commit", "-m", msg], cwd=repo_root)
    else:
        rc, out, merge_err = await _run_git(
            [*git_identity, "merge", "--no-ff", head_sha, "-m", msg],
            cwd=repo_root,
            check=False,
        )
        if rc != 0:
            await _run_git(["merge", "--abort"], cwd=repo_root, check=False)
            raise WorktreeError(
                f"合并发生冲突，已自动执行 `git merge --abort` 保护主分支，"
                f"隔离分支 `{worktree_branch}` 已保留供排查：{merge_err or out}"
            )

    _, merge_sha, _ = await _run_git(["rev-parse", "HEAD"], cwd=repo_root)
    cleaned = False
    if auto_cleanup:
        cleaned = await cleanup_worktree(repo_root, worktree_branch, worktree_path, delete_branch=True)
    return merge_sha.strip(), cleaned


async def discard_worktree(
    repo_dir: str | Path,
    worktree_branch: str,
    worktree_path: str | Path,
) -> bool:
    """丢弃隔离分支及其对应的 Worktree 目录。"""
    return await cleanup_worktree(repo_dir, worktree_branch, worktree_path, delete_branch=True)
