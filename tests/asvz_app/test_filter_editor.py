# ============================================================
# File:        tests/asvz_app/test_filter_editor.py
# Version:     0.1.0
# Description: Tests for the FilterEditor widget.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import time

from asvz_core.models.subscription import LessonFilter
from asvz_app.widgets.filter_editor import FilterEditor


def test_filter_editor_set_seed(qtbot):
    """FilterEditor enables a switch only when its seed value is non-None."""
    editor = FilterEditor()
    qtbot.addWidget(editor)

    seed = LessonFilter(
        sport_name="Volleyball",
        weekday=1,
        start_time=time(18, 0),
        facility_name="Polyterrasse",
    )
    editor.setSeed(seed)

    expected_on = {"sport_name", "weekday", "start_time", "facility_name"}
    for field_name, switch in editor._switches.items():
        if field_name in expected_on:
            assert switch.isChecked(), f"{field_name} should be ON"
        else:
            assert not switch.isChecked(), f"{field_name} should be OFF"


def test_filter_editor_all_fields_on(qtbot):
    """FilterEditor returns full filter when all switches are ON."""
    editor = FilterEditor()
    qtbot.addWidget(editor)

    seed = LessonFilter(
        sport_name="Volleyball",
        weekday=1,
        start_time=time(18, 0),
        facility_name="Polyterrasse",
    )
    editor.setSeed(seed)

    result = editor.filter()
    assert result.sport_name == "Volleyball"
    assert result.weekday == 1
    assert result.start_time == time(18, 0)
    assert result.facility_name == "Polyterrasse"


def test_filter_editor_toggle_field_off(qtbot):
    """FilterEditor sets field to None when switch is toggled OFF."""
    editor = FilterEditor()
    qtbot.addWidget(editor)

    seed = LessonFilter(
        sport_name="Volleyball",
        weekday=1,
        start_time=time(18, 0),
        facility_name="Polyterrasse",
    )
    editor.setSeed(seed)

    editor._switches["weekday"].setChecked(False)
    result = editor.filter()
    assert result.weekday is None
    assert result.sport_name == "Volleyball"


def test_filter_editor_emits_changed_signal(qtbot):
    """FilterEditor emits changed signal when a switch toggles."""
    editor = FilterEditor()
    qtbot.addWidget(editor)

    seed = LessonFilter(weekday=1)
    editor.setSeed(seed)

    with qtbot.waitSignal(editor.changed):
        editor._switches["weekday"].setChecked(False)


def test_filter_editor_empty_when_all_off(qtbot):
    """FilterEditor returns all-None filter when all switches are OFF."""
    editor = FilterEditor()
    qtbot.addWidget(editor)

    seed = LessonFilter(
        sport_name="Volleyball",
        weekday=1,
    )
    editor.setSeed(seed)

    for switch in editor._switches.values():
        switch.setChecked(False)

    result = editor.filter()
    assert result.is_empty()
