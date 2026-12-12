import openminion
import night_shift


def test_package_versions() -> None:
    assert openminion.__version__ == "0.1.26"
    assert night_shift.__version__ == "0.1.0"


def test_default_timezone_is_utc(tmp_path, monkeypatch) -> None:
    from night_shift.config import NightShiftConfig

    monkeypatch.delenv("NIGHT_SHIFT_TZ", raising=False)
    cfg = NightShiftConfig.from_env(root=tmp_path)
    assert cfg.timezone == "UTC"
