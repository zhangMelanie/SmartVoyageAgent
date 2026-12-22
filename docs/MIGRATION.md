# 从课程目录迁移到独立项目

> 迁移日期：2026-12-22

## 1. 迁移结果

| 项目 | 路径 |
| --- | --- |
| 新项目位置 | `SmartVoyage` |
| 旧项目位置（保留为备份） | `<旧项目本地备份路径>` |
| 项目虚拟环境 | `SmartVoyage\.venv`（Python 3.11，已复制） |
| Milvus 数据 | `SmartVoyage\data\milvus`（已复制，后扩容至 61 条旅游团数据） |
| MySQL | 仍使用本机 `localhost:3306/travel_rag`，不随目录迁移 |

## 2. 已迁移的配置

- `04-代码/.claude/settings.local.json` → `.claude/settings.local.json`
  （保留了 `py_compile` 的本地权限规则）
- `04-代码/.idea/dataSources.xml`、`dataSources.local.xml`、`sqldialects.xml` → `.idea/`
  （保留了 PyCharm 的 `local_mysql` 数据源，指向 `localhost:3306`）
- 新建 `.vscode/settings.json`
  （默认解释器指向 `.venv\Scripts\python.exe`，并加入项目根目录到分析路径）

## 3. 未迁移的内容

| 内容 | 原因 |
| --- | --- |
| `04-代码/requirements.txt`、`requirements_no_mysqlclient.txt` | 课程全量依赖，本项目已使用自己锁定的 `requirements.txt` |
| `04-代码/.idea/workspace.xml` 等 | 旧工程的工作区状态，可能与新路径冲突 |
| `04-代码/.vscode/settings.json` | 旧配置指向 `00-full-code/smartvoyage`，已在新项目重建 |
| `logs/`、`__pycache__/` | 运行产物，新项目重新生成 |

## 4. 迁移后验证

- [x] `.venv\Scripts\python.exe -V` → Python 3.11.0
- [x] `pymilvus / milvus_lite / faiss / langchain / python_a2a / mysql.connector` 导入正常
- [x] Milvus Lite 从新路径启动成功，`tour_groups` 初始 21 条（2026-12-22 晚扩容至 61 条）
- [x] 语义检索正常：`亲子游 + 北京` 返回「北京环球影城+故宫4日游」等
- [x] `scripts/run_all.py` 全量启动 + 一次完整对话（2026-12-22，网页 200，旅游团 RAG 正常）

## 5. 如何打开新项目

### VSCode

直接打开 `SmartVoyage`，`.vscode/settings.json` 已把解释器指向 `.venv`。

### PyCharm

1. `File → Open` 选择 `SmartVoyage`；
2. `Settings → Project → Python Interpreter` 选择 `.venv\Scripts\python.exe`；
3. 如果 Database 面板里的 `local_mysql` 没有自动出现，按以下信息重建：
   - Host: `localhost`
   - Port: `3306`
   - User: `root`
   - Database: `travel_rag`

## 6. 换机器 / 重建环境

`.venv` 不建议跨机器复制。新机器上：

```bat
cd SmartVoyage
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

然后：

1. 准备 MySQL 8，创建/导入 `travel_rag`（见 `scripts/sql/`）；
2. 设置环境变量 `DASHSCOPE_API_KEY`；
3. 启动 Milvus Lite：`scripts\start_milvus.bat`；
4. 首次运行：`.venv\Scripts\python.exe -m scripts.sql.init_tour_group_rag`；
5. 一键启动：`.venv\Scripts\python.exe -m scripts.run_all`。

## 7. 旧目录怎么处理

建议在新位置稳定使用 1～2 周后再删除旧目录。删除前确认：

- 新位置能完整跑通所有示例问题；
- 没有代码只存在于旧目录；
- MySQL 数据不在项目目录里（删目录不会影响数据库）；
- 系统环境变量 `DASHSCOPE_API_KEY` 不受影响。

旧目录当前保留为备份，不占用运行资源。