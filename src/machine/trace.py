"""Write completed Claude messages and tool interactions as compact JSONL."""
import json


def fields(source, *keys):
    return {key: source[key] for key in keys if source.get(key) is not None}


def content_block(block):
    kind = block.get("type")
    if kind == "tool_use":
        return fields(block, "type", "id", "name", "input")
    if kind == "tool_result":
        result = fields(block, "type", "tool_use_id", "is_error", "content")
        if isinstance(result.get("content"), list):
            result["content"] = [content_block(item) for item in result["content"]]
        return result
    if kind in ("image", "document"):
        return {"type": kind, **fields(block.get("source", {}), "media_type")}
    if kind in ("thinking", "redacted_thinking"):
        return None
    return block


def write_trace(stream, output):
    for line in stream:
        try:
            event = json.loads(line)
        except (UnicodeDecodeError, ValueError):
            record = {"type": "unparsed", "text": line.decode(errors="replace").rstrip()}
        else:
            kind = event.get("type")
            if kind in ("assistant", "user"):
                blocks = event["message"]["content"]
                if isinstance(blocks, str):
                    blocks = [{"type": "text", "text": blocks}]
                content = [item for block in blocks if (item := content_block(block)) is not None]
                if not content and not event.get("error"):
                    continue
                record = {**fields(event, "type", "parent_tool_use_id", "error"), "content": content}
            elif kind == "result":
                record = fields(event, "type", "subtype", "result", "errors", "is_error", "num_turns", "duration_ms")
            elif kind == "system" and event.get("subtype") in (
                "init", "task_started", "task_notification", "permission_denied", "api_retry"
            ):
                record = fields(event, "type", "subtype", "model", "claude_code_version", "task_id",
                                "tool_use_id", "description", "status", "summary", "message", "error")
            else:
                continue
        output.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
        output.flush()
