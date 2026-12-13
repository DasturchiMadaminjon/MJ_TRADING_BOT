"""scripts/backtest_r.py: CLI qobig'i (ma'lumot yuklash, sozlama, hisobot).

Tarmoq va Telegram ishlatilmaydi: yuklovchi va signal generatori inyeksiya qilinadi.
Maxfiy qiymatlar (token, kalitlar) hech qachon chiqishga tushmasligi tekshiriladi.
"""

import csv
from pathlib import Path
from typing import Any, List, Optional

import pandas as pd
import pytest

from scripts import backtest_r as cli


def synthetic(n: int = 400, start: str = "2026-01-05") -> Any:
    idx = pd.date_range(start, periods=n, freq="15min", tz="UTC")
    close = pd.Series(100.0, index=idx)
    return pd.DataFrame(
        {
            "open": close,
            "high": close + 0.2,
            "low": close - 0.2,
            "close": close,
            "volume": 1.0,
        }
    )


class Sig:
    direction = "buy"
    entry = 100.0
    sl = 99.0
    tp1 = 101.5
    quality = 90.0


def fake_generate_factory(cfg: Any, tf: str) -> Any:
    def generate(window: Any, symbol: str, htf: Any) -> Optional[Sig]:
        return None

    return generate


def write_csv(path: Path, df: Any) -> None:
    out = df.copy()
    out.insert(0, "timestamp", (out.index.astype("int64") // 10**6).astype("int64"))
    out.to_csv(path, index=False)


class TestParser:
    def test_defaults(self) -> None:
        args = cli.build_parser().parse_args([])
        assert args.source == "yahoo"
        assert args.cost_bps == pytest.approx(10.0)
        assert args.max_hold == 50 and args.window == 200
        assert args.split == pytest.approx(0.5)
        assert args.min_quality is None and args.tf is None

    def test_rejects_negative_cost(self) -> None:
        with pytest.raises(SystemExit):
            cli.build_parser().parse_args(["--cost-bps", "-1"])

    def test_rejects_bad_split_and_source(self) -> None:
        for bad in (["--split", "1.0"], ["--split", "0"], ["--source", "telegram"]):
            with pytest.raises(SystemExit):
                cli.build_parser().parse_args(bad)

    def test_symbols_are_split_by_comma(self) -> None:
        args = cli.build_parser().parse_args(["--symbols", "EUR/USD, XAU/USD"])
        assert args.symbols == ["EUR/USD", "XAU/USD"]


class TestConfig:
    def test_missing_file_gives_empty_config(self, tmp_path: Path) -> None:
        assert cli.load_config(str(tmp_path / "yoq.yaml")) == {}

    def test_reads_yaml_mapping(self, tmp_path: Path) -> None:
        p = tmp_path / "s.yaml"
        p.write_text("timeframe: 1h\nsymbols: [EUR/USD]\n", encoding="utf-8")
        assert cli.load_config(str(p))["timeframe"] == "1h"

    def test_non_mapping_yaml_is_rejected(self, tmp_path: Path) -> None:
        p = tmp_path / "s.yaml"
        p.write_text("- a\n- b\n", encoding="utf-8")
        with pytest.raises(ValueError):
            cli.load_config(str(p))

    def test_symbols_from_list_dict_or_argument(self) -> None:
        assert cli.resolve_symbols({"symbols": ["A", "B"]}, None) == ["A", "B"]
        assert cli.resolve_symbols({"symbols": {"A": {}, "B": {}}}, None) == ["A", "B"]
        assert cli.resolve_symbols({"symbols": ["A"]}, ["Z"]) == ["Z"]
        assert cli.resolve_symbols({}, None) == []

    def test_settings_precedence_argument_then_config_then_default(self) -> None:
        cfg = {"timeframe": "1h", "smc": {"min_quality": 80}}
        assert cli.resolve_timeframe(cfg, None) == "1h"
        assert cli.resolve_timeframe(cfg, "5m") == "5m"
        assert cli.resolve_timeframe({}, None) == "15m"
        assert cli.resolve_min_quality(cfg, None) == 80.0
        assert cli.resolve_min_quality(cfg, 60.0) == 60.0
        assert cli.resolve_min_quality({}, None) == 75.0


class TestHtfRule:
    def test_higher_timeframe_gives_pandas_rule(self) -> None:
        assert cli.htf_rule("15m", "1h") == "1h"
        assert cli.htf_rule("1h", "4h") == "4h"
        assert cli.htf_rule("4h", "1d") == "1D"

    def test_not_higher_means_no_resample(self) -> None:
        assert cli.htf_rule("1d", "1d") is None
        assert cli.htf_rule("1h", "15m") is None
        assert cli.htf_rule("7m", "1h") is None


class TestCsvLoader:
    def test_loads_and_normalizes(self, tmp_path: Path) -> None:
        write_csv(tmp_path / "EUR_USD.csv", synthetic(50))
        df = cli.load_csv(str(tmp_path), "EUR/USD")
        assert df is not None and len(df) == 50 and str(df.index.tz) == "UTC"

    def test_missing_file_returns_none(self, tmp_path: Path) -> None:
        assert cli.load_csv(str(tmp_path), "XAU/USD") is None

    def test_since_filter(self, tmp_path: Path) -> None:
        write_csv(tmp_path / "EUR_USD.csv", synthetic(300))
        df = cli.load_csv(str(tmp_path), "EUR/USD", since="2026-01-06")
        assert df is not None and df.index[0] >= pd.Timestamp("2026-01-06", tz="UTC")

    def test_csv_name_does_not_escape_directory(self, tmp_path: Path) -> None:
        assert cli.csv_name("../../etc/passwd") == "etc_passwd.csv"
        assert cli.csv_name("EUR/USD") == "EUR_USD.csv"


class TestMain:
    def run(self, tmp_path: Path, *extra: str, generate: Any = None) -> Any:
        write_csv(tmp_path / "EUR_USD.csv", synthetic(400))
        argv = [
            "--source",
            "csv",
            "--csv-dir",
            str(tmp_path),
            "--symbols",
            "EUR/USD",
            "--config",
            str(tmp_path / "yoq.yaml"),
            *extra,
        ]
        return cli.main(argv, generate_factory=generate or fake_generate_factory)

    def test_prints_a_report_and_returns_zero(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert self.run(tmp_path) == 0
        out = capsys.readouterr().out
        assert "BACKTEST" in out and "EUR/USD" in out and "XULOSA" in out

    def test_no_data_at_all_returns_error_code(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        argv = ["--source", "csv", "--csv-dir", str(tmp_path), "--symbols", "NOPE"]
        argv += ["--config", str(tmp_path / "yoq.yaml")]
        assert cli.main(argv, generate_factory=fake_generate_factory) == 2
        assert "ma'lumot" in capsys.readouterr().out.lower()

    def test_secrets_in_config_never_reach_the_output(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        cfg = tmp_path / "s.yaml"
        cfg.write_text(
            "telegram_token: SECRET-TOKEN-123\nsymbols: [EUR/USD]\n"
            "api:\n  key: SECRET-KEY-456\n",
            encoding="utf-8",
        )
        write_csv(tmp_path / "EUR_USD.csv", synthetic(400))
        argv = ["--source", "csv", "--csv-dir", str(tmp_path), "--config", str(cfg)]
        assert cli.main(argv, generate_factory=fake_generate_factory) == 0
        captured = capsys.readouterr()
        assert "SECRET" not in captured.out + captured.err

    def test_trades_csv_is_written_when_requested(self, tmp_path: Path) -> None:
        def factory(cfg: Any, tf: str) -> Any:
            def generate(window: Any, symbol: str, htf: Any) -> Optional[Sig]:
                return Sig() if len(window) == 200 else None

            return generate

        df = synthetic(400)
        rows = [(100.0, 100.3, 99.8, 100.1)] * 5 + [(100.1, 101.9, 100.0, 101.7)]
        tail = pd.DataFrame(
            rows,
            index=pd.date_range(
                df.index[-1] + pd.Timedelta(minutes=15), periods=6, freq="15min"
            ),
            columns=["open", "high", "low", "close"],
        ).assign(volume=1.0)
        write_csv(tmp_path / "EUR_USD.csv", pd.concat([df, tail]))
        out_file = tmp_path / "trades.csv"
        argv = ["--source", "csv", "--csv-dir", str(tmp_path), "--symbols", "EUR/USD"]
        argv += ["--config", str(tmp_path / "yoq.yaml"), "--csv-out", str(out_file)]
        argv += ["--max-hold", "10", "--cost-bps", "0"]
        assert cli.main(argv, generate_factory=factory) == 0
        with open(out_file, newline="", encoding="utf-8") as fh:
            rows_out: List[dict[str, str]] = list(csv.DictReader(fh))
        assert rows_out, "kamida bitta savdo yozilishi kerak"
        assert {"symbol", "direction", "kind", "r_gross", "r_net"} <= set(rows_out[0])
        assert rows_out[0]["kind"] in ("TP", "SL", "TIMEOUT")

    def test_symbol_without_file_is_reported_but_others_run(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_csv(tmp_path / "EUR_USD.csv", synthetic(400))
        argv = ["--source", "csv", "--csv-dir", str(tmp_path)]
        argv += ["--symbols", "EUR/USD,XAU/USD", "--config", str(tmp_path / "yoq.yaml")]
        assert cli.main(argv, generate_factory=fake_generate_factory) == 0
        out = capsys.readouterr().out
        assert "XAU/USD" in out and "ma'lumot yo'q" in out

    def test_default_generator_wires_the_real_indicator(self) -> None:
        gen = cli.default_generate_factory({"smc": {"min_quality": 50.0}}, "15m")
        window = synthetic(200)
        sig = gen(window, "EUR/USD", None)
        assert sig is None or hasattr(sig, "direction")
