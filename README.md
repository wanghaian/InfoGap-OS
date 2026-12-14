# InfoGap OS · 从公开信号到需求验证

[English](README.en.md) · [MIT](LICENSE)

Turn RSS signals into ranked ideas, review decisions and testable plans with a reproducible local pipeline.

一条热门讨论，值得花时间做成产品吗？InfoGap OS 从来源去重开始，记录打分理由、风险判断、定价草案和验证动作。你可以逐步检查一条建议的来历，再决定是否做小规模验证。

![离线样例的处理流程。每个阶段都可以结合本次运行的输出复核。](docs/preview.png)

_离线样例的处理流程。每个阶段都可以结合本次运行的输出复核。_

## 用两条样例跑一次

建议使用 Python 3.12。默认配置 [demo.json](demo.json) 读取[本地 RSS 样例](tests/fixtures/sample.rss)，只用 Python 标准库和本地规则，无需密钥。

```sh
python3 run.py scan
python3 web_server.py
```

打开 [本地仪表盘](http://127.0.0.1:5173/web/)，查看两张机会卡。先读第一张的打分理由，再对照另一张的风险判断。点击“立即扫描”可以重新运行。分数用于安排验证顺序，实际需求仍需通过访谈或小规模试验确认。程序不会代你登录平台或发布商品。

## 从结果追溯到输入

| 想查看什么 | 本地文件 |
| --- | --- |
| 建议、评分和判断理由 | `reports/latest.md` |
| 结构化机会卡、采集统计 | `reports/opportunities.json`、`reports/run_metadata.json` |
| 单次运行记录和质量检查 | `runs/<timestamp>/05_quality_report.json` 及同目录文件 |
| 可供人工复核的交付计划与文案 | `projects/` |

仪表盘的“硬删除”会改写最新机会卡文件和数量统计。保留历史结果时请先做好备份。

## 按需接入公开信息源

先查看 [在线配置示例](config.example.json) 中的来源和关键词。下面的扫描命令和网页服务使用在线配置，会访问已启用的来源。

```sh
python3 run.py validate-config config.example.json
python3 run.py scan --config config.example.json
python3 web_server.py --config config.example.json
```

定时扫描默认关闭。网页服务可用 `--scan-interval-min 360` 每六小时扫描一次，用 `--scan-interval-min 0` 关闭定时扫描。仅在本机使用仪表盘。

启用 `ai_agents.enabled` 后，模型服务会收到待处理的内容。只在本地配置中填写服务参数，密钥通过环境变量提供。不要上传运行记录、验证数据或个人配置。

## 开发与测试

```sh
python3 run.py agents
python3 -m unittest discover -s tests
```

## 许可

本项目采用 [MIT 许可证](LICENSE)。分发时请保留版权和许可声明。
