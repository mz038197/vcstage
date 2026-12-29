"""A sample that leaves a reply. test_nothing_left.py runs it. pytest does not collect this file."""

from fake_platform import SILENT
from test_chat_images import platform  # noqa: F401 (platform is a fixture)
from test_reply_stream import chat_in_thread


def test_leaves_a_reply(platform):  # noqa: F811
    platform.reply = SILENT
    chat_in_thread("看")
    assert platform.asked.wait(5)
