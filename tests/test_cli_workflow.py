"""Exercise the bundled deterministic workflow without a live game."""
import base64
import runpy
from pathlib import Path
from unittest.mock import Mock

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "skill/enikk-cli/scripts/mission.py"
mission = runpy.run_path(str(SCRIPT))["mission"]


def observed(*texts):
    return {"ok": True, "result": {
        "jpeg": base64.b64encode(b"mission frame").decode("ascii"),
        "ui_elements": [{"text": text, "center": [50, 60]} for text in texts],
    }}


@pytest.mark.parametrize(("responses", "reason", "actions", "certainty"), [
    ([observed("Loading Screen"), observed("Mission Ready", "Finish Mission"),
      {"ok": True}, observed("Mission Complete")], "complete", 1, "verified"),
    ([observed("Mission Complete")], "complete", 0, "no_input"),
    ([observed("Mission Ready", "Finish Mission", "Finish Mission")], "ambiguous_screen_or_target", 0, "no_input"),
    ([observed("Unexpected Dialog", "Mission Ready", "Finish Mission")], "unexpected_dialog", 0, "no_input"),
    ([observed("Mission Ready", "Finish Mission"), {"ok": False, "error": {"code": "ACTION_UNCERTAIN"}},
      observed("Mission Ready", "Finish Mission")], "ACTION_UNCERTAIN", 1, "unknown"),
])
def test_mission_branches(responses, reason, actions, certainty, tmp_path):
    image = tmp_path / "mission.jpeg"
    call = Mock(side_effect=responses)
    result = mission(call, 42, image, pause=0)
    assert result["reason"] == reason
    assert result["outcome_certainty"] == certainty
    assert result["screenshot_path"] == str(image)
    assert image.read_bytes() == b"mission frame"
    assert sum(command.args[0] == "action" for command in call.call_args_list) == actions
