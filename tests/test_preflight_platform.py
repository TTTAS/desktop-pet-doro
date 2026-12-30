"""Display checks and startup notices for Qt platform backends."""

import importlib.util
import sys

import pytest

from doro_app.preflight import preflight_check, unavailable_platform_features


@pytest.fixture
def no_display(monkeypatch):
    for key in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM", "DORO_MOUSE", "DORO_A11Y"):
        monkeypatch.delenv(key, raising=False)


@pytest.mark.parametrize("platform", ["offscreen", "minimal"])
def test_headless_linux_starts_without_display(monkeypatch, no_display, platform):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("QT_QPA_PLATFORM", platform)

    errors, _ = preflight_check()
    assert not errors
    assert unavailable_platform_features(platform) == [
        "在真實螢幕上顯示 Doro",
        "追蹤系統游標",
        "自動點擊滑鼠",
        "讀取前景視窗中的按鈕和其他元件",
    ]


def test_linux_still_requires_display_by_default(monkeypatch, no_display):
    monkeypatch.setattr(sys, "platform", "linux")
    errors, _ = preflight_check()
    assert any("找不到顯示伺服器" in error for error in errors)


@pytest.mark.parametrize("display, platform", [("DISPLAY", "xcb"), ("WAYLAND_DISPLAY", "wayland")])
def test_linux_desktop_only_reports_windows_features(monkeypatch, no_display, display, platform):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv(display, ":1")
    errors, _ = preflight_check()
    assert not errors
    assert unavailable_platform_features(platform) == [
        "自動點擊滑鼠",
        "讀取前景視窗中的按鈕和其他元件",
    ]


def test_windows_desktop_does_not_need_linux_display(monkeypatch, no_display):
    monkeypatch.setattr(sys, "platform", "win32")
    errors, _ = preflight_check()
    assert not errors

    installed = {"pynput", "uiautomation"}
    monkeypatch.setattr(
        importlib.util, "find_spec", lambda name: name if name in installed else None
    )
    assert unavailable_platform_features("windows") == []
    installed.remove("pynput")
    assert unavailable_platform_features("windows") == ["自動點擊滑鼠"]
