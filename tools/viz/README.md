# Mech-Viz 工具记录

`reference/` 收录了本次实际使用过的实现，便于拆解和移植。脚本中的工作目录和 Codex 运行时路径使用占位符，仍依赖原流程的临时清单和检查点。导入新环境时先从少量型号核验，当前整理版没有做跨机端到端运行验证。

| 文件 | 用途 |
| --- | --- |
| `generate.py` | 从型号清单、运动学参数及模板生成全轴轨迹。 |
| `complete-model-downloads.py` | 从厂商接口下载模型，按厂商 MD5 或存储端 CRC64 校验并记录差异。 |
| `package-models.py` | 按原生样例结构封装模型、运动学参数、配置与预览图。 |
| `audit-models.py` | 核对机器人依赖、限位和轨迹轴数。 |
| `simulate-all-owned.py` | 后台启动 Mech-Viz，绑定当前进程的 RPC 服务，按日志判定并保存断点。 |
| `build-simulation-report.mjs`、`simulation-report-worker.ps1` | 从仿真记录生成 Excel 并发布结果。 |

运行依赖包括 Mech-Viz 2.2.2、本机通信组件、Python、CBOR 库以及生成 Excel 所用的 Codex 捆绑 Node 运行时和 Artifact Tool。公开仓库的工程清单、最终台账和 JSONL 可独立查看。
