"""Permission-free command example for the Cyberspace JSON-pipe host."""
import json
import sys


def emit(message):
    print(json.dumps(message), flush=True)


def main():
    emit({"type": "request", "request_id": "permissions",
          "op": "host.get_permissions", "params": {}})
    event = None
    for line in sys.stdin:
        message = json.loads(line)
        if message.get("type") == "response" and message.get("request_id") == "permissions":
            if not message.get("ok"):
                return 1
        elif message.get("type") == "event" and message.get("event_kind") == "plugin.command":
            event = message
            break
    if event is None:
        return 1
    payload = event.get("payload") or {}
    supported = payload.get("command") == "ping"
    emit({"type": "request", "request_id": "ack", "op": "event.ack",
          "params": {"event_id": event["event_id"],
                     "status": "handled" if supported else "unsupported"}})
    for line in sys.stdin:
        message = json.loads(line)
        if message.get("type") == "response" and message.get("request_id") == "ack":
            if not message.get("ok"):
                return 1
            emit({"type": "result", "result":
                  {"ok": True, "message": "pong"} if supported else
                  {"ok": False, "code": "unsupported_command"}})
            return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
