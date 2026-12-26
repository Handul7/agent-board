# Agent integrations

Codex reports its own events through hooks (`bridge.py`). Every other agent tool, including Claude Code, is an adapter in [`agent_sources.py`](../agent_sources.py). The dashboard, the alert inbox and both boards read every adapter the same way, so a new tool needs no dashboard or firmware change.

## Claude Code

After installing the host, connect Claude Code on the same Mac:

```sh
python3 remote_setup.py claude            # connect
python3 remote_setup.py claude --remove   # disconnect
```

This adds hooks to `~/.claude/settings.json` (or `$CLAUDE_CONFIG_DIR/settings.json`) and leaves the other settings and hooks alone. The first change saves the original as `state/claude-settings.previous.json`. Claude Code stays signed in as before; Agent Board needs no account or token.

[`agent_reports.py`](../agent_reports.py) receives the events. It stores the state, the session title, the folder name and the time on this Mac. It does not store prompts, replies or tool input. The title is read from the session's transcript; if none is found, the folder name is shown.

- A call that Claude Code allows by itself does not appear as an approval. Questions and plan approvals do.
- After you approve a call, **Check** stays until that call finishes, because no event is sent when it starts.
- A session whose own agents still run in the background stays **Working**.
- Up to four sessions can hold board cards. A session quiet for two hours is hidden; an approval stays for 12 hours.
- Cloud sessions and sessions on other computers do not use this Mac's settings and are not shown.

## Remaining quota

The idle screen shows how much Claude, Gemini and GPT quota is left. Hold the display to see when each resets. The number is the tightest limit of each, and it turns red at 20% or less. The dashboard lists every limit under **Quota left**. [`usage.py`](../usage.py) reads what the tools on this Mac already know, without an account or token:

- GPT: the Codex limits noted in its own session records.
- Claude: the limits of Pro and Max plans. In a terminal, Claude Code gives them to its status line. `remote_setup.py claude` adds one that stores only these numbers and prints nothing, unless you already use your own. After work in the desktop app, the host asks the installed `claude` command with `claude -p /usage`, at most every five minutes. This uses no tokens.
- Gemini: the Gemini limits in Antigravity's `agy usage`, at most every 15 minutes and only after a conversation changed.

The numbers are as recent as the tool's last use on this Mac. Use on another computer appears after the next one here. A limit whose reset time has passed counts as full, and numbers older than 14 days are hidden. One without numbers shows `--`; if none has numbers, the idle screen shows only the time. Muse offers no such number.

## Muse Code

```sh
python3 remote_setup.py muse            # add --remove to disconnect
```

This adds hooks to `~/.config/muse/settings.json` for the `muse` command. Start `muse` again afterwards.

- The Muse desktop app has no hooks, so its chats are not shown.
- The folder name is shown, because Muse uses your first prompt as a session's title.
- Muse sends no event when you interrupt a turn. **Working** then stays until your next prompt or the end of the session, two hours at most.

## Antigravity

```sh
python3 remote_setup.py antigravity     # add --remove to disconnect
```

This adds an `agent-board` entry to `~/.gemini/config/hooks.json`, which the Antigravity app and the `agy` command share.

- The hooks report when a turn starts and ends. Approvals, questions, cancelled turns and titles come from Antigravity's own databases in `~/.gemini`, opened read-only while a turn is open. Only the title and the status fields are read. That format is not documented; if it changes, starts and ends still work.
- A turn that leaves work running in the background stays **Working** until that work ends. A single long step stays visible for up to 12 hours.
- No `PreToolUse` hook is added, because in Antigravity that hook decides about permissions.

## Adding an adapter

A tool that can run a command on its events can report through `agent_reports.py`: subclass `HookSource` in `agent_sources.py`, like `ClaudeCode`. Poll a tool that cannot.

1. Subclass `Source` and set:
   - `name`: shown in the dashboard and next to the character on the board. Use letters, digits, spaces or `-`, 16 characters at most.
   - `key`: a stable lowercase prefix for task IDs and board slots. Do not change it later, or the board assigns new characters.
   - `board_slots`: the most agents from this tool that may hold a board card at the same time (default 2).
2. Implement `registered(state_dir)`, `sync(state_dir, open_db)` and `snapshot(state_dir)`.
   - `sync` polls the tool once, stores a snapshot under `state_dir` and records alerts with `agent_hub.add_alert`. Raise `agent_hub.GatewayUnavailable` if the tool is unreachable. The last snapshot is kept until it goes stale.
   - `snapshot` returns `{"connection": "connected" | "partial" | "offline", "seen": epoch, "tasks": [...]}`. Each task is `{"id", "agent", "title", "state", "time"}`, where `state` is `working`, `attention`, `complete`, `failed` or `ready`. Tasks share a board card per `agent` unless they set a `slot`.
3. Append an instance to `SOURCES`.

The monitor polls each adapter every `busy_seconds` (5 s) while one of its tasks is working or waiting for approval, and every `idle_seconds` (20 s) otherwise. A failed poll waits one idle interval before retrying.

`OpenClaw` in the same file is the reference implementation. It calls the local Gateway with the `openclaw` CLI.

## 한국어

Codex는 훅으로 상태를 보내고, 그 밖의 에이전트 도구는 `agent_sources.py`의 어댑터로 연결합니다. 대시보드, 알림함, 두 보드가 모든 어댑터를 같은 방식으로 읽으므로 새 도구를 붙일 때 대시보드나 펌웨어를 고칠 필요가 없습니다.

`Source`를 상속해 `name`, `key`, `board_slots`를 정하고 `registered`, `sync`, `snapshot`을 구현한 다음 `SOURCES`에 추가하세요. 작업 중이거나 승인 대기가 있으면 5초, 한가할 때는 20초 간격으로 조회합니다. `key`는 보드의 캐릭터 배정에 쓰이므로 한 번 정한 뒤에는 바꾸지 마세요. 참고 구현은 같은 파일의 `OpenClaw`입니다.

같은 Mac의 Claude Code는 `python3 remote_setup.py claude`로 연결하고 `python3 remote_setup.py claude --remove`로 해제합니다. Claude Code 설정에 훅만 추가하므로 따로 로그인하거나 토큰을 넣지 않습니다. 저장하는 정보는 상태, 세션 제목, 폴더 이름, 시간이며 대화 내용은 저장하지 않습니다. 클라우드 세션과 다른 컴퓨터의 세션은 표시되지 않습니다.

`python3 remote_setup.py muse`는 `muse` 명령(Muse Code)을, `python3 remote_setup.py antigravity`는 Antigravity 앱과 `agy` 명령을 연결합니다. 둘 다 `--remove`로 해제합니다. Muse 데스크톱 앱은 상태를 내보내는 기능이 없어 표시되지 않습니다. Antigravity의 승인 대기, 질문, 취소, 제목은 로컬 데이터베이스에서 상태와 제목만 읽기 전용으로 확인합니다.

대기 화면에 Claude(Claude Code), Gemini(Antigravity), GPT(Codex)의 남은 사용량이 표시됩니다. 화면을 길게 누르면 초기화 시각도 볼 수 있습니다. 각각 가장 빠듯한 한도를 보여 주고, 20% 이하이면 빨간색으로 바뀝니다. 숫자는 이 Mac에서 마지막으로 사용한 시점 기준입니다. 터미널의 Claude Code는 상태 줄(status line)로 사용량을 알려 주므로 `python3 remote_setup.py claude`가 상태 줄을 추가합니다. 이미 쓰고 있는 상태 줄은 건드리지 않습니다. 데스크톱 앱에서 작업한 뒤에는 설치된 `claude` 명령에 `claude -p /usage`로 최대 5분마다 물어봅니다. 토큰은 쓰지 않습니다.
