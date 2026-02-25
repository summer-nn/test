# GitLab 周提交审查脚本

用于审查“上周一 12:00 到本周一 12:00”这段时间内，名单成员是否满足以下任一条件：

1. 代码文件累计变更（新增+删除）至少 50 行；
2. 或提交过文档（如 `.md` / `.docx` / `.pdf` 等）。

若有人未达标，会输出未达标名单。

## 使用方法

```bash
python3 gitlab_weekly_audit.py --members members.txt --repo /path/to/repo
```

- `--members`：成员名单文件（必填）
- `--repo`：要审查的 Git 仓库路径（默认当前目录）
- `--from` / `--to`：可选，自定义审查时间（必须同时提供）

### 自定义时间示例

```bash
python3 gitlab_weekly_audit.py \
  --members members.txt \
  --repo /path/to/repo \
  --from "2026-02-16 12:00:00" \
  --to "2026-02-23 12:00:00"
```

## 名单格式

参考 `members.example.txt`。

支持以下形式：

- `姓名 <邮箱>`
- `邮箱`
- `姓名`

脚本会按提交中的 author name / author email 匹配名单。
