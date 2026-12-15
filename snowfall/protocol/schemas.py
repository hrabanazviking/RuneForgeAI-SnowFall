"""Protocol v1 envelope schema, as data. SF-002 implements the codec."""
PROTOCOL_VERSION = 1
ENVELOPE_SCHEMA = {
    "type": "object",
    "required": ["version", "type", "session_id", "seq", "ts_mono_ms", "corr", "body"],
    "properties": {
        "version": {"type": "integer", "const": PROTOCOL_VERSION},
        "type": {"type": "string"},
        "session_id": {"type": "string"},
        "seq": {"type": "integer", "minimum": 0},
        "ts_mono_ms": {"type": "integer", "minimum": 0},
        "corr": {"type": ["string", "null"]},
        "body": {"type": "object"},
    },
    "additionalProperties": False,
}
