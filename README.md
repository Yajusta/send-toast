# Send-Toast

<table>
  <tr>
    <td><img src="https://raw.githubusercontent.com/Yajusta/send-toast/refs/heads/master/src/sendtoast/assets/send-toast.png" width="256"></td>
    <td>Send-Toast is a small command-line tool that displays Windows toast notifications. One call from any script or hook triggers a native Windows toast (with icon, hero image, sound, and urgency). <br/><br/>No daemon, no open port, no lock file.</td>
  </tr>
</table>


```powershell
send-toast --message "Build done" --type task_completed
send-toast --message "Connection refused" --type error
```

### Example use case: Claude Code hooks

The original motivation for Send-Toast was to surface AI-agent events while working in another window. Claude Code exposes hooks (`~/.claude/settings.json` or `.claude/settings.json` in a project) that fire on key lifecycle events; wiring each one to a `send-toast` call gives you a clean desktop notification with the right icon and sound:

- **Stop**: Claude finished its turn → `send-toast --type task_completed`
- **Notification**: Claude is waiting for input → `send-toast --type needs_input`
- **SubagentStop**: a sub-agent finished → `send-toast --type info`

The same pattern works for any other tool (Codex, Cursor, CI scripts, build systems, …) — anything that can run a shell command on an event can drive Send-Toast.

## Architecture

- **CLI `send-toast`**: a lightweight Python executable. Triggers a Windows toast and plays a sound directly. No background service.
- **YAML configuration**: maps notification types to icons, hero images, sounds, and urgency levels.
- **No daemon, no open port, no lock file.**

## Installation

The project uses [uv](https://docs.astral.sh/uv/) for dependency and venv management. If you don't have it yet:

```powershell
# Option 1: via the official script
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

# Option 2: via pip
pip install uv
```

Clone this repository: 

```powershell
git clone https://github.com/Yajusta/send-toast.git
cd send-toast
```

Then from the project directory:

```powershell
# Install send-toast as a global tool (recommended)
uv tool install .

# send-toast is now available everywhere without uv run
send-toast --version
send-toast --list
```

> `uv tool install .` installs the package into uv's isolated tool environment and puts `send-toast` on your PATH globally.

For development (local venv only):

```powershell
# Create .venv and install all dependencies
uv sync

# Run via uv (no global PATH change)
uv run send-toast --version
```

### Useful uv commands

| Command                      | Effect                                               |
|------------------------------|------------------------------------------------------|
| `uv tool install .`          | Install `send-toast` globally as a uv tool           |
| `uv run send-toast ...`      | Run the CLI in the project environment               |

## Quick test

```powershell
send-toast --type task_completed
send-toast --message "Hello!" --type info
send-toast --message "Waiting for your input" --type needs_input --icon "needs_input.png" --sound "needs_input.wav" --image "default.png" --urgency important
```

## Configuration

Send-Toast picks **one** config file (no merging across files):

1. `--config <file>` (CLI flag)
2. `%APPDATA%\SendToast\config.yaml` (user config — recommended)
3. `config.default.yaml` bundled with the package (fallback)

CLI flags (`--icon`, `--sound`, `--urgency`, `--display-name`, ...) override individual fields of the chosen file.

To customise, drop your YAML at `%APPDATA%\SendToast\config.yaml` — it's picked up automatically:

```powershell
# Create the user config dir and copy the bundled default as a starting point
mkdir $env:APPDATA\SendToast -Force
copy (Resolve-Path (uv run python -c "import sendtoast,os;print(os.path.join(os.path.dirname(sendtoast.__file__),'config.default.yaml'))")) $env:APPDATA\SendToast\config.yaml
```

Or point `--config` at any other YAML:

```powershell
send-toast --config C:\path\to\my-config.yaml --message "Hello"
```

A config file lets you define:

```yaml
# Delay (seconds) between starting the custom sound and showing the toast.
# Increase if the Windows sound plays over your custom one.
sound_to_toast_delay: 0.1

# Silence the built-in Windows toast sound for all notifications.
# Recommended when custom sounds are configured (avoids double-sound).
disable_default_sound: true

types:
  task_completed:
    icon: task_completed.png
    sound: task_completed.wav
    urgency: standard          # standard | important
    display_name: "Task Completed"
```

Paths can be:
- absolute (`C:/...`)
- relative: looked up first in `%APPDATA%\SendToast\`, then in the `assets/` directory bundled with sendtoast (e.g. `task_completed.png`)

Drop custom PNG/WAV/MP3 files into `%APPDATA%\SendToast\` and reference them by name in your user config (no need for absolute paths).

### Urgency levels

- `standard`: toast auto-dismissed after a few seconds
- `important`: toast stays visible until the user acts (useful for `needs_input`, `error`)

For a silent notification, leave the type's `sound` field empty.

### Default types

| Type            | Icon | Sound                       | Urgency    |
|-----------------|------|-----------------------------|------------|
| task_completed  | OK   | ascending ding (C-E-G)      | standard   |
| needs_input     | ?    | double attention beep       | important  |
| error           | X    | descending tone             | standard   |
| info            | i    |                             | standard   |

### Supported audio formats

| Extension            | Backend           | Notes                                    |
|----------------------|-------------------|------------------------------------------|
| `.wav` / `.wave`     | winsound (stdlib) | Non-blocking, survives process exit      |
| `.mp3`               | playsound3        | Played in a non-daemon thread            |
| `.m4a`/`.aac`/`.wma` | playsound3        | Via Windows WMPlayer / winmm backend     |

Reference any `.mp3` from your custom config file. Relative paths are resolved first against `%APPDATA%\SendToast\`, then against the bundled `assets/` directory:

```yaml
types:
  needs_input:
    sound: my-custom-sound.mp3
    ...
```

To use custom icons or hero images, drop them into `%APPDATA%\SendToast\` and reference them by filename in your user config, or use absolute paths.

## Wiring Send-Toast into Claude Code hooks

Drop the following into `~/.claude/settings.json` (or `.claude/settings.json` for a project-scoped config) to mirror the example above:

```json
  "hooks": {
    "Notification": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "send-toast --type needs_input",
            "shell": "powershell",
            "async": true
          }
        ]
      }
    ],
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "send-toast --type task_completed",
            "shell": "powershell",
            "async": true
          }
        ]
      }
    ]
  }
```

For Codex, Cursor, CI runners or any other tool, the recipe is the same: call `send-toast` on the event of interest. Wrap it in a PowerShell script if you need to pass dynamic data.

## Full CLI reference

```
send-toast --message "TEXT" --type TYPE [options]

Main options:
  -m, --message TEXT       Message text
  -t, --type TYPE          Type (task_completed, needs_input, error, info, ...)
      --icon PATH          Override the type icon (small logo)
      --image PATH         Override the type hero image
      --sound PATH         Override the type sound (or empty to silence)
      --urgency LEVEL      Override urgency (standard | important)
      --display-name TEXT  Override the notification title
      --config PATH        Alternative YAML config
      --no-sound           Mute sound for this call
      --list               List configured types
  -v, --verbose            Debug mode
      --version
```

## Logs

Logs go to `%APPDATA%\SendToast\send-toast.log`. Useful for debugging a hook that silently does nothing (hooks run without a visible console).

## Limitations

- Windows 10/11 only (`windows-toasts` uses the Windows Notifications API).
- No persistent history or systray icon yet.
- No clickable toast actions yet.

