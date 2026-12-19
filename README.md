<p align="center">
  <img src="enikk/static/enikk-logo.png" alt="Enikk Logo" width="128" />
</p>

# Enikk

**Computer use for any Windows GUI app.**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-lightgrey)]()

- [Agent mode](#agent-mode) runs tasks with Enikk’s built-in agent.
- [Service mode](#service-mode) exposes desktop tools to external agents and scripts through CLI and MCP.

<p align="center">
  <img src="docs/images/enikk-home-page.jpg" alt="Enikk home screen with built-in agent and desktop service modes" width="1200" />
</p>

---

## Download and run Enikk on Windows

Choose a package from the **Assets** section of the [latest GitHub release](https://github.com/gtt116/enikk/releases/latest). Close Enikk before upgrading.

### One-click install

Run this in PowerShell to download and install the latest Enikk release.

```powershell
irm -TimeoutSec 120 https://github.com/gtt116/enikk/releases/latest/download/install.ps1 | iex
```

If Windows requests administrator approval, have the user approve it and wait for setup to finish. The script prints the installed version, installation directory, and an `Enikk CLI:` line with the full executable path. To verify the installation, run `& '<printed CLI path>' --help` with that path.

### Windows installer

1. Download `Enikk-<version>-Setup.exe`.
2. Run the downloaded installer, approve the Windows administrator prompt if shown, and follow the setup wizard. To start it from PowerShell, replace `<version>` with the downloaded version and run `Start-Process -FilePath '.\Enikk-<version>-Setup.exe' -Wait` from the download folder.
3. Select **Launch Enikk** on the final page or open **Enikk** from the Start menu.

For an unattended installation or upgrade, run the installer from an administrator PowerShell session. Replace `<version>` with the downloaded version.

```powershell
$log = Join-Path $env:TEMP 'enikk-install.log'
$setup = Start-Process -FilePath '.\Enikk-<version>-Setup.exe' `
    -ArgumentList '/SP-', '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART',
                  '/LANG=english', "/LOG=`"$log`"" `
    -Wait -PassThru
if ($setup.ExitCode -ne 0) {
    throw "Enikk setup failed with exit code $($setup.ExitCode). See $log."
}
```

If the installed executable is in use, silent setup exits with code `7`. Start Enikk after setup finishes when you are ready to use it.

### Portable ZIP

1. Download `enikk-v<version>.zip`.
2. Right-click the ZIP, open **Properties**, and select **Unblock** if shown. In PowerShell, use `Unblock-File -LiteralPath '.\enikk-v<version>.zip'` with the downloaded filename.
3. Extract the ZIP and run `enikk.exe` in the extracted folder. See `INSTALL.txt` for details.

> [!IMPORTANT]
> Unblock the ZIP before extracting it. If SmartScreen still appears for the file from GitHub Releases, click **More info** → **Run anyway**.

The dashboard opens in a desktop window when Enikk starts.

---

## Agent mode

Configure a model in the dashboard, select **Start a task**, and describe what you want Enikk to do. From source, start the dashboard with `python -m enikk` in the project environment.

If your vision model cannot see screenshots from `read_image`, set **Settings → Basic → Image input** to **Enabled** (`model.supports_vision: true` in `config.yaml`). **Auto-detect** uses the Hermes model catalog. **Disabled** sends only the file path.

The configured model uses observations from the target window to choose actions.

- Switch between apps during a task and follow screenshots, detected elements, reasoning, and actions in the dashboard.
- Reuse skills learned from previous tasks. NIKKE and Wuthering Waves have bundled skills.
- Send tasks from your phone by connecting a QQ bot to Enikk.

### Agent demos

<p align="center">
  <img src="docs/images/enikk-ww.jpg" alt="Enikk Dashboard" width="1200" />
</p>

<p align="center">


https://github.com/user-attachments/assets/32ca3e94-fdd5-4e8d-b3d2-19222fd437c6



  <em>Configure a model in the dashboard</em>
</p>

<p align="center">


https://github.com/user-attachments/assets/9ac22c98-672d-4652-9f17-258476152cc2


  <em>Connect a QQ bot for remote control</em>
</p>

<p align="center">
  <img src="docs/images/netease-music.jpg" alt="Netease Cloud Music" width="1200" />
  <br/>
  <em>Enikk controlling Netease Cloud Music</em>
  <br/>
  <a href="https://www.youtube.com/watch?v=oYyria7cMSk">▶ Watch demo on YouTube</a>
</p>

---

## Service mode

Keep Enikk running so an external agent or script can find and capture windows, recognize text and UI elements, and send mouse and keyboard input. The caller decides what to do next. Run both under the same Windows user in the same unlocked desktop session.

In the desktop app, choose **Open dashboard** on the **Desktop service** card or click **API** in the bottom status bar. The **Use Enikk as a Skill** tab links to the setup guide and lets you copy the CLI command or MCP configuration. **Recent calls** shows the last 100 automation calls since startup. **Window preview** lets you inspect a window.

### Run the service only

The desktop launcher starts the service alongside the dashboard. To start the service without opening a desktop window, run `.\enikk.exe --service-only` from the installation folder. From source, run `python -m enikk --service-only`.

Open the local URL printed at startup to use the same service dashboard in your browser.

If you set `--home-dir <path>` on the service, pass the same option before the CLI subcommand or `mcp`.

The CLI and MCP adapter work across Enikk builds that share an automation protocol. If an older CLI asks you to restart Enikk solely because the builds differ, use an updated CLI and run `windows list` again. You can leave the desktop service running.

<a name="set-up-the-enikk-cli-skill-for-an-external-agent"></a>

### Set up the Enikk Skill for an external agent

1. Download `enikk-skill.zip` from the same GitHub release as the Enikk package you installed.
2. Extract the entire archive into the agent's personal skills directory. From the folder containing `enikk-skill.zip`, run the following in PowerShell. Use `.claude\skills` in place of `.agents\skills` for Claude Code.

   ```powershell
   $skillRoot = Join-Path $env:USERPROFILE '.agents\skills'
   Expand-Archive -LiteralPath .\enikk-skill.zip -DestinationPath $skillRoot -Force
   Test-Path (Join-Path $skillRoot 'enikk\SKILL.md')
   ```

   The last command should return `True`.
3. Run `windows list` using the path to `enikk.exe` printed by the one-click installer. The example uses the default installation directory.

   ```powershell
   & "$env:ProgramFiles\Enikk\enikk.exe" windows list
   ```

4. Once the command returns `"ok": true`, give the agent the full path to `enikk.exe` and ask it to “Use the `enikk` skill to find the target window and inspect its screen.” The installed `SKILL.md` provides the commands for that release.

If the skill is missing from the agent, start a new session after extracting it. See [Codex skill locations](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills) and [Claude Code skill locations](https://code.claude.com/docs/en/skills#where-skills-live).

When upgrading from an earlier release, replace the installed `enikk-cli` skill with `enikk` and update any saved CLI or MCP executable paths to `enikk.exe`.

### Connect a local MCP host

For hosts that use `mcpServers`, add this entry and adjust the executable path.

```json
{
  "mcpServers": {
    "enikk": {
      "command": "C:\\Program Files\\Enikk\\enikk.exe",
      "args": ["mcp"]
    }
  }
}
```

From source, run `python -m enikk mcp` in the project environment.

Use `windows_list` to find a window, then `observe` for a JPEG and OCR/YOLO detections. [Tool reference](spec/enikk-mcp.md#tools)

### Use from DeepSeek Harness

This repository is also a [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) bundle. Add it to the profile that runs your agent (use `desktop` in place of `web` for the desktop app):

```powershell
dsh plugin --profile web add github:gtt116/enikk
```

The bundle connects Enikk's MCP server as `enikk`, so its tools appear as `mcp__enikk__windows_list`, `mcp__enikk__observe`, and so on. Start Enikk and keep the desktop service running first. The bundle starts `enikk.exe mcp` from `%ProgramFiles%\Enikk`; set `ENIKK_MCP_EXECUTABLE` to another `enikk.exe` path before starting DSH if Enikk is installed elsewhere.

---

## 💬 Community

Join us for questions, feedback, and updates:

<p align="center">
  <a href="https://discord.gg/cck9qWukTg"><img src="docs/images/discord.png" alt="Discord QR Code" width="250" /></a>
  &nbsp;&nbsp;&nbsp;&nbsp;
  <a href="https://qm.qq.com/q/tJT45pTynK"><img src="docs/images/qq-group.png" alt="QQ Group" width="250" /></a>
</p>

<p align="center">
  <a href="https://discord.gg/cck9qWukTg"><b>Discord</b></a>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;<a href="https://qm.qq.com/q/tJT45pTynK"><b>QQ Group</b></a> (627417852)
</p>

- **Issues**: [Report bugs & request features](https://github.com/gtt116/enikk/issues)

---

## 🛠 For Developers

### Build from Source

```powershell
# Install Git LFS first (for model weights)
git lfs install
git clone https://github.com/gtt116/enikk.git
cd enikk
# Hermes 0.21.5 requires an editable source checkout.
.\scripts\fetch_hermes.ps1
uv sync --locked --extra dev --python 3.12
```

### Build Executable

```powershell
# Debug build (with console)
.\build.bat

# Release build (without console)
.\build.bat --release
```

Generated files:
- Debug mode: `dist/enikk-debug/enikk-debug.exe`
- Release mode: `dist/enikk/enikk.exe` and `dist/enikk.zip`

---

## 📦 Dependencies & Credits

Enikk stands on the shoulders of giants:

| Project | License | Role |
|---|---|---|
| [Hermes Agent](https://github.com/NousResearch/hermes-agent) (NousResearch) | MIT | AI Agent framework, tool system, memory, IM Platform |
| [OmniParser](https://github.com/microsoft/OmniParser) (Microsoft) | CC-BY-4.0 | YOLO model weights for UI element detection |
| [RapidOCR](https://github.com/RapidAI/RapidOCR) | Apache 2.0 | ONNX-based Chinese OCR engine |

Enikk's own code is **MIT License** — see [LICENSE](LICENSE).

---

## ⚠️ Disclaimer

This project is intended for **learning and research purposes only**. Do NOT use this project in violation of any laws, game terms of service, or for any illegal purposes. Users bear full responsibility for any consequences arising from the use of this project.

---

## 📄 License

MIT License — see [LICENSE](LICENSE) for details.
