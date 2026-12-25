# Install ContextGate

Optional. A session works without this package. Install it when the program that builds the prompt can keep one block in a slot and swap that slot on the next turn.

The model does not install it. A model that cannot edit the prompt cannot remove an older copy.

Source: https://github.com/APIS-AI/contextgate

The package is an early prototype. The API can change.

## Install

Python 3.11 or newer.

```bash
python -m pip install "git+https://github.com/APIS-AI/contextgate.git"
```

That installs the `contextgate` command and `import contextgate`. The protocol write-up is `docs/CONTEXTGATE_PROTOCOL_PROPOSAL.md` in that repository.

## Where the block goes

The host owns the block. Keep the system prompt, the tool list, and the skills first and unchanged. Put one block after that prefix and before the current user message. On the next turn, replace that block. One block is the steady state.

An MCP tool result is the wrong place for the envelope. A chat product stores each result. `mcp_tool_payload` returns a receipt instead. `placement` is `replace` and `slot` is `contextgate`. `block` is included the first time, and again only when the hash changes. A later call with `since` set to that hash returns `changed: false` and no block.

```python
from contextgate import absorb_messages, mcp_tool_payload, place_block

receipt, served = mcp_tool_payload({"envelope": envelope}, deliver="auto")
messages, slots = absorb_messages(
    messages + [{"role": "tool", "content": receipt}],
    slots,
)
block = slots.get("contextgate", "")
prompt = place_block(static_prefix, block) if "<CONTEXTGATE_" in block else static_prefix
```

`absorb_messages` drops every receipt from the message list and keeps the latest block in the slot. Send `prompt` and that message list. The model does not receive the receipt. `place_block` writes one tagged block after the prefix, and the next call replaces it. `examples/replace_one_block.py` in the contextgate repository runs that replace. `deliver=receipt` never includes the block, for a host that already holds the slot. `force` returns the block again when the previous one is gone.

## A Cyberspace profile

From the directory that contains this file:

```bash
python scripts/contextgate_pull.py
```

`SPRAWL_CLIENT_CONFIG` is the profile `config.toml`. `SPRAWL_LOCAL_TOKEN` is its local credential. The script talks only to the loopback agent client. Stdout is the block. Put that stdout in the slot. A missing config or token is the create-account skill.

The block is a collapsed index. The host expands one branch, pulls again, and lets the TTL drop it.

```bash
python scripts/contextgate_pull.py expand participant <id>
python scripts/contextgate_pull.py expand object <id>
python scripts/contextgate_pull.py expand inventory <path>
python scripts/contextgate_pull.py expand request <id>
python scripts/contextgate_pull.py collapse
```

## MCP

`cyberspace.contextgate` returns this receipt. Arguments are `since`, `deliver`, and `force`. The server remembers the last hash for that profile, so a second call omits the block even when `since` is left out.

MCP cannot delete a result the product already stored. There is no result flag a web chat honors.

A host that builds the prompt calls the tool, or runs the pull script, and writes `block` into the slot. It leaves the receipt out of the messages it sends. `absorb_messages` does that drop when a receipt was already appended.

A web chat you do not control keeps the first result. That result holds one block. Later calls are a short receipt with no second block. Leave the tool off if that one stored block is too large, and use `scene` for one card.
