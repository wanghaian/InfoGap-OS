# InfoGap-OS

[简体中文](README.md) · [MIT](LICENSE)

Turn RSS signals into ranked ideas, review decisions and testable plans with a reproducible local pipeline.

![InfoGap-OS example](docs/preview.png)

## Offline demo

Use Python 3.12. The demo uses the standard library, a [local feed](tests/fixtures/sample.rss) and deterministic rules. No API key is required.

```sh
python3 run.py scan
python3 web_server.py
```

Open [the dashboard](http://127.0.0.1:5173/web/) after the scan. Two sample signals produce two cards. Compare the decisions in `reports/latest.md` with the structured output in `reports/opportunities.json`. Each run keeps its quality report under `runs/`. Generated project materials go to `projects/`. Scores are suggestions for manual validation. The tool does not post listings.

## Optional sources

Review `config.example.json` before using `python3 run.py scan --config config.example.json` or `python3 web_server.py --config config.example.json`. These commands allow network requests. Scheduled scanning is off by default. If you enable model processing, the configured provider receives inputs. Store credentials in environment variables and keep runtime outputs private.

Run `python3 -m unittest discover -s tests` to test the pipeline.

## License

[MIT](LICENSE). Keep the copyright and license notices when redistributing the software.
