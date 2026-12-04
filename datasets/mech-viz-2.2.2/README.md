# Mech-Viz 2.2.2 轨迹规划测试集

- `projects/` 包含 1,638 个独立方案，每个由 `.msoln` 和 `project/project.viz` 组成。本地审核副本还保留同目录的机器人模型包。
- `simulation-results.xlsx` 是最终台账，覆盖官方清单中的 1,640 个型号。
- `simulation-results.jsonl` 是每型号一条的仿真记录，状态为 `pass`、`fail` 或 `blocked`。

迁移时保留完整方案目录。可用 Mech-Viz 2.2.2 打开方案并确认机器人模型可加载。模型包在本地审核副本中可用，公开 Git 记录默认忽略厂商模型包。
