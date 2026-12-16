import json

import pytest

from inkplayer.core.config import AppConfig, BeautyConfig, ConfigError, load_config, save_config


def test_missing_file_gives_defaults(tmp_path):
    assert load_config(tmp_path / "none.json") == AppConfig()


def test_old_config_missing_new_fields_still_loads(tmp_path):
    # 升级后新增的配置项不能让旧配置文件失效
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"asr": {"device": "cpu"}}), encoding="utf-8")
    cfg = load_config(path)
    assert cfg.asr.device == "cpu"
    assert cfg.asr.model == AppConfig().asr.model
    assert cfg.interpolation == AppConfig().interpolation
    assert cfg.custom_beauty == AppConfig().custom_beauty


def test_wrong_type_fails_loudly_with_field_name(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"interpolation": {"multiplier": "two"}}), encoding="utf-8")
    with pytest.raises(ConfigError, match="interpolation.multiplier"):
        load_config(path)


def test_corrupted_json_fails_loudly(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)


def test_hand_edited_integer_accepted_for_float_field(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"beauty": {"smooth": 1}}), encoding="utf-8")
    assert load_config(path).beauty.smooth == 1.0


def test_save_then_load_round_trip(tmp_path):
    path = tmp_path / "sub" / "config.json"
    cfg = AppConfig()
    cfg.translate.backend = "online"
    cfg.demosaic.command = ["lada-cli", "{input}", "{output}", "--fp16"]
    cfg.demosaic.mode = "full"
    cfg.demosaic.scan_interval_s = 1.5
    cfg.custom_beauty = BeautyConfig(smooth=0.66, contrast=0.25, blush=0.31, lip_tint=0.24, person_only=False)
    cfg.playlist = ["D:/videos/a.mp4", "D:/videos/b.mp4"]
    cfg.last_played = "D:/videos/a.mp4"
    save_config(cfg, path)
    assert load_config(path) == cfg
