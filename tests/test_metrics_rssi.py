"""Wi-Fi signal (dBm) samples in the metrics store."""

from __future__ import annotations

from metrics import Metrics

DAY = 86400
T0 = 1_700_006_400.0  # midnight UTC


def test_add_rssi_one_sample_per_minute(tmp_path):
    m = Metrics(str(tmp_path / "metrics.json"))
    m.add_rssi("0xff57020000000031", -60, now=T0)
    m.add_rssi("0xff57020000000031", -90, now=T0 + 30)
    m.add_rssi("0xff57020000000031", -70, now=T0 + 61)
    m.add_rssi("0xff57020000000031", "bad", now=T0 + 200)
    summary = m.rssi_summary("0xff57020000000031", T0 + 300)
    assert summary["avg_24h"] == -65.0
    assert summary["today"] == -65.0
    assert summary["hourly"] == [[T0, -65.0]]


def test_rssi_summary_averages(tmp_path):
    m = Metrics(str(tmp_path / "metrics.json"))
    ieee = "0xff57020000000032"
    for day in range(1, 8):
        m.add_rssi(ieee, -60, now=T0 - day * DAY + 3600)
    m.add_rssi(ieee, -75, now=T0 + 3600)
    m.add_rssi(ieee, -73, now=T0 + 7200)
    summary = m.rssi_summary(ieee, T0 + 8000)
    assert summary["today"] == -74.0
    assert summary["avg_week"] == -60.0
    assert summary["avg_24h"] == -74.0


def test_rssi_survives_save_and_load(tmp_path):
    path = str(tmp_path / "metrics.json")
    m = Metrics(path)
    m.add_rssi("0xff57020000000031", -61, now=T0)
    m.save(force=True)
    again = Metrics(path)
    again.load()
    assert again.rssi_summary("0xff57020000000031", T0 + 60)["today"] == -61.0


def test_empty_summary(tmp_path):
    m = Metrics(str(tmp_path / "metrics.json"))
    assert m.rssi_summary("0xff57020000000099", T0) == {"avg_24h": None, "avg_week": None, "today": None, "hourly": []}
