"""FLBridge opens an input for both virtual ports.

FL Studio routes ``device.midiOutSysex`` by PORT NUMBER, and its MIDI settings
cannot disable a single output device. When both loopMIDI ports carry the same
port number (the common setup), FL's replies can arrive on either name. The
bridge therefore listens on both inputs instead of assuming the "from FL" one.
"""

import types

from fl_studio_mcp import connection


class FakePort:
    def __init__(self, name, callback=None):
        self.name = name
        self.callback = callback
        self.closed = False

    def close(self):
        self.closed = True


def _fake_mido(outputs, inputs):
    opened = {"out": [], "in": []}

    def open_output(name):
        port = FakePort(name)
        opened["out"].append(port)
        return port

    def open_input(name, callback=None):
        port = FakePort(name, callback)
        opened["in"].append(port)
        return port

    return types.SimpleNamespace(
        get_output_names=lambda: outputs,
        get_input_names=lambda: inputs,
        open_output=open_output,
        open_input=open_input,
    ), opened


def test_bridge_listens_on_both_ports(monkeypatch):
    mido, opened = _fake_mido(
        ["Microsoft GS Wavetable Synth 0", "FLStudioMCP RX 1", "FLStudioMCP TX 2"],
        ["FLStudioMCP RX 0", "FLStudioMCP TX 1"],
    )
    monkeypatch.setattr(connection, "mido", mido)
    b = connection.FLBridge()
    b.open()

    assert [p.name for p in opened["in"]] == ["FLStudioMCP TX 1", "FLStudioMCP RX 0"]
    assert all(p.callback == b._on_midi for p in opened["in"])
    assert [p.name for p in opened["out"]] == ["FLStudioMCP RX 1"]
    b.close()
    assert all(p.closed for p in opened["in"]) and opened["out"][0].closed


def test_bridge_does_not_open_the_same_port_twice(monkeypatch):
    mido, opened = _fake_mido(["FLStudioMCP RX 1"], ["FLStudioMCP RX 0"])
    monkeypatch.setattr(connection, "mido", mido)
    monkeypatch.setenv("FLSTUDIO_MCP_PORT_FROM_FL", "FLStudioMCP RX")
    b = connection.FLBridge()
    b.open()
    assert len(opened["in"]) == 1
    b.close()


def test_heartbeat_from_either_port_marks_fl_alive(monkeypatch):
    mido, opened = _fake_mido(["FLStudioMCP RX 1"], ["FLStudioMCP TX 1", "FLStudioMCP RX 0"])
    monkeypatch.setattr(connection, "mido", mido)
    b = connection.FLBridge()
    b.open()

    class Msg:
        type = "sysex"

        def __init__(self, data):
            self.data = data

    body = connection.protocol.encode_message(
        connection.protocol.DIR_HEARTBEAT, "00000000", {"v": 2})
    # Deliver through the "wrong" (RX) input, as FL does in this setup.
    fallback = opened["in"][1]
    fallback.callback(Msg(list(body)))

    assert b.is_alive() is True
    b.close()
