# Agent integrations

Codex reports its own events through hooks (`bridge.py`). Every other agent tool is an adapter in [`agent_sources.py`](../agent_sources.py). The dashboard, the alert inbox and both boards read every adapter the same way, so a new tool needs no dashboard or firmware change.

## Adding an adapter

1. Subclass `Source` and set:
   - `name`: shown in the dashboard and next to the character on the board. Use letters, digits, spaces or `-`, 16 characters at most.
   - `key`: a stable lowercase prefix for task IDs and board slots. Do not change it later, or the board assigns new characters.
   - `board_slots`: the most agents from this tool that may hold a board card at the same time (default 2).
2. Implement `registered(state_dir)`, `sync(state_dir, open_db)` and `snapshot(state_dir)`.
   - `sync` polls the tool once, stores a snapshot under `state_dir` and records alerts with `agent_hub.add_alert`. Raise `agent_hub.GatewayUnavailable` if the tool is unreachable. The last snapshot is kept until it goes stale.
   - `snapshot` returns `{"connection": "connected" | "partial" | "offline", "seen": epoch, "tasks": [...]}`. Each task is `{"id", "agent", "title", "state", "time"}`, where `state` is `working`, `attention`, `complete`, `failed` or `ready`.
3. Append an instance to `SOURCES`.

The monitor polls each adapter every `busy_seconds` (5 s) while one of its tasks is working or waiting for approval, and every `idle_seconds` (20 s) otherwise. A failed poll waits one idle interval before retrying.

`OpenClaw` in the same file is the reference implementation. It calls the local Gateway with the `openclaw` CLI.

## 한국어

Codex는 훅으로 상태를 보내고, 그 밖의 에이전트 도구는 `agent_sources.py`의 어댑터로 연결합니다. 대시보드, 알림함, 두 보드가 모든 어댑터를 같은 방식으로 읽으므로 새 도구를 붙일 때 대시보드나 펌웨어를 고칠 필요가 없습니다.

`Source`를 상속해 `name`, `key`, `board_slots`를 정하고 `registered`, `sync`, `snapshot`을 구현한 다음 `SOURCES`에 추가하세요. 작업 중이거나 승인 대기가 있으면 5초, 한가할 때는 20초 간격으로 조회합니다. `key`는 보드의 캐릭터 배정에 쓰이므로 한 번 정한 뒤에는 바꾸지 마세요. 참고 구현은 같은 파일의 `OpenClaw`입니다.
